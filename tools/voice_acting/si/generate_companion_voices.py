"""Render fixed dialogue in all SI companions' main conversation functions."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import disassemble_usecode as usecode
import final_batch as batch

MODELS = {
    "mlx": "mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit",
    "cuda": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
}
SI_HEADERS = Path(__file__).resolve().parents[3] / "content/sifixes/src/header/si"
LANGUAGE = "chinese"
MIDDLE_MALE = "group_middle_male_serious"
REFERENCE_ALIASES = {
    "d_byrin": "byrin",
    "auto_messenger": MIDDLE_MALE,
    "butler": MIDDLE_MALE,
    "jail_02": MIDDLE_MALE,
    "jail_03": MIDDLE_MALE,
    "prison2": MIDDLE_MALE,
}


def middle_male_reference(directory):
    """Use the shared Chinese Ogg and its embedded Qwen transcript."""
    source = Path(__file__).resolve().parents[3] / "voice/refs" / f"{MIDDLE_MALE}_zh_ref.ogg"
    audio = Path(directory) / f"{MIDDLE_MALE}_ref.wav"
    text = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream_tags=comment", "-of", "default=nw=1:nk=1", str(source),
    ], text=True, encoding="utf-8").strip()
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-i", str(source),
        "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(audio),
    ], check=True)
    if not text or not valid_wav(audio):
        raise ValueError(f"Invalid shared reference or missing transcript: {source}")
    return {"name": MIDDLE_MALE, "audio": audio, "text": text}


def si_companions():
    source = (SI_HEADERS / "si_npcs.uc").read_text(encoding="utf-8")
    roster = re.search(r"\benum\s+party_members\s*\{([^}]*)\}", source)
    if roster is None:
        raise ValueError("Cannot find SI's party_members roster")
    return {
        int(value): name.lower()
        for name, value in re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*-(\d+)\b", roster[1], re.M)
        if name not in {"PARTY", "AVATAR"}
    }


def si_speakers():
    """Read SI's NPC identifiers and map same-name low face slots to NPCs."""
    npc_source = (SI_HEADERS / "si_npcs.uc").read_text(encoding="utf-8")
    face_source = (SI_HEADERS / "si_faces.uc").read_text(encoding="utf-8")
    npcs = {}
    symbols = {}
    for name, value in re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*-(\d+)\b", npc_source, re.M):
        number = int(value)
        if name not in {"PARTY", "AVATAR"}:
            npcs.setdefault(number, name.lower())
            symbols[name] = number
    # SI uses the NPC number as the face number for ordinary low slots.
    faces = {
        int(value): symbols[name]
        for name, value in re.findall(r"^\s*FACE_([A-Z0-9_]+)\s*=\s*(\d+)\b", face_source, re.M)
        if name in symbols and int(value) == symbols[name] and int(value) < 256
    }
    return npcs, faces


def si_dialogue_function(function):
    instructions = []
    slots = {}
    speaker_changes = {}
    for address, raw, opcode, args, comment in function["instructions"]:
        if opcode in ("calli", "callis") and args:
            intrinsic = args[0]
            if intrinsic in (0x6A, 0xCD):  # SI book mode
                return None
            # Preserve explicit SI portrait slots before normalizing to BG calls.
            # Only an immediate pushi establishes a known NPC or slot.
            previous = instructions[-1] if instructions else None
            value = previous[3][0] if previous and previous[2] == "pushi" else None
            if intrinsic in (5, 6):
                slots[intrinsic - 5] = value
            elif intrinsic in (7, 8):
                slots.pop(intrinsic - 7, None)
                if len(slots) == 1:
                    speaker_changes[address] = next(iter(slots.values()))
            elif intrinsic == 9 and value in slots:
                speaker_changes[address] = slots[value]
            elif intrinsic in (3, 4):
                slots.clear()  # Automatic placement or removal by shape.
            if intrinsic in (3, 5, 6):
                opcode, args = "calli", (3, *args[1:])
            elif intrinsic in (4, 7, 8):
                opcode, args = "calli", (4, *args[1:])
        instructions.append((address, raw, opcode, args, comment))
    return {**function, "instructions": instructions, "speaker_changes": speaker_changes}


