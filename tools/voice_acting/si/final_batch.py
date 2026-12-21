"""Additional SI dialogue sources for the final all-NPC rendering pass."""

import re

import disassemble_usecode as uc


def suffix(text):
    # Match VoiceActingManager, including unmatched quotation marks.
    text = text.strip(" \t\r\n")
    while text.startswith("「") and text.endswith("」"):
        text = text[1:-1]
    value = 2166136261
    for byte in text.encode("utf-8"):
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return f"_v{value:08x}"


def segments(row):
    """Recover fixed segments even if another segment has an unknown variable."""
    if not row["has_var"]:
        return [row["text"]]
    if row["total_segments"] > 1 and "<" not in row["text"]:
        return [row["text"]]
    variants = row["text_variants"] or []
    result = []
    for variant in variants:
        parts = [p.lstrip("*") for p in variant.split("~") if p.lstrip("*")]
        if len(parts) == row["total_segments"]:
            result.append(parts[row["segment"]])
    return list(dict.fromkeys(result))


def literal_expression(function, index, sources, depth=0):
    """Read a postfix string expression ending immediately before an argument."""
    if index < 0 or depth > 12:
        return [], index
    _, _, op, args, _ = function["instructions"][index]
    if op == "pushs":
        return [function["strings"].get(args[0], "")], index - 1
    if op == "push" and args:
        return uc.finite_string_options(sources, args[0]) or [], index - 1
    if op == "add":
        right, index = literal_expression(function, index - 1, sources, depth + 1)
        left, index = literal_expression(function, index, sources, depth + 1)
        if len(left) * len(right) <= 32:
            return [a + b for a in left for b in right], index
    return [], index


def interjections(functions, returns, npcs, companions):
    """0x0992 selects a party member and forwards dialogue to 0x094e."""
    helper = functions.get(0x94e)
    if not helper or helper["data_segment"][13:14] != b"\x00":
        return
    for function in functions.values():
        externs = function["externs"]
        if not {0x94e, 0x992}.intersection(externs):
            continue
        sources = uc.trace_variable_sources(function, returns)
        code = function["instructions"]
        selected = set()
        for i, (_, _, op, args, _) in enumerate(code):
            if op == "pop" and args:
                selected.discard(args[0])
                prev = code[i - 1]
                if i and prev[2] == "call" and prev[3][0] < len(externs) and externs[prev[3][0]] == 0x992:
                    selected.add(args[0])
            if i < 2 or op != "call" or args[0] >= len(externs):
                continue
            target = externs[args[0]]
            _, _, kind, arg, _ = code[i - 1]
            if target == 0x992 and kind == "pushi" and arg[0] != 0:
                speakers = companions
            elif target == 0x94e and kind == "pushi" and -arg[0] in npcs:
                speakers = [-arg[0]]
            elif target == 0x94e and kind == "push" and arg and arg[0] in selected:
                speakers = companions
            else:
                continue
            values, _ = literal_expression(function, i - 2, sources)
            for raw in values:
                try:
                    text = raw.encode("latin-1").decode("utf-8")
                except UnicodeError:
                    continue
                if not re.search("[一-鿿]", text) or re.search(r"[<>~*]", text):
                    continue
                for number in speakers:
                    if number in npcs:
                        filename = f"094e_d_0{suffix(text)}_npc{number}.wav"
                        yield {"filename": filename, "npc": npcs[number],
                               "text": text.strip().strip("@「」"), "finite_variant": True,
                               "speaker_source": "interjection"}


def reviewed_dialogue(base, template, npcs):
    """Only substitute reviewed SI shop values, keyed by both script and offset."""
    if base == "043e_92_9f_0" and template == "「歡迎，<VAR>。我能為你提供什麼服務？」":
        # Player names are arbitrary. Leave the name in subtitles only.
        yield {"filename": base + "_npc62.wav", "npc": npcs[62],
               "text": "歡迎。我能為你提供什麼服務？", "speaker_source": "reviewed"}
        return
    prices = {
        "0842_145_168_0": ("「鎮上最好的皮甲一套要 <VAR> 蒙里他利幣！」", "75"),
        "0842_3dc_3f6_0": ("「啊，只要低廉的 <VAR> 蒙里他利幣，我就能賣你一把好鏟子。」", "40"),
        "0842_56b_5a2_1ab_0": ("「我的肉乾保存完好，可以放好幾個月，<VAR>。兩條我的價格是 <VAR> 蒙里他利幣。」", "6"),
        "0844_76c_711_0": ("「如果你認為我會接受這種荒謬的出價，那你一定是瘋了！維持我先前的價格，<VAR> 蒙里他利幣。」", "6"),
    }
    if base not in prices or prices[base][0] != template:
        return
    line = template.replace("<VAR> 蒙里他利幣", prices[base][1] + " 蒙里他利幣")
    for title in (["女士", "先生"] if "<VAR>" in line else [""]):
        text = line.replace("<VAR>", title)
        yield {"filename": base + suffix(text) + "_npc68.wav", "npc": npcs[68],
               "text": text[1:-1], "finite_variant": True, "speaker_source": "reviewed"}
