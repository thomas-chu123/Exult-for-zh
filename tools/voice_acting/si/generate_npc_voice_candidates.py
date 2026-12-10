"""Make one local Qwen VoiceDesign reference candidate per identifiable SI NPC."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

from generate_companion_voices import LANGUAGE, dialogue_jobs, valid_wav

MODEL = "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit"
DESIGNS = Path(__file__).with_name("npc_voice_designs.json")
ACCENT = "標準台灣國語口音，不捲舌，字句清晰，無廣東話或方言口音，無大陸兒化音或是北京話。"


def candidate_rows(jobs, designs, convert):
    profiles = {entry["npc_number"]: entry for entry in designs.values()}
    by_npc = {}
    for job in jobs:
        by_npc.setdefault(job["npc"], []).append(job)

    result = {}
    for npc, candidates in sorted(by_npc.items()):
        number = int(candidates[0]["filename"].rsplit("_npc", 1)[1][:-4])
        profile = profiles.get(number, {})
        preferred = profile.get("ref_zh_text")
        suitable = [
            job for job in candidates
            if 8 <= len(job["text"]) <= 65 and re.search(r"[\u4e00-\u9fff]", job["text"])
        ]
        if not suitable:
            suitable = [job for job in candidates if re.search(r"[\u4e00-\u9fff]", job["text"])]
        if not suitable:
            continue
        selected = min(suitable, key=lambda job: (
            bool(re.search(r"[A-Za-z0-9]", job["text"])),
            job["text"] != preferred,
            abs(len(job["text"]) - 22),
        ))
        description = profile.get("voice_desc_zh") or "台灣國語，語氣自然，語速適中。"
        result[npc] = {
            "character": profile.get("npc") or npc.replace("_", " ").title(),
            "npc_number": number,
            "instruct": description + ACCENT,
            "ref_text": convert(selected["text"], "zh-cn"),
            "source_ref_text": selected["text"],
            "source_clip": selected["filename"],
            "model": MODEL,
            "language": LANGUAGE,
            "seed": 20240718 + number,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usecode", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("voice/si/reference_candidates"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    from zhconv import convert

    source = args.usecode.read_bytes()
    jobs, _ = dialogue_jobs(source, all_npcs=True)
    designs = json.loads(DESIGNS.read_text(encoding="utf-8"))["designs"]
    rows = candidate_rows(jobs, designs, convert)
    if not rows:
        parser.error("no NPC reference text found")
    absent = sorted({job["npc"] for job in jobs} - rows.keys())
    print(f"{len(rows)} NPC reference candidates", flush=True)
    if absent:
        print("NPCs without a Chinese reference sentence:", ", ".join(absent), flush=True)
    if args.dry_run:
        return

    args.output.mkdir(parents=True, exist_ok=True)
    transcripts = args.output / "transcripts.json"
    source_hash = hashlib.sha256(source).hexdigest()
    for row in rows.values():
        row["source_sha256"] = source_hash
    if transcripts.exists():
        if json.loads(transcripts.read_text(encoding="utf-8")) != rows:
            parser.error("existing transcripts differ; select a new --output directory")
    elif any(args.output.glob("*_ref.wav")):
        parser.error("existing WAVs have no transcripts; select a new --output directory")
    else:
        transcripts.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    pending = [(name, row) for name, row in rows.items() if not valid_wav(args.output / f"{name}_ref.wav")]
    if not pending:
        print("All candidates already generated.")
        return

    import mlx.core as mx
    import numpy as np
    import soundfile as sf
    from mlx_audio.tts.utils import load_model

    model = load_model(MODEL)
    failures = []
    for index, (name, row) in enumerate(pending, len(rows) - len(pending) + 1):
        output = args.output / f"{name}_ref.wav"
        try:
            mx.random.seed(row["seed"])
            clips = list(model.generate(
                text=row["ref_text"], lang_code=LANGUAGE, instruct=row["instruct"], max_tokens=256,
            ))
            audio = np.concatenate([np.asarray(clip.audio) for clip in clips])
            rate = clips[0].sample_rate
            if rate != 24000 or audio.ndim != 1 or not audio.size or not np.isfinite(audio).all() or np.max(np.abs(audio)) <= 0.001:
                raise ValueError("invalid generated audio")
            with tempfile.TemporaryDirectory(dir=args.output) as temporary:
                staged = Path(temporary) / output.name
                sf.write(staged, audio, rate, subtype="PCM_16")
                staged.replace(output)
            print(f"{index}/{len(rows)} {output.name}: {len(audio) / rate:.2f}s", flush=True)
        except (ValueError, RuntimeError, OSError) as exc:
            failures.append(name)
            print(f"{index}/{len(rows)} {name}: {exc}", file=sys.stderr, flush=True)
    if failures:
        raise SystemExit("Failed candidates: " + ", ".join(failures))


if __name__ == "__main__":
    main()