def is_farewell_text(text):
    try:
        text = text.encode("latin-1").decode("utf-8")
    except UnicodeError:
        pass
    text = text.casefold()
    return any(term in text for term in (
        "another time", "some other time", "some other night", "come again",
        "goodbye", "farewell", "good night", "see you", "take care",
        "改天", "下次", "再見", "再见", "晚安", "保重", "後會有期", "后会有期",
        "回頭見", "回头见", "告辭", "告辞", "歡迎再來", "欢迎再来",
    ))


def is_honorific_text(text):
    """Recognize dialogue variants whose finite choice is a form of address."""
    text = _decode_usecode_text(text).casefold()
    return any(term in text for term in (
        "女士", "先生", "小姐", "大人", "閣下", "阁下", "聖者", "圣者",
        "milady", "my lady", "sir", "madam", "miss", "master avatar",
    ))


def is_target_finite_variant(row, variants):
    """Keep fixed inquiry choices, farewells, and forms of address."""
    option_groups = row.get("finite_var_options") or []
    question_marks = ("?", "？")
    is_inquiry_choice = bool(option_groups) and all(
        options and all(
            _decode_usecode_text(option).rstrip().endswith(question_marks)
            for option in options
        )
        for options in option_groups
    )
    is_farewell = any(is_farewell_text(text) for text in [row["text"], *variants])
    is_honorific = bool(option_groups) and any(
        is_honorific_text(text) for text in [row["text"], *variants]
    )
    return is_inquiry_choice or is_farewell or is_honorific


def _decode_usecode_text(text):
    try:
        return text.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return text


def si_finite_returns(functions):
    """Read the two literal returns of SI's is_pc_female() address helper."""
    helper = functions.get(0x0954)
    if not helper:
        return {}
    code = helper["instructions"]
    if ([op[2] for op in code] != [
            "callis", "pushi", "cmpeq", "jne", "pushs", "retv", "pushs", "retv"]
            or code[0][3] != [0x6F, 0] or code[1][3] != [0]
            or code[3][3] != [code[6][0]]):
        return {}
    options = [helper["strings"].get(code[i][3][0]) for i in (4, 6)]
    return {0x0954: options} if all(options) else {}


