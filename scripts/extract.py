#!/usr/bin/env python3
"""Extract all translatable scenario scripts and UI text files into translations/."""

import argparse
import glob
import json
import os
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EXTRACTED = REPO_ROOT / "extracted" / "data"
TRANSLATIONS_DIR = REPO_ROOT / "translations"

# Hxv4 directory hashes in data.xp3
DIR_SCN = "0FD3480DDD67B91E"
DIR_OTHERS = "A97A76B1E13323F2"
DIR_MAIN = "F051058EFED71C42"
DIR_ROOT = "94D4A97C61498621"
DIR_FONT = "122C5CA31EF46C1F"

# Known UI/system UTF-16LE text files to extract for translation
UI_TEXT_FILES = [
    ("appconfig.tjs", DIR_ROOT, "00000001_"),
    ("help_extra.txt", DIR_OTHERS, "00000097_"),
    ("help_file.txt", DIR_OTHERS, "00000098_"),
    ("help_opt.txt", DIR_OTHERS, "00000099_"),
    ("help_stand.txt", DIR_OTHERS, "0000009a_"),
    ("help_win.txt", DIR_OTHERS, "0000009b_"),
    ("help_tips.txt", DIR_MAIN, "00000077_"),
    ("soundlist.csv", DIR_MAIN, "00000089_"),
    ("version.ks", DIR_MAIN, "00000096_"),
    ("editstandtext.tjs", DIR_MAIN, "00000070_"),
]


def psb_to_py(node):
    if isinstance(node, dict) and "$type" in node:
        t = node["$type"]
        if t in ("object", "dict"):
            return {e["key"]: psb_to_py(e["value"]) for e in node.get("entries", [])}
        if t in ("array", "list"):
            return [psb_to_py(x) for x in node.get("items", [])]
        if "value" in node:
            return node["value"]
        return None
    return node


def strip_jp_tags(text: str) -> str:
    # Remove KAGEx inline formatting tags like %p-1; %fＭＳ ゴシック; %p; %fuser;
    s = re.sub(r"%[^;]*;", "", text)
    # Remove ruby annotations [ruby,n] or [ruby]
    s = re.sub(r"\[[^\]]*\]", "", s)
    return s


def read_utf16_or_utf8(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xff\xfe"):
        return raw[2:].decode("utf-16le")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8")
    return raw.decode("utf-8")


def extract_scenarios(extracted_root: Path, preserve_existing: bool = True):
    out_dir = TRANSLATIONS_DIR / "scenarios"
    out_dir.mkdir(parents=True, exist_ok=True)
    scn_dir = extracted_root / "_hxv4_hash" / DIR_SCN

    index = []
    total_lines = 0

    for json_path in sorted(scn_dir.glob("*.bin.json")):
        doc = json.loads(json_path.read_text(encoding="utf-8"))
        root = psb_to_py(doc["psb"]["root"])
        if not isinstance(root, dict) or "scenes" not in root:
            continue
        scn_name = root.get("name", "")
        if not scn_name or scn_name.startswith("test_"):
            continue

        stem = scn_name[:-4] if scn_name.endswith(".txt") else scn_name
        out_file = out_dir / f"{stem}.json"

        existing_map = {}
        existing_title_en = ""
        if preserve_existing and out_file.exists():
            prev = json.loads(out_file.read_text(encoding="utf-8"))
            existing_title_en = prev.get("scene_title_en", "")
            for e in prev.get("entries", []):
                key = (e["scene_idx"], e["text_idx"])
                existing_map[key] = (e.get("en", ""), e.get("speaker_en", ""))

        bin_path = json_path.with_suffix("")  # strips .json -> .bin
        source_bin_rel = str(bin_path.relative_to(extracted_root))
        source_json_rel = str(json_path.relative_to(extracted_root))

        entries = []
        scene_title_jp = ""
        for s_idx, sc in enumerate(root.get("scenes") or []):
            if not isinstance(sc, dict):
                continue
            if sc.get("title") and not scene_title_jp:
                scene_title_jp = sc["title"]
            for t_idx, t in enumerate(sc.get("texts") or []):
                if not isinstance(t, list) or len(t) < 2:
                    continue
                raw_spk = t[0] if isinstance(t[0], str) else None
                langs = t[1]
                if not isinstance(langs, list) or not langs:
                    continue
                l0 = langs[0]
                if not isinstance(l0, list) or len(l0) < 2:
                    continue
                disp_spk = l0[0] if isinstance(l0[0], str) else None
                jp_fmt = l0[1] if isinstance(l0[1], str) else ""
                jp_plain = l0[3] if len(l0) > 3 and isinstance(l0[3], str) else strip_jp_tags(jp_fmt)
                tags = re.findall(r"%[^;]*;", jp_fmt)
                prev_en, prev_spk_en = existing_map.get((s_idx, t_idx), ("", ""))
                entries.append(
                    {
                        "id": len(entries),
                        "scene_idx": s_idx,
                        "text_idx": t_idx,
                        "speaker_raw": raw_spk,
                        "speaker_disp_jp": disp_spk,
                        "speaker_en": prev_spk_en,
                        "jp": jp_fmt,
                        "jp_plain": jp_plain,
                        "en": prev_en,
                        "tags": tags,
                    }
                )

        payload = {
            "name": stem,
            "source_file": f"{scn_name}.scn",
            "source_bin_rel": source_bin_rel,
            "source_json_rel": source_json_rel,
            "scene_title_jp": scene_title_jp,
            "scene_title_en": existing_title_en,
            "line_count": len(entries),
            "entries": entries,
        }
        out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        total_lines += len(entries)
        index.append(
            {
                "name": stem,
                "file": f"scenarios/{stem}.json",
                "source_file": f"{scn_name}.scn",
                "scene_title_jp": scene_title_jp,
                "line_count": len(entries),
            }
        )

    index.sort(key=lambda x: x["name"])
    (TRANSLATIONS_DIR / "index.json").write_text(
        json.dumps({"total_files": len(index), "total_lines": total_lines, "scenarios": index}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Extracted {len(index)} scenario files ({total_lines} lines) -> {out_dir}")


def extract_ui(extracted_root: Path):
    ui_src_dir = TRANSLATIONS_DIR / "ui" / "source_jp"
    ui_src_dir.mkdir(parents=True, exist_ok=True)
    for target_name, dir_hash, prefix in UI_TEXT_FILES:
        matches = list((extracted_root / "_hxv4_hash" / dir_hash).glob(f"{prefix}*"))
        if not matches:
            print(f"WARNING: missing UI file {target_name} ({dir_hash}/{prefix}*)")
            continue
        txt = read_utf16_or_utf8(matches[0])
        (ui_src_dir / target_name).write_text(txt, encoding="utf-8")
    print(f"Extracted {len(UI_TEXT_FILES)} UI reference text files -> {ui_src_dir}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extracted", type=Path, default=DEFAULT_EXTRACTED)
    parser.add_argument("--overwrite", action="store_true", help="Do not preserve existing translations")
    args = parser.parse_args()
    extract_scenarios(args.extracted, preserve_existing=not args.overwrite)
    extract_ui(args.extracted)


if __name__ == "__main__":
    main()
