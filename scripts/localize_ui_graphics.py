#!/usr/bin/env python3
"""Reproducibly generate localized English UI .pimg files from extracted data.xp3 assets.

Localizes all 7 Japanese UI .pimg screens in the game:
  - dialog.pimg:       All 15 confirmation dialog message & checkbox layers.
  - file.pimg:         All 27 Save/Load screen button plates (normal / over / on).
  - option.pimg:       All Config buttons, toggles, character voice nameplates,
                       tab section captions (System, Message, Sound, Dialog),
                       and the entire Keyboard Shortcuts diagram.
  - extra.pimg:        All 30 Extra Gallery navigation & Favorite edit buttons.
  - extra_cgview.pimg: All 3 CG Viewer Back button states.
  - extra_stand.pimg:  All 30 Standing Character Gallery buttons & category labels.
  - extra_voice.pimg:  All 30 Favorite Voice Gallery navigation & edit buttons.
"""

import argparse
import shutil
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EXTRACTED = REPO_ROOT / "extracted" / "data"
PACKER_BIN = REPO_ROOT / "src" / "patch_packer" / "target" / "release" / "maid-patch-pack"

DIR_UIPSD = "AF5FB0494CCF915F"
DIR_FONT = "122C5CA31EF46C1F"
DIR_SYSIMG = "6B00759063C1F50E"


def load_font(extracted_root: Path, bold: bool = False, size: int = 20) -> ImageFont.FreeTypeFont:
    font_dir = extracted_root / "_hxv4_hash" / DIR_FONT
    prefix = "00000022_" if bold else "00000024_"
    matches = list(font_dir.glob(f"{prefix}*.otf"))
    if matches:
        return ImageFont.truetype(str(matches[0]), size)
    return ImageFont.load_default()


def draw_centered_text(
    img: Image.Image,
    text: str,
    extracted_root: Path,
    color: tuple[int, int, int, int],
    max_font_size: int = 22,
    min_font_size: int = 11,
    bold: bool = False,
    pad_x: int = 6,
    y_offset: int = 0,
    box: tuple[int, int, int, int] | None = None,
):
    draw = ImageDraw.Draw(img)
    if box is None:
        x0, y0, x1, y1 = 0, 0, img.width, img.height
    else:
        x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    chosen = None
    for sz in range(max_font_size, min_font_size - 1, -1):
        font = load_font(extracted_root, bold=bold, size=sz)
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        if tw <= w - pad_x * 2 and th <= h - 4:
            chosen = (font, bbox, tw, th)
            break
    if chosen is None:
        font = load_font(extracted_root, bold=bold, size=min_font_size)
        bbox = draw.textbbox((0, 0), text, font=font)
        chosen = (font, bbox, bbox[2] - bbox[0], bbox[3] - bbox[1])
    font, bbox, tw, th = chosen
    x = x0 + (w - tw) / 2.0 - bbox[0]
    y = y0 + (h - th) / 2.0 - bbox[1] + y_offset
    draw.text((x, y), text, font=font, fill=color)


def draw_left_text(
    img: Image.Image,
    text: str,
    extracted_root: Path,
    box: tuple[int, int, int, int],
    color: tuple[int, int, int, int] = (242, 242, 246, 255),
    max_font_size: int = 18,
    min_font_size: int = 11,
):
    draw = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    chosen = None
    for sz in range(max_font_size, min_font_size - 1, -1):
        font = load_font(extracted_root, bold=False, size=sz)
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        if tw <= w - 4 and th <= h - 2:
            chosen = (font, bbox, tw, th)
            break
    if chosen is None:
        font = load_font(extracted_root, bold=False, size=min_font_size)
        bbox = draw.textbbox((0, 0), text, font=font)
        chosen = (font, bbox, bbox[2] - bbox[0], bbox[3] - bbox[1])
    font, bbox, tw, th = chosen
    x = x0 + 2 - bbox[0]
    y = y0 + (h - th) / 2.0 - bbox[1]
    draw.text((x, y), text, font=font, fill=color)