def dialogue_jobs(data, all_npcs=False, final_batch=False):
    if all_npcs:
        npcs, faces = si_speakers()
        # NPC IDs >= 256 can appear in face calls, but their derived
        # function IDs are not reliable evidence of function ownership.
        usecode.get_npc_name = lambda value: npcs.get(value - 0x400, "") if 0x400 < value < 0x500 else ""
    else:
        npcs = si_companions()
        faces = {number: number for number in npcs}
        usecode.get_npc_name = lambda value: str(value) if 0x400 < value < 0x500 else ""

    usecode.SPEAKER_OVERRIDES = {}
    usecode.detect_book_mode = lambda _: False  # SI book calls are filtered above.
    jobs = {}
    conflicting = set()
    skipped = Counter()
    found = set()
    records = []
    offset = usecode.skip_symbol_table(data, 0)
    npc_functions = {0x400 + number: number for number in npcs if number < 256}
    while offset < len(data):
        function_id, body, extended, end = usecode.parse_function(data, offset)
        if not offset < end <= len(data):
            raise ValueError(f"Invalid function at byte {offset}")
        offset = end
        records.append((function_id, body, extended))

    disassembled = {
        fid: usecode.disassemble_function(fid, body, extended)
        for fid, body, extended in records
    }
    callers_of = usecode.build_caller_map(disassembled) if all_npcs else {}
    finite_returns = si_finite_returns(disassembled)

    def caller_npc_numbers(function_id, visiting=None):
        """Find NPC-owned callers for shared helper functions."""
        direct = npc_functions.get(function_id)
        if direct is not None:
            return {direct}
        visiting = set() if visiting is None else visiting
        if function_id in visiting:
            return set()
        visiting.add(function_id)
        found_numbers = set()
        for caller_id in callers_of.get(function_id, ()):
            found_numbers.update(caller_npc_numbers(caller_id, visiting.copy()))
        return found_numbers

    if final_batch:
        for job in batch.interjections(disassembled, finite_returns, npcs, si_companions()):
            jobs[job["filename"]] = job
        skipped["interjection_candidates"] = len(jobs)

    for function_id, _body, _extended in records:
        if not all_npcs and function_id not in npc_functions:
            continue
        found.add(function_id)
        function = si_dialogue_function(disassembled[function_id])
        if function is None:
            continue
        for row in usecode.extract_say_lines(function, finite_returns):
            texts = [row["text"]]
            has_variant_key = False
            if row["has_var"]:
                variants = batch.segments(row) if final_batch else row.get("text_variants")
                if not variants and final_batch:
                    key = usecode._norm_offset_key(row["offset_key"])
                    base = f"{function_id:04x}_{key}_{row['segment']}"
                    for job in batch.reviewed_dialogue(base, _decode_usecode_text(row["text"]), npcs):
                        jobs[job["filename"]] = job
                        skipped["reviewed_variants"] += 1
                if not variants:
                    skipped["dynamic_rows"] += 1
                    continue
                if not final_batch and not is_target_finite_variant(row, variants):
                    skipped["finite_out_of_scope_rows"] += 1
                    continue
                texts = variants
                has_variant_key = not (final_batch and row["total_segments"] > 1 and "<" not in row["text"])
                skipped["expanded_finite_rows"] += 1
                skipped["expanded_finite_variants"] += len(variants)
            speaker = row["speaker_func_id"]
            if speaker == function_id:
                numbers = {npc_functions[function_id]} if function_id in npc_functions else caller_npc_numbers(function_id)
            else:
                number = faces.get(speaker, speaker - 0x400 if speaker > 0x400 else None)
                numbers = {number} if number in npcs else set()
                if not numbers and all_npcs:
                    numbers = caller_npc_numbers(function_id)
            numbers = {number for number in numbers if number in npcs}
            if not numbers or (not all_npcs and numbers != {npc_functions[function_id]}):
                skipped["unresolved_speaker_rows"] += 1
                continue
            if all_npcs and function_id not in npc_functions:
                if (not is_target_finite_variant(row, texts)
                        and not is_farewell_text(row["text"])
                        and not is_honorific_text(row["text"])):
                    if not final_batch:
                        skipped["shared_out_of_scope_rows"] += 1
                        continue
                    # Avoid multiplying ambiguous indirect callers across the graph.
                    if speaker == function_id and len(numbers) > 1:
                        numbers &= {npc_functions[f] for f in callers_of.get(function_id, ())
                                    if f in npc_functions}
                    if not numbers or (speaker != function_id and speaker - 0x400 not in npcs
                                       and speaker not in faces):
                        skipped["ambiguous_shared_rows"] += 1
                        continue
                skipped["shared_function_rows"] += 1
            offset_key = usecode._norm_offset_key(row["offset_key"])
            if not re.fullmatch(r"[0-9a-f]+(?:_[0-9a-f]+)*", offset_key):
                skipped["invalid_offset_rows"] += 1
                continue
            for number in sorted(numbers):
                for text in texts:
                    try:
                        raw_text = text.encode("latin-1").decode("utf-8")
                        text = raw_text.strip().strip("「」")
                    except UnicodeError:
                        skipped["invalid_text_rows"] += 1
                        continue
                    if final_batch and "*" in text:
                        text = text.replace("*", " ").strip()
                    if not text or re.search(r"[<>~*]", text):
                        skipped["invalid_text_rows"] += 1
                        continue
                    variant_suffix = ""
                    if has_variant_key:
                        variant_suffix = batch.suffix(raw_text if final_batch else text)
                    filename = f"{function_id:04x}_{offset_key}_{row['segment']}{variant_suffix}_npc{number}.wav"
                    job = {"npc": npcs[number], "text": text, "filename": filename}
                    if has_variant_key:
                        job["finite_variant"] = True
                    if all_npcs and function_id not in npc_functions:
                        job["speaker_source"] = "caller_graph"
                    if filename in jobs and jobs[filename] != job:
                        if not all_npcs:
                            raise ValueError(f"Conflicting dialogue for {filename}")
                        conflicting.add(filename)
                    jobs[filename] = job

    if not all_npcs:
        missing = sorted(npcs[number] for function_id, number in npc_functions.items() if function_id not in found)
        if missing:
            raise ValueError(f"Missing SI companion dialogue functions: {', '.join(missing)}")
    if conflicting:
        skipped["conflicting_keys"] = len(conflicting)
    return [job for name, job in jobs.items() if name not in conflicting], skipped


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


