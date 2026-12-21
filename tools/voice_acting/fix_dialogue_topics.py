"""Build corrected usecode from the audited releases, without editing the input.

Usage: python3 fix_dialogue_topics.py INPUT OUTPUT
Existing strings stay at their original function-relative offsets for voice lookup.
Only the listed PUSHS instructions are redirected, never NPC speech (ADDSI).
"""
import argparse
import hashlib
from pathlib import Path

from disassemble_usecode import parse_function, read2, skip_symbol_table

VERSIONS = {
    "20ca467ffe89bf6021c443c0d74de604965ee6b70904f4860f03ed97c0893615": "bg",
    "f42d34087963e0164e733b6a09d46d6326b34364eed4b7a26ab9689341edcdd8": "dual",
    "2cde810b3e41d43d3c45db17f7bea8343cb778af83744909d7d9c1131112199b": "si",
    "28e139606d7abd4cb06096a2d6bc59cbb4eda5d0a0dd304b33e6d735b17b7852": "si-original",
}

# Function, instruction offsets, original ZH and dual suffix, new ZH and suffix.
BG = [
    (0x402, [0x212, 0x21c, 0x228], "鐵匠鋪", "shop", "鐵匠鋪", "smithy"),
    (0x402, [0x63c, 0x64e, 0x65a], "鐵匠鋪", "shop", "店鋪位置", "shop"),
    (0x40a, [0x172], "黏怪", "slime", "史萊姆", "slime"),
    (0x40a, [0x68e, 0x69e, 0x6a6], "鳥身女妖 (harpies)", "harpies", "鳥身女妖", "harpies"),
    (0x425, [0x1dc, 0x1e6, 0x20f], "狂歡", "carousing", "狂歡", "revel"),
    (0x425, [0x216, 0x21d, 0x229], "狂歡", "carousing", "狂歡活動", "revelry"),
    (0x43d, [0x9a, 0x293, 0x2ba], "職業", "job", "找工作", "work"),
    (0x47a, [0x118, 0x122, 0x132], "職業", "job", "工作近況", "work"),
    (0x486, [0xdf, 0xe6, 0xf8], "職業", "job", "謀生方式", "occupation"),
    (0x488, [0x19b, 0x1ac, 0x1e1], "職業", "job", "Robin 的職業", "profession"),
    (0x48f, [0x328, 0x337, 0x343], "配方", "formula", "調製方法", "recipe"),
    (0x4ba, [0x1f1, 0x202, 0x20e], "職業", "job", "勸說進度", "working"),
]

SI = [
    (0x41a, [0x6ef, 0x6f6, 0x6fe], "法術", "魔法"),
    (0x42a, [0x17c, 0x7be, 0x7c6], "傳說", "軼聞"),
    (0x445, [0x8e1, 0x8eb, 0x8f3], "騎士考驗", "考驗地點"),
    (0x816, [0x1e, 0x2d5], "Guilders", "吉爾得幣"),
    (0x816, [0x2e], "Gold Coins", "金幣"),
    (0x876, [0x9f], "巨蛇之杖", "巨蛇法杖"),
    (0x876, [0xb1], "解釋考驗", "解釋試煉"),
    (0x965, [0x4c], "理念", "哲學"),
]


def build(blob):
    version = VERSIONS.get(hashlib.sha256(blob).hexdigest())
    if not version:
        raise ValueError("Unrecognized or already patched usecode. Refusing offset edits.")
    if version.startswith("si"):
        edits = SI.copy()
        if version == "si-original":
            edits.append((0x44e, [0x19a], "買", "買賣"))
    else:
        def label(zh, en):
            return f"{zh}({en})" if version == "dual" else zh
        edits = [(f, ips, label(a, b), label(c, d)) for f, ips, a, b, c, d in BG]

    pos = 0
    result = bytearray()
    pending = {f for f, *_ in edits}
    while pos < len(blob):
        start = skip_symbol_table(blob, pos)
        f, body, extended, end = parse_function(blob, start)
        if f not in pending:
            result.extend(blob[pos:end])
            pos = end
            continue
        pending.remove(f)
        width = 4 if extended else 2
        size = int.from_bytes(body[:width], "little")
        data = bytearray(body[width:width + size])
        code = bytearray(body[width + size:])
        base = 6 + 2 * read2(code, 4)
        for target, ips, old, new in edits:
            if target != f or old == new:
                continue
            text = new.encode() + b"\0"
            offset = data.find(text)
            if offset < 0:
                offset = len(data)
                data.extend(text)
            for ip in ips:
                at = base + ip
                original = read2(code, at + 1)
                if code[at] != 0x1d or not data.startswith(old.encode() + b"\0", original):
                    raise ValueError(f"Unexpected operand at {f:04x}+{ip:04x}")
                code[at+1:at+3] = offset.to_bytes(2, "little")
        # Both standard and extended headers end with the function length.
        result.extend(blob[pos:end - len(body) - width])
        result.extend((width + len(data) + len(code)).to_bytes(width, "little"))
        result.extend(len(data).to_bytes(width, "little"))
        result.extend(data)
        result.extend(code)
        pos = end
    if pending:
        raise ValueError(f"Missing functions: {pending}")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    patched = build(args.source.read_bytes())
    with args.output.open("xb") as stream:
        stream.write(patched)
