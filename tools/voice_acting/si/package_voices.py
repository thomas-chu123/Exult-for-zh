"""Build a verified, manifest-only SI voice archive without touching the game."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import zipfile

from generate_companion_voices import valid_wav


def package(output, usecode, partial=False):
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256(usecode.read_bytes()).hexdigest() != manifest["source_sha256"]:
        raise ValueError("Usecode and generation manifest differ")
    names = [job["filename"] for job in manifest["jobs"]]
    if not names or len(set(names)) != len(names) or any(
            not re.fullmatch(r"[0-9a-f]{4,}_(?:[0-9a-f]+_)+[0-9]+(?:_v[0-9a-f]{8})?_npc[1-9][0-9]*\.wav", name)
            for name in names):
        raise ValueError("Empty, duplicate or invalid manifest filenames")
    files = []
    for name in sorted(names):
        path = output / "zh" / name
        if partial and not path.exists():
            continue
        if path.is_symlink() or not valid_wav(path):
            raise ValueError(f"Missing or invalid clip: {path}")
        files.append(path)
    if not files:
        raise ValueError("No clips to package")
    archive = output / "zh.zip"
    entries = {"zh/" + path.name for path in files}
    if archive.exists():
        with zipfile.ZipFile(archive) as old:
            if set(old.namelist()) - entries - {"zh/"}:
                raise ValueError("Existing ZIP has extra entries. Back it up before replacing.")
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        staged = Path(tmp) / "zh.zip"
        with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            for path in files:
                z.write(path, "zh/" + path.name)
        with zipfile.ZipFile(staged) as z:
            if set(z.namelist()) != entries or z.testzip() is not None:
                raise ValueError("ZIP verification failed")
        staged.replace(archive)
    print(f"{archive}: {len(files)}/{len(names)} verified clips")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("voice/si/all_npcs_cuda"))
    parser.add_argument("--usecode", type=Path, required=True)
    parser.add_argument("--partial", action="store_true", help="Snapshot available audio while generation runs")
    args = parser.parse_args()
    package(args.output, args.usecode, args.partial)
