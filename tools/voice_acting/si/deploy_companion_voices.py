"""Install generated companion WAVs into the matching Serpent Isle patch."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

from generate_companion_voices import NPCS, valid_wav
from pack_voice import read_idx


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("voice/si/companions"),
                        help="Generation output containing manifest.json and zh/")
    parser.add_argument("--game-dir", type=Path,
                        default=Path.home() / "games/U7-dual/Ultima_7_SI")
    parser.add_argument("--dry-run", action="store_true", help="Validate and list files without copying")
    args = parser.parse_args()

    patch = args.game_dir.expanduser() / "patch"
    voice_dir = patch / "voice_acting"
    destination = voice_dir / "zh"
    source = args.source.expanduser()
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    script_hash = hashlib.sha256((patch / "usecode.zh").read_bytes()).hexdigest()
    if script_hash != manifest.get("source_sha256"):
        parser.error(f"{patch / 'usecode.zh'} differs from the script used to generate these clips")

    filenames = [job["filename"] for job in manifest["jobs"]]
    npc_ids = "|".join(map(str, NPCS.values()))
    pattern = rf"[0-9a-f]{{4,}}_(?:[0-9a-f]+_)+[0-9]+_npc(?:{npc_ids})\.wav"
    if len(filenames) != len(set(filenames)) or any(not re.fullmatch(pattern, name) for name in filenames):
        parser.error("the manifest contains duplicate or invalid WAV filenames")

    available = [source / "zh" / name for name in filenames if (source / "zh" / name).exists()]
    if not available:
        parser.error(f"no generated WAVs from the manifest exist in {source / 'zh'}")
    for clip in available:
        if not valid_wav(clip):
            parser.error(f"invalid WAV: {clip}")

    index = voice_dir / "zh_voices.idx"
    pack = voice_dir / "zh_voices.pak"
    packed_keys = {entry.name for entry in read_idx(index)} if index.is_file() and pack.is_file() else set()
    for clip in available:
        generic_key = clip.stem.rsplit("_npc", 1)[0]
        if clip.stem in packed_keys or generic_key in packed_keys:
            parser.error(f"{pack} takes playback priority for {clip.name}; remove the conflicting packed entry before deploying")
        if (destination / clip.with_suffix(".ogg").name).exists():
            parser.error(f"a loose Ogg takes playback priority for {clip.name}; move the conflicting Ogg before deploying")
        target = destination / clip.name
        if target.is_symlink() or (target.exists() and not target.is_file()):
            parser.error(f"destination is not a regular file: {target}")

    changes = []
    for clip in available:
        target = destination / clip.name
        if not target.is_file() or target.read_bytes() != clip.read_bytes():
            changes.append(clip)
            print(f"{'Replace' if target.exists() else 'Install'} {target}")

    print(f"{len(available)}/{len(filenames)} generated, {len(changes)} to copy, "
          f"{len(available) - len(changes)} already match")
    if args.dry_run or not changes:
        return

    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        staging = Path(temporary)
        for clip in changes:
            shutil.copyfile(clip, staging / clip.name)
        for clip in changes:
            (staging / clip.name).replace(destination / clip.name)
    print(f"Installed {len(changes)} WAVs into {destination}")


if __name__ == "__main__":
    main()