def load_renderer(backend, model_name, device, refs):
    if backend == "mlx":
        import mlx.core as mx
        import numpy as np
        from mlx_audio.tts.utils import load_model

        model = load_model(model_name)

        def render(text, reference, index):
            mx.random.seed(20240718 + index)
            clips = list(model.generate(
                text=text, lang_code=LANGUAGE,
                ref_audio=str(reference["audio"]), ref_text=reference["text"],
            ))
            return np.concatenate([np.asarray(clip.audio) for clip in clips]), clips[0].sample_rate

        return render

    import torch
    from qwen_tts import Qwen3TTSModel

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA backend requires an NVIDIA GPU and a CUDA-enabled PyTorch installation")
    model = Qwen3TTSModel.from_pretrained(
        model_name, device_map=device, dtype=torch.bfloat16, attn_implementation="sdpa",
    )
    prompts = {}
    for name, reference in refs.items():
        prompts[name] = model.create_voice_clone_prompt(
            ref_audio=str(reference["audio"]), ref_text=reference["text"],
            x_vector_only_mode=False,
        )

    def render(text, reference, index):
        torch.manual_seed(20240718 + index)
        wavs, rate = model.generate_voice_clone(
            text=text, language="Chinese", voice_clone_prompt=prompts[reference["name"]],
            non_streaming_mode=True,
        )
        return wavs[0], rate

    return render


def generate(render, jobs, refs, output, limit):
    import numpy as np
    import soundfile as sf

    for index, job in enumerate(jobs):
        path = output / job["filename"]
        if valid_wav(path):
            continue
        if limit == 0:
            break
        reference = refs[job["npc"]]
        audio, rate = render(job["tts_text"], reference, index)
        audio = np.asarray(audio)
        if rate != 24000 or audio.ndim != 1 or not audio.size or not np.isfinite(audio).all() or np.max(np.abs(audio)) <= 0.001:
            raise ValueError(f"Invalid generated audio for {path.name}")
        with tempfile.TemporaryDirectory(dir=output) as temporary:
            staged = Path(temporary) / path.name
            sf.write(staged, audio, 24000, subtype="PCM_16")
            staged.replace(path)
        print(f"{path.name}: {len(audio) / 24000:.2f}s", flush=True)
        if limit is not None:
            limit -= 1


def main(all_npcs=False):
    with tempfile.TemporaryDirectory(prefix="si-refs-") as directory:
        run_generator(all_npcs, directory)


