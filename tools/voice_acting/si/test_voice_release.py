"""Exercise the actual C++ lookup helper and the SI ZIP release gate."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import wave
import zipfile

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import generate_companion_voices as generator
from audit_si_voices import playback_keys
from package_voices import package


@pytest.fixture(scope="module")
def lookup(tmp_path_factory):
    output = tmp_path_factory.mktemp("lookup") / "lookup"
    subprocess.run(["c++", "-std=c++17", "-I", str(HERE.parents[2] / "audio"),
                    "-x", "c++", "-", "-o", str(output)], input=r"""
#include "VoiceLookup.h"
#include <iostream>
int main(int, char** argv) {
    for (const auto& k : voice_lookup::candidates("094e_d_0", argv[1], std::stoi(argv[2]),
                                                 std::stoi(argv[3]), argv[4])) {
        std::cout << k << ".wav" << '\n';
    }
}
""", text=True, check=True)
    return output


@pytest.mark.parametrize("speaker,caller,suffixes", [
    (-17, 29, ["_npc17", "_npc29", ""]),
    (17, -17, ["_npc17", ""]),
    (0, -42, ["_npc42", ""]),
    (356, 42, ["_avatar_female", "_npc356", ""]),
    (0, 0, ["_avatar_female", ""]),
])
@pytest.mark.parametrize("line", [" \t「「再見，女士。」」\r\n", "「Sir", "Hello!"])
def test_keys(lookup, speaker, caller, suffixes, line):
    keys = subprocess.check_output([lookup, line, str(speaker), str(caller), "_avatar_female"],
                                   text=True).splitlines()
    base = "094e_d_0"
    assert keys == [base + variant + suffix + ".wav"
                    for variant in (generator.batch.suffix(line), "") for suffix in suffixes]
    if "_avatar_female" not in suffixes:
        assert keys == list(playback_keys(base, abs(speaker), abs(caller), line))


def test_zip_gate(tmp_path):
    usecode = tmp_path / "usecode.zh"
    usecode.write_bytes(b"script")
    names = ["0042_1_0_npc1.wav", "0042_2_0_npc1.wav"]
    manifest = {"source_sha256": hashlib.sha256(b"script").hexdigest(),
                "jobs": [{"filename": name} for name in names]}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    audio = tmp_path / "zh"
    audio.mkdir()
    with wave.open(str(audio / names[0]), "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(b"\x01\x02" * 64)
    (audio / "voice_acting_log.csv").touch()
    package(tmp_path, usecode, partial=True)
    archive = tmp_path / "zh.zip"
    snapshot = archive.read_bytes()
    for invalid in [None, b"truncated"]:
        if invalid:
            (audio / names[1]).write_bytes(invalid)
        with pytest.raises(ValueError):
            package(tmp_path, usecode)
        assert archive.read_bytes() == snapshot
    (audio / names[1]).write_bytes((audio / names[0]).read_bytes())
    package(tmp_path, usecode)
    with zipfile.ZipFile(archive) as z:
        assert z.namelist() == ["zh/" + name for name in names]
    usecode.write_bytes(b"changed")
    with pytest.raises(ValueError):
        package(tmp_path, usecode)


def test_reviewed_lines():
    npcs = {62: "host", 68: "merchant"}
    base = "0842_145_168_0"
    template = "「鎮上最好的皮甲一套要 <VAR> 蒙里他利幣！」"
    job, = generator.batch.reviewed_dialogue(base, template, npcs)
    assert job["filename"] in playback_keys(base, 68, 68, template.replace("<VAR>", "75"))
    assert job["filename"] not in playback_keys(base, 68, 68, template.replace("<VAR>", "80"))
    assert not list(generator.batch.reviewed_dialogue(base, template + "!", npcs))
    welcome, = generator.batch.reviewed_dialogue(
        "043e_92_9f_0", "「歡迎，<VAR>。我能為你提供什麼服務？」", npcs)
    assert welcome["filename"] == "043e_92_9f_0_npc62.wav"
    assert "<VAR>" not in welcome["text"]


@pytest.mark.parametrize("resume", [
    [("pushi", [0]), ("calli", [9, 1])],  # Select the host while Dupre remains visible.
    [("calli", [8, 0])],  # Remove the guest portrait.
])
def test_si_interjection_returns_to_host(resume):
    ops = [
        ("pushi", [0]), ("pushi", [-69]), ("calli", [5, 2]),
        ("pushi", [0]), ("pushi", [-1]), ("calli", [6, 2]),
        ("pushi", [1]), ("calli", [9, 1]),
        ("addsi", [0xa76]), ("say", []),
        *resume,
        ("addsi", [0xaaa]), ("say", []),
        ("addsi", [0xb0e]), ("say", []),
    ]
    function = generator.si_dialogue_function({
        "id": 0x445, "externs": [],
        "strings": {0xa76: "Guest", 0xaaa: "Host", 0xb0e: "Host again"},
        "instructions": [(i, b"", op, args, "") for i, (op, args) in enumerate(ops)],
    })
    rows = generator.usecode.extract_say_lines(function)
    assert [row["speaker_func_id"] for row in rows] == [0x401, 0x445, 0x445]
