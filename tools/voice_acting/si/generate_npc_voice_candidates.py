"""Make one Qwen VoiceDesign reference candidate per identifiable SI NPC."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

from generate_companion_voices import LANGUAGE, dialogue_jobs, valid_wav

MODELS = {
    "mlx": "mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit",
    "cuda": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
}
CASTING = Path(__file__).with_name("npc_voice_casting.json")


def candidate_rows(jobs, cast, convert, model_name):
    by_npc = {}
    for job in jobs:
        by_npc.setdefault(job["npc"], []).append(job)

    result = {}
    for npc, candidates in sorted(by_npc.items()):
        number = int(candidates[0]["filename"].rsplit("_npc", 1)[1][:-4])
        profile = cast.get(npc)
        if profile is None:
            raise ValueError(f"NPC {npc!r} has no explicit voice cast entry")
        if profile.get("npc_number") != number:
            raise ValueError(f"NPC {npc!r} ID mismatch: dialogue={number}, cast={profile.get('npc_number')}")
        if profile.get("gender") not in {"male", "female"}:
            raise ValueError(f"NPC {npc!r} must have an explicit male/female voice assignment")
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
        description = profile.get("voice_desc_zh")
        if not description:
            raise ValueError(f"NPC {npc!r} has no voice design instruction")
        result[npc] = {
            "character": profile.get("character") or npc.replace("_", " ").title(),
            "npc_number": number,
            "gender": profile["gender"],
            "gender_source": profile.get("gender_source", ""),
            "instruct": description,
            "ref_text": convert(selected["text"], "zh-cn"),
            "source_ref_text": selected["text"],
            "source_clip": selected["filename"],
            "model": model_name,
            "language": LANGUAGE,
            "seed": 20240718 + number,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usecode", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("voice/si/reference_candidates"))
    parser.add_argument("--cast-json", type=Path, default=CASTING,
                        help="Explicit SI NPC gender and VoiceDesign instruction assignments")
    parser.add_argument("--npc", help="Regenerate only this NPC and safely update its transcript")
    parser.add_argument("--backend", choices=MODELS, default="mlx")
    parser.add_argument("--model", help="Override the selected backend's VoiceDesign model")
    parser.add_argument("--device", default="cuda:0", help="PyTorch device for the CUDA backend")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    model_name = args.model or MODELS[args.backend]

    if not args.usecode.is_file():
        parser.error(
            f"--usecode must point to a file, got {str(args.usecode)!r}; "
            "set si_usecode to the full path of patch/usecode.zh"
        )

    from zhconv import convert

    source = args.usecode.read_bytes()
    jobs, _ = dialogue_jobs(source, all_npcs=True)
    if args.npc and args.npc not in {job["npc"] for job in jobs}:
        parser.error(f"unknown NPC slug: {args.npc}")
    casting = json.loads(args.cast_json.read_text(encoding="utf-8"))
    cast = casting.get("cast") if isinstance(casting, dict) else None
    if not isinstance(cast, dict):
        parser.error(f"{args.cast_json} must contain a 'cast' object")
    candidate_jobs = [job for job in jobs if not args.npc or job["npc"] == args.npc]
    rows = candidate_rows(candidate_jobs, cast, convert, model_name)
    if not rows:
        parser.error("no NPC reference text found")
    absent = [] if args.npc else sorted({job["npc"] for job in jobs} - rows.keys())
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
    pending_transcript_update = False
    existing = {}
    if transcripts.exists():
        existing = json.loads(transcripts.read_text(encoding="utf-8"))
        if not isinstance(existing, dict):
            parser.error("existing candidate transcripts must be an object")
        changed = [name for name, row in rows.items() if existing.get(name) != row]
        if args.npc:
            if any(name != args.npc for name in changed):
                parser.error("non-target candidate transcripts differ; select a new --output directory")
            if args.npc not in existing:
                parser.error(f"cannot update {args.npc!r}: its existing transcript is missing")
            pending_transcript_update = bool(changed)
        elif changed:
            parser.error("existing candidate transcripts differ; select a new --output directory")
        for name in set(existing) - set(rows):
            if (not re.fullmatch(r"[a-zA-Z0-9_-]+", name)
                    or not isinstance(existing[name], dict)
                    or not isinstance(existing[name].get("ref_text"), str)
                    or not existing[name]["ref_text"].strip()
                    or not valid_wav(args.output / f"{name}_ref.wav")):
                parser.error(f"extra profile {name!r} has no valid transcript or WAV")
    elif any(args.output.glob("*_ref.wav")):
        parser.error("existing WAVs have no transcripts; select a new --output directory")
    elif args.npc:
        parser.error("--npc requires an existing transcripts.json so other candidates stay intact")
    else:
        transcripts.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    pending = [(name, row) for name, row in rows.items()
               if args.npc == name or not valid_wav(args.output / f"{name}_ref.wav")]
    if not pending:
        print("All candidates already generated.")
        return

    import numpy as np
    import soundfile as sf
    if args.backend == "mlx":
        import mlx.core as mx
        from mlx_audio.tts.utils import load_model

        model = load_model(model_name)
    else:
        import torch
        from qwen_tts import Qwen3TTSModel

        if not torch.cuda.is_available():
            parser.error("CUDA backend requires an NVIDIA GPU and a CUDA-enabled PyTorch installation")
        model = Qwen3TTSModel.from_pretrained(
            model_name, device_map=args.device, dtype=torch.bfloat16,
            attn_implementation="sdpa",
        )
    failures = []
    for index, (name, row) in enumerate(pending, len(rows) - len(pending) + 1):
        output = args.output / f"{name}_ref.wav"
        try:
            if args.backend == "mlx":
                mx.random.seed(row["seed"])
                clips = list(model.generate(
                    text=row["ref_text"], lang_code=LANGUAGE, instruct=row["instruct"], max_tokens=256,
                ))
                audio = np.concatenate([np.asarray(clip.audio) for clip in clips])
                rate = clips[0].sample_rate
            else:
                torch.manual_seed(row["seed"])
                wavs, rate = model.generate_voice_design(
                    text=row["ref_text"], language="Chinese", instruct=row["instruct"],
                    max_new_tokens=512,
                )
                audio = np.asarray(wavs[0])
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
    if pending_transcript_update:
        existing.update(rows)
        transcripts.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