def clean_rose_header_bar(im: Image.Image, box: tuple[int, int, int, int], label: str, extracted_root: Path):
    """Cleanly replace Japanese text inside a 281x39 dark rose header bar with zero kanji ghosting."""
    x0, y0, x1, y1 = box
    px = im.load()
    base_rgb = (40, 34, 38)
    # Cleanly repaint the entire bar with the exact matte charcoal bar color while preserving exact alpha
    for y in range(y0, y1):
        for x in range(x0, x1):
            _, _, _, a = px[x, y]
            if a > 0:
                px[x, y] = (base_rgb[0], base_rgb[1], base_rgb[2], a)
    # Draw subtle gothic accent border along top and bottom edge of bar
    draw = ImageDraw.Draw(im)
    draw.line([(x0, y0), (x1 - 1, y0)], fill=(72, 62, 68, 220))
    draw.line([(x0, y1 - 1), (x1 - 1, y1 - 1)], fill=(72, 62, 68, 220))
    draw_centered_text(
        im,
        label,
        extracted_root,
        color=(244, 244, 248, 255),
        max_font_size=20,
        min_font_size=13,
        bold=False,
        pad_x=10,
        box=box,
    )


def erase_plate_center_and_draw(
    orig: Image.Image,
    label: str,
    extracted_root: Path,
    state: str,
    plate_kind: str,
) -> Image.Image:
    im = orig.copy().convert("RGBA")
    w, h = im.size
    draw = ImageDraw.Draw(im)

    if plate_kind == "small_normal":
        bg = im.getpixel((2, 2))
        draw.rectangle([0, 0, w - 1, h - 1], fill=bg)
        color = (232, 232, 236, 255)
        draw_centered_text(im, label, extracted_root, color=color, max_font_size=16, pad_x=6)
    elif plate_kind == "small_framed":
        bg = im.getpixel((10, h // 2))
        draw.rectangle([10, 11, w - 11, h - 12], fill=bg)
        if state == "on":
            color = (24, 24, 28, 255)
        elif state == "over":
            color = (218, 24, 92, 255)
        else:
            color = (232, 232, 236, 255)
        draw_centered_text(im, label, extracted_root, color=color, max_font_size=17, pad_x=14)
    elif plate_kind == "header_bar":
        clean_rose_header_bar(im, (0, 0, w, h), label, extracted_root)
    elif plate_kind == "cgview_back":
        bg = im.getpixel((20, h // 2))
        draw.rectangle([18, 9, w - 19, h - 10], fill=bg)
        color = (22, 22, 26, 255) if state == "on" else ((220, 22, 92, 255) if state == "over" else (235, 235, 240, 255))
        draw_centered_text(im, label, extracted_root, color=color, max_font_size=18, pad_x=20)
    elif plate_kind == "stand_btn":
        bg = (255, 255, 255, 255) if state == "on" else (43, 37, 44, 255)
        draw.rectangle([16, 10, w - 17, h - 11], fill=bg)
        color = (22, 22, 26, 255) if state == "on" else ((220, 22, 92, 255) if state == "over" else (235, 235, 240, 255))
        draw_centered_text(im, label, extracted_root, color=color, max_font_size=18, min_font_size=12, pad_x=22)
    elif plate_kind == "stand_label":
        bg = (43, 37, 44, 255)
        draw.rectangle([22, 10, w - 23, h - 11], fill=bg)
        draw_left_text(im, label, extracted_root, (36, 8, w - 28, h - 8), color=(238, 238, 242, 255), max_font_size=22, min_font_size=14)
    elif plate_kind == "stand_wide":
        bg = (255, 255, 255, 255) if state == "on" else (43, 37, 44, 255)
        draw.rectangle([26, 12, w - 27, h - 13], fill=bg)
        color = (22, 22, 26, 255) if state == "on" else ((220, 22, 92, 255) if state == "over" else (235, 235, 240, 255))
        draw_centered_text(im, label, extracted_root, color=color, max_font_size=20, pad_x=30)
    else:
        bg = im.getpixel((30, h // 2))
        draw.rectangle([28, 12, w - 29, h - 13], fill=bg)
        if state == "on":
            color = (22, 22, 26, 255)
        elif state == "over":
            color = (220, 22, 92, 255)
        else:
            color = (235, 235, 240, 255)
        draw_centered_text(im, label, extracted_root, color=color, max_font_size=22, pad_x=30)

    return im


def localize_dialog(extracted_root: Path, work_dir: Path, out_pimg: Path):
    src_bin = next((extracted_root / "_hxv4_hash" / DIR_UIPSD).glob("0000036a_*.bin"))
    dump_dir = work_dir / "dialog_dump"
    repl_dir = work_dir / "dialog_repl"
    for d in (dump_dir, repl_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    subprocess.run([str(PACKER_BIN), "dump-pimg", str(src_bin), str(dump_dir)], check=True)

    dialog_texts = {
        11: ("Don't ask again", 14, (220, 220, 225, 255)),
        13: ("Load this data?", 20, (245, 245, 248, 255)),
        14: ("Save here?", 20, (245, 245, 248, 255)),
        15: ("Overwrite?", 20, (245, 245, 248, 255)),
        16: ("Quick-load data?", 20, (245, 245, 248, 255)),
        17: ("Quick-save here?", 20, (245, 245, 248, 255)),
        18: ("Jump to this scene?", 20, (245, 245, 248, 255)),
        19: ("Return to title?", 20, (245, 245, 248, 255)),
        20: ("Overwrite save?", 20, (245, 245, 248, 255)),
        21: ("Delete this data?", 20, (245, 245, 248, 255)),
        22: ("Exit the game?", 20, (245, 245, 248, 255)),
        23: ("Return to Gallery?", 20, (245, 245, 248, 255)),
        24: ("Reset to defaults?", 20, (245, 245, 248, 255)),
        25: ("Return to prev choice?", 19, (245, 245, 248, 255)),
        26: ("Jump to next choice?", 19, (245, 245, 248, 255)),
    }

    for res_idx, (label, max_sz, color) in dialog_texts.items():
        orig = Image.open(dump_dir / f"res_{res_idx:03d}.png").convert("RGBA")
        canvas = Image.new("RGBA", orig.size, (0, 0, 0, 0))
        draw_centered_text(canvas, label, extracted_root, color=color, max_font_size=max_sz, pad_x=2)
        canvas.save(repl_dir / f"res_{res_idx:03d}.png")

    subprocess.run([str(PACKER_BIN), "patch-pimg", str(src_bin), str(repl_dir), str(out_pimg)], check=True)


def localize_file_screen(extracted_root: Path, work_dir: Path, out_pimg: Path):
    src_bin = next((extracted_root / "_hxv4_hash" / DIR_UIPSD).glob("00000377_*.bin"))
    dump_dir = work_dir / "file_dump"
    repl_dir = work_dir / "file_repl"
    for d in (dump_dir, repl_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    subprocess.run([str(PACKER_BIN), "dump-pimg", str(src_bin), str(dump_dir)], check=True)

    buttons = {
        12: ("Copy Data", "normal", "small_normal"),
        13: ("Swap Data", "normal", "small_normal"),
        14: ("Delete Data", "normal", "small_normal"),
        15: ("Edit Comment", "normal", "small_normal"),
        17: ("Copy Data", "on", "small_framed"),
        19: ("Swap Data", "on", "small_framed"),
        20: ("Delete Data", "on", "small_framed"),
        21: ("Edit Comment", "on", "small_framed"),
        29: ("Copy Data", "over", "small_framed"),
        32: ("Swap Data", "over", "small_framed"),
        33: ("Delete Data", "over", "small_framed"),
        34: ("Edit Comment", "over", "small_framed"),
        22: ("LOAD", "on", "large"),
        23: ("SAVE", "on", "large"),
        25: ("EXIT", "on", "large"),
        26: ("CONFIG", "on", "large"),
        27: ("BACK", "on", "large"),
        28: ("LOAD", "normal", "large"),
        30: ("SAVE", "normal", "large"),
        36: ("EXIT", "normal", "large"),
        38: ("CONFIG", "normal", "large"),
        39: ("BACK", "normal", "large"),
        35: ("LOAD", "over", "large"),
        37: ("SAVE", "over", "large"),
        40: ("EXIT", "over", "large"),
        41: ("CONFIG", "over", "large"),
        42: ("BACK", "over", "large"),
    }

    for res_idx, (label, state, kind) in buttons.items():
        orig = Image.open(dump_dir / f"res_{res_idx:03d}.png").convert("RGBA")
        out_im = erase_plate_center_and_draw(orig, label, extracted_root, state, kind)
        out_im.save(repl_dir / f"res_{res_idx:03d}.png")

    subprocess.run([str(PACKER_BIN), "patch-pimg", str(src_bin), str(repl_dir), str(out_pimg)], check=True)


def localize_option_screen(extracted_root: Path, work_dir: Path, out_pimg: Path):
    src_bin = next((extracted_root / "_hxv4_hash" / DIR_UIPSD).glob("0000039b_*.bin"))
    dump_dir = work_dir / "option_dump"
    repl_dir = work_dir / "option_repl"
    for d in (dump_dir, repl_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    subprocess.run([str(PACKER_BIN), "dump-pimg", str(src_bin), str(dump_dir)], check=True)

    # 1. All Japanese buttons & character voice nameplates
    buttons = {
        # Bottom nav buttons (230x61)
        62: ("TITLE", "on", "large"),
        96: ("TITLE", "over", "large"),
        82: ("TITLE", "normal", "large"),
        65: ("RESET ALL", "on", "large"),
        98: ("RESET ALL", "over", "large"),
        87: ("RESET ALL", "normal", "large"),
        55: ("EXIT", "on", "large"),
        89: ("EXIT", "over", "large"),
        76: ("EXIT", "normal", "large"),
        64: ("BACK", "on", "large"),
        97: ("BACK", "over", "large"),
        85: ("BACK", "normal", "large"),
        # System toggles
        45: ("Window", "on", "small_framed"),
        69: ("Window", "over", "small_framed"),
        29: ("Window", "normal", "small_normal"),
        48: ("Fullscreen", "on", "small_framed"),
        72: ("Fullscreen", "over", "small_framed"),
        32: ("Fullscreen", "normal", "small_normal"),
        43: ("Stop", "on", "small_framed"),
        67: ("Stop", "over", "small_framed"),
        27: ("Stop", "normal", "small_normal"),
        42: ("Continue", "on", "small_framed"),
        66: ("Continue", "over", "small_framed"),
        25: ("Continue", "normal", "small_normal"),
        # Message toggles
        47: ("Voice Wait", "on", "small_framed"),
        71: ("Voice Wait", "over", "small_framed"),
        31: ("Voice Wait", "normal", "small_normal"),
        46: ("Speed Mode", "on", "small_framed"),
        70: ("Speed Mode", "over", "small_framed"),
        30: ("Speed Mode", "normal", "small_normal"),
        44: ("Normal", "on", "small_framed"),
        68: ("Normal", "over", "small_framed"),
        28: ("Normal", "normal", "small_normal"),
        39: ("All Text", "on", "small_framed"),
        59: ("All Text", "over", "small_framed"),
        21: ("All Text", "normal", "small_normal"),
        50: ("Read Only", "on", "small_framed"),
        73: ("Read Only", "over", "small_framed"),
        34: ("Read Only", "normal", "small_normal"),
        # Character voice nameplates (281x39 dark rose header bars)
        91: ("Tsubaki Rurikawa", "normal", "header_bar"),
        83: ("Poiman", "normal", "header_bar"),
        79: ("Reina", "normal", "header_bar"),
        81: ("Karen", "normal", "header_bar"),
        93: ("Other (Male)", "normal", "header_bar"),
        94: ("Other (Female)", "normal", "header_bar"),
    }

    for res_idx, (label, state, kind) in buttons.items():
        orig = Image.open(dump_dir / f"res_{res_idx:03d}.png").convert("RGBA")
        out_im = erase_plate_center_and_draw(orig, label, extracted_root, state, kind)
        out_im.save(repl_dir / f"res_{res_idx:03d}.png")

    # 2. Color picker transparent captions (res_022 Unread Color, res_024 Read Color)
    for res_idx, label in [(22, "Unread Color"), (24, "Read Color")]:
        orig = Image.open(dump_dir / f"res_{res_idx:03d}.png").convert("RGBA")
        canvas = Image.new("RGBA", orig.size, (0, 0, 0, 0))
        draw_centered_text(canvas, label, extracted_root, color=(244, 244, 248, 255), max_font_size=18, pad_x=2)
        canvas.save(repl_dir / f"res_{res_idx:03d}.png")

    # 3. Four tab section caption sheets (281x39 dark rose bars)
    caption_sheets = {
        106: [
            ((0, 0, 281, 39), "Display Mode"),
            ((563, 0, 844, 39), "Visual Effects"),
            ((1111, 0, 1392, 39), "Auto After Choice"),
            ((0, 135, 281, 174), "Cut Voice on Click"),
            ((563, 135, 844, 174), "Auto Cursor Move"),
            ((1111, 135, 1392, 174), "Skip After Choice"),
        ],
        113: [
            ((0, 0, 281, 39), "Master Volume"),
            ((498, 0, 779, 39), "Sound Effects"),
            ((1117, 0, 1398, 39), "Character Voices"),
            ((0, 152, 281, 193), "BGM Volume"),
            ((495, 152, 776, 193), "BGM During Voice"),
            ((0, 303, 281, 342), "BGM Title Pop-up"),
        ],
        121: [
            ((0, 0, 281, 39), "Text Speed"),
            ((563, 0, 844, 39), "Window Opacity"),
            ((0, 135, 281, 174), "Auto Mode Speed"),
            ((1111, 228, 1392, 267), "Text Colors"),
            ((0, 268, 281, 307), "Auto Mode Timing"),
            ((563, 268, 844, 307), "Font Selection"),
            ((0, 403, 281, 442), "Read Choice Color"),
            ((563, 403, 844, 442), "Unread Text Skip"),
            ((0, 538, 281, 577), "Read Text Color"),
            ((563, 538, 844, 577), "CTRL Fast Skip"),
        ],
        122: [
            ((0, 0, 281, 39), "Confirm Save"),
            ((563, 0, 844, 39), "Confirm Log Jump"),
            ((1111, 0, 1392, 39), "Confirm Reset"),
            ((0, 135, 281, 174), "Confirm Overwrite"),
            ((563, 135, 844, 174), "Confirm Next Choice"),
            ((1111, 135, 1392, 174), "Confirm Exit Replay"),
            ((0, 268, 281, 307), "Confirm Load"),
            ((563, 268, 844, 307), "Confirm Prev Choice"),
            ((0, 403, 281, 442), "Confirm Quick Save"),
            ((563, 403, 844, 442), "Confirm Title Return"),
            ((0, 538, 281, 577), "Confirm Quick Load"),
            ((563, 538, 844, 577), "Confirm Exit Game"),
        ],
    }

    for res_idx, items in caption_sheets.items():
        im = Image.open(dump_dir / f"res_{res_idx:03d}.png").convert("RGBA")
        for box, label in items:
            clean_rose_header_bar(im, box, label, extracted_root)
        im.save(repl_dir / f"res_{res_idx:03d}.png")

    # 4. Keyboard Shortcuts diagram (res_120, 1675x571): erase only JP label boxes beside white keycaps
    sc_im = Image.open(dump_dir / "res_120.png").convert("RGBA")
    sc_draw = ImageDraw.Draw(sc_im)
    shortcut_labels = [
        # Top F-keys (stop strictly before adjacent F-key connector lines!)
        ((308, 0, 675, 30), "About Screen"),
        ((361, 36, 675, 66), "Save Menu"),
        ((411, 72, 675, 102), "Load Menu"),
        ((463, 110, 675, 142), "Toggle Fullscreen"),
        ((775, 0, 1115, 30), "Backlog"),
        ((832, 36, 1115, 66), "Auto Mode"),
        ((880, 72, 1115, 102), "Skip Mode"),
        ((934, 110, 1115, 142), "Config Menu"),
        ((1213, 0, 1620, 30), "Replay Voice"),
        ((1260, 36, 1640, 66), "Return to Title"),
        ((1310, 72, 1650, 102), "Quick Save"),
        ((1367, 110, 1670, 142), "Quick Load"),
        # Left column keys
        ((90, 169, 320, 200), "Cancel"),
        ((90, 246, 300, 277), "Backlog"),
        ((90, 287, 300, 318), "Previous Line"),
        ((90, 328, 300, 359), "Next Choice"),
        ((90, 369, 330, 400), "Toggle Auto Mode"),
        ((90, 408, 290, 439), "Save"),
        ((90, 448, 300, 479), "Skip Mode"),
        # Right column keys
        ((1446, 230, 1674, 261), "Scroll Log Up"),
        ((1446, 280, 1674, 311), "Scroll Log Down"),
        ((1446, 331, 1674, 362), "Hide Message Box"),
        ((1446, 381, 1674, 412), "Advance / Confirm"),
        ((1446, 431, 1674, 462), "Fast Skip"),
        # Bottom row keys
        ((90, 541, 338, 571), "Fast Skip"),
        ((484, 541, 775, 571), "Advance / Confirm"),
        ((874, 541, 1118, 571), "Previous Choice"),
        ((1214, 541, 1322, 571), "Load"),
        ((1418, 541, 1674, 571), "Boss Key"),
    ]
    for box, label in shortcut_labels:
        sc_draw.rectangle(box, fill=(0, 0, 0, 0))
        draw_left_text(sc_im, label, extracted_root, box, max_font_size=19, min_font_size=12)
    sc_im.save(repl_dir / "res_120.png")

    subprocess.run([str(PACKER_BIN), "patch-pimg", str(src_bin), str(repl_dir), str(out_pimg)], check=True)


def localize_extra_screen(extracted_root: Path, work_dir: Path, out_pimg: Path):
    src_bin = next((extracted_root / "_hxv4_hash" / DIR_UIPSD).glob("0000036d_*.bin"))
    dump_dir = work_dir / "extra_dump"
    repl_dir = work_dir / "extra_repl"
    for d in (dump_dir, repl_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    subprocess.run([str(PACKER_BIN), "dump-pimg", str(src_bin), str(dump_dir)], check=True)

    buttons = {
        # Bottom nav buttons (230x61)
        124: ("TITLE", "on", "large"),
        150: ("TITLE", "over", "large"),
        142: ("TITLE", "normal", "large"),
        122: ("EXIT", "on", "large"),
        147: ("EXIT", "over", "large"),
        138: ("EXIT", "normal", "large"),
        126: ("BACK", "on", "large"),
        152: ("BACK", "over", "large"),
        146: ("BACK", "normal", "large"),
        125: ("CONFIG", "on", "large"),
        151: ("CONFIG", "over", "large"),
        143: ("CONFIG", "normal", "large"),
        117: ("LOAD", "on", "large"),
        137: ("LOAD", "over", "large"),
        127: ("LOAD", "normal", "large"),
        119: ("SAVE", "on", "large"),
        140: ("SAVE", "over", "large"),
        130: ("SAVE", "normal", "large"),
        # Favorite edit buttons
        114: ("Delete Data", "on", "small_framed"),
        133: ("Delete Data", "over", "small_framed"),
        106: ("Delete Data", "normal", "small_normal"),
        116: ("Edit Comment", "on", "small_framed"),
        134: ("Edit Comment", "over", "small_framed"),
        108: ("Edit Comment", "normal", "small_normal"),
        113: ("Swap Data", "on", "small_framed"),
        132: ("Swap Data", "over", "small_framed"),
        105: ("Swap Data", "normal", "small_normal"),
        110: ("Copy Data", "on", "small_framed"),
        128: ("Copy Data", "over", "small_framed"),
        100: ("Copy Data", "normal", "small_normal"),
    }

    for res_idx, (label, state, kind) in buttons.items():
        orig = Image.open(dump_dir / f"res_{res_idx:03d}.png").convert("RGBA")
        out_im = erase_plate_center_and_draw(orig, label, extracted_root, state, kind)
        out_im.save(repl_dir / f"res_{res_idx:03d}.png")

    subprocess.run([str(PACKER_BIN), "patch-pimg", str(src_bin), str(repl_dir), str(out_pimg)], check=True)


def localize_extra_cgview(extracted_root: Path, work_dir: Path, out_pimg: Path):
    src_bin = next((extracted_root / "_hxv4_hash" / DIR_UIPSD).glob("00000370_*.bin"))
    dump_dir = work_dir / "extra_cgview_dump"
    repl_dir = work_dir / "extra_cgview_repl"
    for d in (dump_dir, repl_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    subprocess.run([str(PACKER_BIN), "dump-pimg", str(src_bin), str(dump_dir)], check=True)

    buttons = {
        26: ("BACK", "on", "cgview_back"),
        27: ("BACK", "normal", "cgview_back"),
        28: ("BACK", "over", "cgview_back"),
    }
    for res_idx, (label, state, kind) in buttons.items():
        orig = Image.open(dump_dir / f"res_{res_idx:03d}.png").convert("RGBA")
        out_im = erase_plate_center_and_draw(orig, label, extracted_root, state, kind)
        out_im.save(repl_dir / f"res_{res_idx:03d}.png")

    subprocess.run([str(PACKER_BIN), "patch-pimg", str(src_bin), str(repl_dir), str(out_pimg)], check=True)


def localize_extra_stand(extracted_root: Path, work_dir: Path, out_pimg: Path):
    src_bin = next((extracted_root / "_hxv4_hash" / DIR_UIPSD).glob("00000373_*.bin"))
    dump_dir = work_dir / "extra_stand_dump"
    repl_dir = work_dir / "extra_stand_repl"
    for d in (dump_dir, repl_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    subprocess.run([str(PACKER_BIN), "dump-pimg", str(src_bin), str(dump_dir)], check=True)

    buttons = {
        # 191x51 action buttons (on / normal / over)
        12: ("Screenshot", "on", "stand_btn"),
        29: ("Screenshot", "normal", "stand_btn"),
        40: ("Screenshot", "over", "stand_btn"),
        15: ("Hide Window", "on", "stand_btn"),
        37: ("Hide Window", "normal", "stand_btn"),
        48: ("Hide Window", "over", "stand_btn"),
        16: ("Move Character", "on", "stand_btn"),
        39: ("Move Character", "normal", "stand_btn"),
        49: ("Move Character", "over", "stand_btn"),
        18: ("Load Preset", "on", "stand_btn"),
        42: ("Load Preset", "normal", "stand_btn"),
        50: ("Load Preset", "over", "stand_btn"),
        19: ("Save Preset", "on", "stand_btn"),
        43: ("Save Preset", "normal", "stand_btn"),
        52: ("Save Preset", "over", "stand_btn"),
        20: ("Reset Defaults", "on", "stand_btn"),
        44: ("Reset Defaults", "normal", "stand_btn"),
        53: ("Reset Defaults", "over", "stand_btn"),
        22: ("Hide Controls", "on", "stand_btn"),
        46: ("Hide Controls", "normal", "stand_btn"),
        54: ("Hide Controls", "over", "stand_btn"),
        # 289x51 category header labels
        23: ("Pose", "normal", "stand_label"),
        25: ("Background", "normal", "stand_label"),
        28: ("Outfit", "normal", "stand_label"),
        30: ("Expression", "normal", "stand_label"),
        31: ("Distance", "normal", "stand_label"),
        36: ("BG Variant", "normal", "stand_label"),
        # 587x51 wide text edit button
        24: ("Edit Text", "on", "stand_wide"),
        47: ("Edit Text", "normal", "stand_wide"),
        51: ("Edit Text", "over", "stand_wide"),
    }
    for res_idx, (label, state, kind) in buttons.items():
        orig = Image.open(dump_dir / f"res_{res_idx:03d}.png").convert("RGBA")
        out_im = erase_plate_center_and_draw(orig, label, extracted_root, state, kind)
        out_im.save(repl_dir / f"res_{res_idx:03d}.png")

    subprocess.run([str(PACKER_BIN), "patch-pimg", str(src_bin), str(repl_dir), str(out_pimg)], check=True)


def localize_extra_voice(extracted_root: Path, work_dir: Path, out_pimg: Path):
    src_bin = next((extracted_root / "_hxv4_hash" / DIR_UIPSD).glob("00000375_*.bin"))
    dump_dir = work_dir / "extra_voice_dump"
    repl_dir = work_dir / "extra_voice_repl"
    for d in (dump_dir, repl_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    subprocess.run([str(PACKER_BIN), "dump-pimg", str(src_bin), str(dump_dir)], check=True)

    buttons = {
        # Bottom nav buttons (230x61)
        58: ("TITLE", "on", "large"),
        84: ("TITLE", "over", "large"),
        77: ("TITLE", "normal", "large"),
        56: ("EXIT", "on", "large"),
        82: ("EXIT", "over", "large"),
        73: ("EXIT", "normal", "large"),
        61: ("BACK", "on", "large"),
        86: ("BACK", "over", "large"),
        81: ("BACK", "normal", "large"),
        60: ("CONFIG", "on", "large"),
        85: ("CONFIG", "over", "large"),
        78: ("CONFIG", "normal", "large"),
        51: ("LOAD", "on", "large"),
        72: ("LOAD", "over", "large"),
        62: ("LOAD", "normal", "large"),
        53: ("SAVE", "on", "large"),
        75: ("SAVE", "over", "large"),
        65: ("SAVE", "normal", "large"),
        # Favorite edit buttons
        49: ("Delete Data", "on", "small_framed"),
        68: ("Delete Data", "over", "small_framed"),
        44: ("Delete Data", "normal", "small_normal"),
        50: ("Edit Comment", "on", "small_framed"),
        69: ("Edit Comment", "over", "small_framed"),
        45: ("Edit Comment", "normal", "small_normal"),
        48: ("Swap Data", "on", "small_framed"),
        67: ("Swap Data", "over", "small_framed"),
        43: ("Swap Data", "normal", "small_normal"),
        46: ("Copy Data", "on", "small_framed"),
        63: ("Copy Data", "over", "small_framed"),
        40: ("Copy Data", "normal", "small_normal"),
    }
    for res_idx, (label, state, kind) in buttons.items():
        orig = Image.open(dump_dir / f"res_{res_idx:03d}.png").convert("RGBA")
        out_im = erase_plate_center_and_draw(orig, label, extracted_root, state, kind)
        out_im.save(repl_dir / f"res_{res_idx:03d}.png")

    subprocess.run([str(PACKER_BIN), "patch-pimg", str(src_bin), str(repl_dir), str(out_pimg)], check=True)


def localize_warning_screen(extracted_root: Path, work_dir: Path, out_pimg: Path):
    from PIL import ImageFilter

    src_bin = next((extracted_root / "_hxv4_hash" / DIR_SYSIMG).glob("00000046_*.bin"))
    dump_dir = work_dir / "warning_dump"
    repl_dir = work_dir / "warning_repl"
    for d in (dump_dir, repl_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    subprocess.run([str(PACKER_BIN), "dump-pimg", str(src_bin), str(dump_dir)], check=True)

    def render_glow_text(size: tuple[int, int], lines: list[str], font_size: int, bold: bool = False, line_gap: int = 16) -> Image.Image:
        # Render white text with subtle dark drop shadow matching the original warning.pimg style
        shadow = Image.new("RGBA", size, (0, 0, 0, 0))
        fg = Image.new("RGBA", size, (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow)
        fdraw = ImageDraw.Draw(fg)
        font = load_font(extracted_root, bold=bold, size=font_size)
        # Shrink font if any line exceeds width - 24
        while font_size > 16:
            font = load_font(extracted_root, bold=bold, size=font_size)
            if all((fdraw.textbbox((0, 0), ln, font=font)[2] - fdraw.textbbox((0, 0), ln, font=font)[0]) <= size[0] - 24 for ln in lines):
                break
            font_size -= 1
        metrics = [fdraw.textbbox((0, 0), ln, font=font) for ln in lines]
        total_h = sum((b[3] - b[1]) for b in metrics) + line_gap * (len(lines) - 1)
        y = (size[1] - total_h) / 2.0
        for ln, b in zip(lines, metrics):
            tw, th = b[2] - b[0], b[3] - b[1]
            x = (size[0] - tw) / 2.0 - b[0]
            yy = y - b[1]
            for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1), (0, 2)):
                sdraw.text((x + ox, yy + oy), ln, font=font, fill=(20, 18, 22, 160))
            fdraw.text((x, yy), ln, font=font, fill=(252, 252, 254, 255))
            y += th + line_gap
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=2.2))
        return Image.alpha_composite(shadow, fg)

    im0 = Image.open(dump_dir / "res_000.png")
    render_glow_text(im0.size, ["WARNING"], font_size=40, bold=True).save(repl_dir / "res_000.png")

    im1 = Image.open(dump_dir / "res_001.png")
    render_glow_text(
        im1.size,
        [
            "Distributing or streaming this work online without permission from the rights holder is illegal copyright infringement.",
            "",
            "Downloading material known to be illegally distributed does not qualify as private copying and is also illegal.",
            "Thank you for your understanding and cooperation.",
        ],
        font_size=26,
        bold=False,
        line_gap=14,
    ).save(repl_dir / "res_001.png")

    subprocess.run([str(PACKER_BIN), "patch-pimg", str(src_bin), str(repl_dir), str(out_pimg)], check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extracted", type=Path, default=DEFAULT_EXTRACTED)
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "work" / "ui_pimg_out")
    args = parser.parse_args()

    work_dir = REPO_ROOT / "work" / "ui_pimg_work"
    args.out_dir.mkdir(parents=True, exist_ok=True)
    localize_dialog(args.extracted, work_dir, args.out_dir / "dialog.pimg")
    localize_file_screen(args.extracted, work_dir, args.out_dir / "file.pimg")
    localize_option_screen(args.extracted, work_dir, args.out_dir / "option.pimg")
    localize_extra_screen(args.extracted, work_dir, args.out_dir / "extra.pimg")
    localize_extra_cgview(args.extracted, work_dir, args.out_dir / "extra_cgview.pimg")
    localize_extra_stand(args.extracted, work_dir, args.out_dir / "extra_stand.pimg")
    localize_extra_voice(args.extracted, work_dir, args.out_dir / "extra_voice.pimg")
    localize_warning_screen(args.extracted, work_dir, args.out_dir / "warning.pimg")


if __name__ == "__main__":
    main()