def run_generator(all_npcs, directory):
    description = "Render fixed Serpent Isle dialogue for all identifiable NPCs." if all_npcs else __doc__
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--usecode", type=Path, required=True)
    default_refs = Path("voice/si/reference_candidates")
    parser.add_argument("--refs", type=Path, default=default_refs,
                        help="Directory containing *_ref.wav and transcripts.json")
    parser.add_argument("--backend", choices=MODELS, default="mlx")
    parser.add_argument("--model", help="Override the selected backend's Base model or use a local checkpoint")
    parser.add_argument("--device", default="cuda:0", help="PyTorch device for the CUDA backend")
    parser.add_argument("--output", type=Path)
    if all_npcs:
        parser.add_argument("--casting", type=Path, help="JSON object mapping NPC slugs to reference names")
        parser.add_argument("--fallback-ref", help="Explicit shared reference name for unassigned NPCs")
    parser.add_argument("--limit", type=int, help="Maximum number of missing files to render")
    parser.add_argument("--dry-run", action="store_true", help="Count and list jobs without loading the model")
    parser.add_argument("--merge-existing", action="store_true",
                        help="Append newly extracted jobs to an existing compatible manifest")
    parser.add_argument("--targeted-fixes-only", action="store_true",
                        help="With --merge-existing, generate only finite variants and shared-function attributions")
    parser.add_argument("--skip-unassigned", action="store_true",
                        help="Skip selected NPCs that have no matching reference voice")
    parser.add_argument("--final-batch", action="store_true",
                        help="Include shared dialogue, segmented lines and SI party interjections")
    args = parser.parse_args()
    if args.final_batch and (not all_npcs or args.targeted_fixes_only or not args.merge_existing):
        parser.error("--final-batch requires all NPCs and --merge-existing without --targeted-fixes-only")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")

    data = args.usecode.read_bytes()
    jobs, skipped = dialogue_jobs(data, all_npcs=all_npcs, final_batch=args.final_batch)
    if args.targeted_fixes_only:
        if not args.merge_existing:
            parser.error("--targeted-fixes-only requires --merge-existing")
        jobs = [job for job in jobs if job.get("finite_variant")
                or job.get("speaker_source") == "caller_graph"]
    counts = Counter(job["npc"] for job in jobs)
    for name, count in sorted(counts.items()):
        print(f"{name}: {count} candidate clips")
    print(f"{len(jobs)} candidate clips across {len(counts)} NPCs")
    if all_npcs:
        print("Excluded rows/keys:", dict(skipped))
    model_name = args.model or MODELS[args.backend]
    scope = "all_npcs" if all_npcs else "party_subset"
    if args.output is None:
        suffix = "_cuda" if args.backend == "cuda" else ""
        args.output = Path("voice/si") / (scope + suffix)
    manifest_path = args.output / "manifest.json"
    existing_manifest = None
    if args.merge_existing and manifest_path.exists():
        try:
            existing_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            parser.error(f"cannot read existing manifest: {exc}")
    if args.final_batch and existing_manifest:
        if existing_manifest["source_sha256"] != hashlib.sha256(data).hexdigest():
            parser.error("final batch needs the same usecode as the existing manifest")
        # Resume earlier jobs even if their extraction rule has since changed.
        names = {job["filename"] for job in jobs}
        jobs.extend(job for job in existing_manifest["jobs"] if job["filename"] not in names
                    and not valid_wav(args.output / "zh" / job["filename"]))
        counts = Counter(job["npc"] for job in jobs)
    if args.dry_run and not args.final_batch:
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
    if not isinstance(transcripts, dict):
        parser.error(f"{transcript_path} must contain an object keyed by reference name")

    casting = {}
    if all_npcs and args.casting:
        try:
            casting = json.loads(args.casting.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            parser.error(f"cannot read casting file: {exc}")
        existing_casting = (existing_manifest or {}).get("casting", {})
        if not isinstance(casting, dict) or any(
            (name not in counts and name not in existing_casting) or not isinstance(ref, str)
            for name, ref in casting.items()
        ):
            parser.error("--casting must map listed SI NPC slugs to reference names")

    assignments = {}
    for name in counts:
        ref = casting.get(name) or (existing_manifest or {}).get("casting", {}).get(name)
        if ref is None:
            alias = REFERENCE_ALIASES.get(name)
            if alias in transcripts or alias == MIDDLE_MALE:
                ref = alias
        if ref is None:
            ref = name if name in transcripts or not all_npcs else args.fallback_ref
        assignments[name] = ref
    missing = sorted(name for name, ref in assignments.items() if ref is None)
    if missing:
        if not args.skip_unassigned:
            parser.error(f"{len(missing)} NPCs need a reference, e.g. {', '.join(missing[:8])}; "
                         "use --casting, --skip-unassigned, or explicitly set --fallback-ref")
        jobs = [job for job in jobs if job["npc"] not in missing]
        assignments = {name: ref for name, ref in assignments.items() if ref is not None}
        counts = Counter(job["npc"] for job in jobs)
        if all_npcs:
            skipped["unassigned_reference_npcs"] = len(missing)
    if not jobs:
        parser.error("no candidate dialogue found after reference filtering")

    if args.final_batch and missing:
        print("Skipped unassigned NPCs:", ", ".join(missing))
    refs = {}
    for ref in sorted(set(assignments.values())):
        if ref == MIDDLE_MALE and ref not in transcripts:
            try:
                refs[ref] = middle_male_reference(directory)
            except (OSError, subprocess.CalledProcessError, ValueError) as exc:
                parser.error(f"cannot prepare {ref} with ffmpeg/ffprobe: {exc}")
            print(f"{ref}: {', '.join(sorted(n for n, r in assignments.items() if r == ref))}")
            continue
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", ref):
            parser.error(f"invalid reference name: {ref!r}")
        audio = args.refs / f"{ref}_ref.wav"
        try:
            text = transcripts[ref]["ref_text"]
        except (KeyError, TypeError):
            parser.error(f"{transcript_path} is missing {ref}.ref_text")
        if not isinstance(text, str) or not text.strip():
            parser.error(f"{transcript_path} has an empty or invalid {ref}.ref_text")
        if not valid_wav(audio):
            parser.error(f"missing or invalid 24 kHz mono PCM reference WAV: {audio}")
        refs[ref] = {"name": ref, "audio": audio, "text": text}

    if args.final_batch and args.dry_run:
        pending = [j for j in jobs if not valid_wav(args.output / "zh" / j["filename"])]
        print(f"Pending: {len(pending)}, unassigned NPCs: {missing}")
        print("Pending by source:", dict(Counter(j.get("speaker_source", "npc") for j in pending)))
        for job in pending:
            print(f"{job['filename']} {job['text']}")
        return

    from zhconv import convert

    for job in jobs:
        job["tts_text"] = convert(job["text"], "zh-cn")
    manifest = {
        "model": model_name,
        "language": LANGUAGE,
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "references": {
            name: {"text": ref["text"], "sha256": hashlib.sha256(ref["audio"].read_bytes()).hexdigest()}
            for name, ref in refs.items()
        },
        "jobs": jobs,
    }
    if args.backend == "cuda":
        manifest["backend"] = "cuda"
    if all_npcs:
        manifest["casting"] = assignments
        manifest["excluded"] = dict(skipped)
    args.output.mkdir(parents=True, exist_ok=True)
    if manifest_path.exists():
        existing_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if existing_manifest != manifest:
            if not args.merge_existing:
                parser.error("the output manifest differs from these inputs; choose a new --output directory or use --merge-existing")
            invariant_keys = ("model", "language", "backend")
            if any(existing_manifest.get(key) != manifest.get(key) for key in invariant_keys):
                parser.error("--merge-existing requires the same model, language, and backend")
            merged_references = dict(existing_manifest.get("references", {}))
            for name, reference in manifest.get("references", {}).items():
                previous = merged_references.get(name)
                if previous is not None and previous != reference:
                    parser.error(f"reference changed for {name}; use a new --output directory")
                merged_references[name] = reference
            manifest["references"] = merged_references
            if all_npcs:
                merged_casting = dict(existing_manifest.get("casting", {}))
                for name, reference in manifest.get("casting", {}).items():
                    previous = merged_casting.get(name)
                    if previous is not None and previous != reference:
                        parser.error(f"casting changed for {name}; use a new --output directory")
                    merged_casting[name] = reference
                manifest["casting"] = merged_casting
            merged = {job["filename"]: job for job in existing_manifest.get("jobs", [])}
            for job in manifest["jobs"]:
                previous = merged.get(job["filename"])
                core_fields = ("filename", "npc", "text")
                if previous is not None and any(previous.get(key) != job.get(key) for key in core_fields):
                    parser.error(f"existing job differs for {job['filename']}; use a new --output directory")
                merged[job["filename"]] = job
            manifest["jobs"] = [merged[name] for name in sorted(merged)]
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif (args.output / "zh").exists():
        parser.error("the output has no manifest; choose a new --output directory")
    else:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    audio_output = args.output / "zh"
    audio_output.mkdir(exist_ok=True)
    completed = sum(valid_wav(audio_output / job["filename"]) for job in jobs)
    print(f"{completed}/{len(jobs)} clips already complete; {len(jobs) - completed} pending.")
    if completed == len(jobs):
        print("All candidate clips already generated.")
        return
    render = load_renderer(args.backend, model_name, args.device, refs)
    generate(render, jobs, {npc: refs[ref] for npc, ref in assignments.items()}, audio_output, args.limit)


if __name__ == "__main__":
    main()
