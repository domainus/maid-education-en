#!/usr/bin/env python3
"""Validate translation JSON files and print progress statistics."""

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TRANSLATIONS_DIR = REPO_ROOT / "translations"

JP_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


def main():
    scn_dir = TRANSLATIONS_DIR / "scenarios"
    files = sorted(scn_dir.glob("*.json"))
    if not files:
        print("No scenario JSON files found. Run scripts/extract.py first.")
        sys.exit(1)

    total_lines = 0
    translated_lines = 0
    warnings = []
    errors = []

    # Optional pixel line-wrap check using the game's embedded font (32px, max 3 lines in 1155px box)
    wrap_font = None
    try:
        from PIL import ImageFont
        font_matches = list((REPO_ROOT / "extracted" / "data" / "_hxv4_hash" / "122C5CA31EF46C1F").glob("00000024_*.otf"))
        if font_matches:
            wrap_font = ImageFont.truetype(str(font_matches[0]), 32)
    except Exception:
        pass

    def wrapped_line_count(text: str) -> int:
        clean = re.sub(r"%[^;]*;", "", text)
        lines = 0
        for para in clean.split("\\n"):
            cur = ""
            for w in para.split(" "):
                cand = w if not cur else (cur + " " + w)
                if wrap_font.getlength(cand) <= 1155:
                    cur = cand
                else:
                    if cur:
                        lines += 1
                    cur = w
            lines += 1
        return lines

    print(f"{'Scenario':28s} {'Done':>6s} / {'Total':<6s} {'Pct':>6s}")
    print("-" * 52)
    for fn in files:
        data = json.loads(fn.read_text(encoding="utf-8"))
        entries = data.get("entries", [])
        done = 0
        for e in entries:
            en = (e.get("en") or "").strip()
            if not en:
                continue
            done += 1
            # Check for leftover Japanese characters
            if JP_RE.search(en):
                warnings.append(f"{fn.name}#{e['id']}: leftover Japanese chars in EN: {en[:60]!r}")
            # Check %d; pause tag preservation
            if "%d;" in e.get("jp", "") and "%d;" not in en:
                warnings.append(f"{fn.name}#{e['id']}: missing %d; tag in EN")
            # Check stray unclosed formatting tags
            if re.search(r"%[a-zA-Z][^;\s]*$", en):
                errors.append(f"{fn.name}#{e['id']}: unclosed % tag: {en[:60]!r}")
            # KiriKiri PSB scripts require literal \\n (not raw 0x0A newline)
            if "\n" in en or "\r" in en:
                errors.append(f"{fn.name}#{e['id']}: raw newline in EN (use literal \\\\n): {en[:60]!r}")
            # Check balanced quotes and parens
            if en.count('"') % 2 != 0:
                errors.append(f"{fn.name}#{e['id']}: unbalanced double quotes: {en[:60]!r}")
            if en.count("(") != en.count(")"):
                errors.append(f"{fn.name}#{e['id']}: unbalanced parentheses: {en[:60]!r}")
            # Check pixel line wrap (max 3 lines in 1189x156 textbox at 32px)
            if wrap_font is not None:
                nlines = wrapped_line_count(en)
                if nlines > 3:
                    warnings.append(f"{fn.name}#{e['id']}: wraps to {nlines} lines at 32px: {en[:60]!r}")
            elif len(en) > 260:
                warnings.append(f"{fn.name}#{e['id']}: long line ({len(en)} chars): {en[:60]!r}")

        total_lines += len(entries)
        translated_lines += done
        pct = (100.0 * done / len(entries)) if entries else 100.0
        marker = " *" if done > 0 else ""
        print(f"{data['name']:28s} {done:6d} / {len(entries):<6d} {pct:5.1f}%{marker}")

    print("-" * 52)
    pct_all = (100.0 * translated_lines / total_lines) if total_lines else 0.0
    print(f"{'TOTAL':28s} {translated_lines:6d} / {total_lines:<6d} {pct_all:5.1f}%")

    if warnings:
        print(f"\nWarnings ({len(warnings)}):")
        for w in warnings[:30]:
            print("  WARN:", w)
        if len(warnings) > 30:
            print(f"  ... and {len(warnings) - 30} more")

    if errors:
        print(f"\nERRORS ({len(errors)}):")
        for err in errors:
            print("  ERR:", err)
        sys.exit(1)


if __name__ == "__main__":
    main()
