"""Render fixed dialogue in the three SI NPCs' main conversation functions."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import disassemble_usecode as usecode

NPCS = {"dupre": 1, "iolo": 3, "gwenno": 149}
MODEL = "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit"
LANGUAGE = "chinese"


def dialogue_jobs(data):
    # Suppress Black Gate's name lookup and manual speaker overrides.
    usecode.get_npc_name = lambda number: str(number) if 0x400 < number < 0x500 else ""
    usecode.SPEAKER_OVERRIDES = {}
    jobs = {}
    found = set()
    offset = usecode.skip_symbol_table(data, 0)
    npcs_by_function = {0x400 + number: name for name, number in NPCS.items()}
    while offset < len(data):
        function_id, body, extended, end = usecode.parse_function(data, offset)
        if not offset < end <= len(data):
            raise ValueError(f"Invalid function at byte {offset}")
        offset = end
        if function_id not in npcs_by_function:
            continue
        found.add(function_id)
        npc = npcs_by_function[function_id]
        number = NPCS[npc]
        function = usecode.disassemble_function(function_id, body, extended)
        instructions = []
        for address, raw, opcode, args, comment in function["instructions"]:
            if opcode in ("calli", "callis") and args:
                intrinsic = args[0]
                if intrinsic in (0x6A, 0xCD):  # SI book mode
                    break
                if intrinsic in (3, 5, 6):
                    opcode, args = "calli", (3, *args[1:])
                elif intrinsic in (4, 7, 8):
                    opcode, args = "calli", (4, *args[1:])
            instructions.append((address, raw, opcode, args, comment))
        else:
            # This extractor treats book mode as function-wide. Exclude any
            # function with SI book mode before handing it dialogue.
            usecode.detect_book_mode = lambda _: False
            for row in usecode.extract_say_lines({**function, "instructions": instructions}):
                if row["has_var"] or row["speaker_func_id"] not in (number, function_id):
                    continue
                offset_key = usecode._norm_offset_key(row["offset_key"])
                if not re.fullmatch(r"[0-9a-f]+(?:_[0-9a-f]+)*", offset_key):
                    continue
                text = row["text"].encode("latin-1").decode("utf-8").strip().strip("「」")
                if not text or re.search(r"[<>~*]", text):
                    continue
                filename = f"{function_id:04x}_{offset_key}_{row['segment']}_npc{number}.wav"
                job = {"npc": npc, "text": text, "filename": filename}
                if filename in jobs and jobs[filename] != job:
                    raise ValueError(f"Conflicting dialogue for {filename}")
                jobs[filename] = job
    if found != set(npcs_by_function):
        raise ValueError("One or more of the three SI dialogue functions are missing")
    return list(jobs.values())


def valid_wav(path):
    try:
        with wave.open(str(path)) as audio:
            return (
                audio.getnchannels() == 1 and audio.getframerate() == 24000
                and audio.getsampwidth() == 2 and audio.getnframes() > 0
                and len(audio.readframes(audio.getnframes())) == 2 * audio.getnframes()
            )
    except (OSError, EOFError, wave.Error):
        return False


def generate(model, jobs, refs, output, limit):
    import mlx.core as mx
    import numpy as np
    import soundfile as sf

    for index, job in enumerate(jobs):
        path = output / job["filename"]
        if valid_wav(path):
            continue
        if limit == 0:
            break
        reference = refs[job["npc"]]
        mx.random.seed(20240718 + index)
        clips = list(model.generate(
            text=job["tts_text"], lang_code=LANGUAGE,
            ref_audio=str(reference["audio"]), ref_text=reference["text"],
        ))
        audio = np.concatenate([np.asarray(clip.audio) for clip in clips])
        if clips[0].sample_rate != 24000 or not np.isfinite(audio).all() or np.max(np.abs(audio)) <= 0.001:
            raise ValueError(f"Invalid generated audio for {path.name}")
        with tempfile.TemporaryDirectory(dir=output) as temporary:
            staged = Path(temporary) / path.name
            sf.write(staged, audio, 24000, subtype="PCM_16")
            staged.replace(path)
        print(f"{path.name}: {len(audio) / 24000:.2f}s", flush=True)
        if limit is not None:
            limit -= 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usecode", type=Path, required=True)
    parser.add_argument("--refs", type=Path, default=Path("voice/si/refs"),
                        help="Directory containing *_ref.wav and transcripts.json")
    parser.add_argument("--output", type=Path, default=Path("voice/si/companions"))
    parser.add_argument("--limit", type=int, help="Maximum number of missing files to render")
    parser.add_argument("--dry-run", action="store_true", help="Count and list jobs without loading the model")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")

    data = args.usecode.read_bytes()
    jobs = dialogue_jobs(data)
    for name in NPCS:
        print(f"{name}: {sum(job['npc'] == name for job in jobs)} candidate clips")
    if args.dry_run:
        for job in jobs:
            print(f"{job['filename']} {job['text']}")
        return
    if not jobs:
        parser.error("no candidate dialogue found")

    transcript_path = args.refs / "transcripts.json"
    try:
        transcripts = json.loads(transcript_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        parser.error(f"cannot read reference transcripts at {transcript_path}: {exc}")
    refs = {}
    for name in NPCS:
        audio = args.refs / f"{name}_ref.wav"
        try:
            text = transcripts[name]["ref_text"]
        except (KeyError, TypeError):
            parser.error(f"{transcript_path} is missing {name}.ref_text")
        if not isinstance(text, str) or not text.strip():
            parser.error(f"{transcript_path} has an empty or invalid {name}.ref_text")
        if not valid_wav(audio):
            parser.error(f"missing or invalid 24 kHz mono PCM reference WAV: {audio}")
        refs[name] = {"audio": audio, "text": text}

    from mlx_audio.tts.utils import load_model
    from zhconv import convert

    for job in jobs:
        job["tts_text"] = convert(job["text"], "zh-cn")
    manifest = {
        "model": MODEL,
        "language": LANGUAGE,
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "references": {
            name: {"text": ref["text"], "sha256": hashlib.sha256(ref["audio"].read_bytes()).hexdigest()}
            for name, ref in refs.items()
        },
        "jobs": jobs,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    manifest_path = args.output / "manifest.json"
    if manifest_path.exists():
        if json.loads(manifest_path.read_text(encoding="utf-8")) != manifest:
            parser.error("the output manifest differs from these inputs; choose a new --output directory")
    elif (args.output / "zh").exists():
        parser.error("the output has no manifest; choose a new --output directory")
    else:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audio_output = args.output / "zh"
    audio_output.mkdir(exist_ok=True)
    if all(valid_wav(audio_output / job["filename"]) for job in jobs):
        print("All candidate clips already generated.")
        return
    generate(load_model(MODEL), jobs, refs, audio_output, args.limit)


if __name__ == "__main__":
    main()
