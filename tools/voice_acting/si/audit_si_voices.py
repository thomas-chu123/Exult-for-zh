"""Audit SI dialogue against generated WAVs, the manifest and past playback misses."""

import argparse
import csv
import hashlib
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

import generate_companion_voices as generator

uc = generator.usecode


def playback_keys(base, speaker, caller, text):
    """Mirror the packed Chinese NPC lookup for a recorded line."""
    text = text.strip(" \t\r\n")
    while text.startswith("「") and text.endswith("」"):
        text = text[1:-1]
    digest = 2166136261
    for byte in text.encode("utf-8"):
        digest = ((digest ^ byte) * 16777619) & 0xffffffff
    suffixes = [f"_npc{speaker}"] if speaker else []
    if caller and caller != speaker and speaker != 356:
        suffixes.append(f"_npc{caller}")
    for prefix in (f"{base}_v{digest:08x}", base):
        for suffix in suffixes + [""]:
            yield prefix + suffix + ".wav"


def log_misses(paths):
    seen = set()
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["status"] != "missing":
                    continue
                base = f"{int(row['func_id'], 16):04x}_{row['offset_key']}_{row['segment']}"
                key = (base, abs(int(row["speaker_npc"])), abs(int(row["caller_npc"])), row["text"])
                if key not in seen:
                    seen.add(key)
                    yield key


def unlisted_lines(data, known):
    """Look beyond generator filters. Unattributed lines require manual review."""
    functions = {}
    offset = uc.skip_symbol_table(data, 0)
    while offset < len(data):
        fid, body, extended, offset = uc.parse_function(data, offset)
        functions[fid] = uc.disassemble_function(fid, body, extended)
    returns = generator.si_finite_returns(functions)
    seen = set()
    for fid, function in functions.items():
        dialogue = generator.si_dialogue_function(function)
        if dialogue is None:
            continue
        for row in uc.extract_say_lines(dialogue, returns):
            base = f"{fid:04x}_{uc._norm_offset_key(row['offset_key'])}_{row['segment']}"
            text = generator._decode_usecode_text(row["text"])
            if base in known or (base, text) in seen or not text.strip():
                continue
            seen.add((base, text))
            kind = "fixed"
            if row["has_var"]:
                kind = "finite" if row["text_variants"] else "dynamic"
                if kind == "finite":
                    groups = row["finite_var_options"]
                    text += "  " + " / ".join(
                        " | ".join(generator._decode_usecode_text(s) for s in group)
                        for group in groups if group
                    )
            yield kind, base, text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usecode", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("voice/si/all_npcs_cuda"))
    parser.add_argument("--log", type=Path, action="append")
    parser.add_argument("--report", type=Path, default=Path("voice/si/coverage.csv"))
    parser.add_argument("--final-batch", action="store_true", help="Use expanded all-NPC extraction")
    args = parser.parse_args()
    data = args.usecode.read_bytes()
    manifest = json.loads((args.output / "manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256(data).hexdigest() != manifest["source_sha256"]:
        print("Warning: manifest and usecode have different source hashes.")
    planned = {j["filename"]: j for j in manifest["jobs"]}
    jobs, skipped = generator.dialogue_jobs(data, all_npcs=True, final_batch=args.final_batch)
    current = {j["filename"]: j for j in jobs}
    files = {p.name for p in (args.output / "zh").glob("*.wav") if generator.valid_wav(p)}
    print("Valid WAVs:", len(files), "Manifest:", len(planned), "Current candidates:", len(current))
    print("Generator counters:", dict(skipped))
    archive = args.output / "zh.zip"
    packed = None
    if archive.exists():
        with zipfile.ZipFile(archive) as z:
            packed = {Path(name).name for name in z.namelist() if name.endswith(".wav")}
        print("ZIP WAV names:", len(packed), "Valid WAVs absent from ZIP:", len(files - packed))
    counts = Counter()
    with args.report.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["scope", "status", "key", "npc", "text"])

        def record(scope, status, key, npc, text):
            counts[scope, status] += 1
            writer.writerow([scope, status, key, npc, text])

        if packed is not None:
            for key in sorted(files - packed):
                job = planned.get(key) or current.get(key) or {}
                record("zip", "absent", key, job.get("npc", ""), job.get("text", ""))
        for key, job in sorted((planned | current).items()):
            if key in planned and key in current and planned[key]["text"] != job["text"]:
                status = "text_conflict"
            elif key in files:
                continue
            elif key not in current:
                status = "manifest_only"
            elif key in planned:
                status = "pending"
            elif job.get("finite_variant") or job.get("speaker_source"):
                status = "unlisted_target"
            else:
                status = "unlisted_standard"
            record("wav", status, key, job["npc"], job["text"])

        for base, speaker, caller, text in log_misses(args.log or [Path("voice/si/voice_acting_log.csv")]):
            keys = list(playback_keys(base, speaker, caller, text))
            for status, pool in [("available", files), ("pending", planned), ("unlisted", current)]:
                match = next((key for key in keys if key in pool), None)
                if match:
                    break
            else:
                status, match = "uncovered", base
            record("log", status, match, f"{speaker}/{caller}", text)

        known = {re.sub(r"(_v[0-9a-f]{8})?(_npc\d+)?\.wav$", "", name)
                 for name in files | planned.keys() | current.keys()}
        for kind, base, text in unlisted_lines(data, known):
            record("review", kind, base, "", text)
    for label, count in sorted(counts.items()):
        print(*label, count)
    print(args.report)


if __name__ == "__main__":
    main()
