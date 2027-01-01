# Maid Education — English Translation Patch

Lightweight (~10 MB), holistic, single-file drag-and-drop English translation patch for **メイド教育。―没落貴族・瑠璃川椿とメイドたち―** (*Maid Education: Fallen Aristocrat Tsubaki Rurikawa and the Maids*, Kyockcho-kyoku / Purple software, v1.02).

## Coverage (v1.0)

- **Main Story & All H-Scenes:** 100% translated — all **49 / 49 scenarios** (**7,588 / 7,588 lines**) across the Prologue and Chapters 1–4, with all 44 speaker names and chapter titles localized and pixel-verified to fit cleanly within the 3-line textbox.
- **UI Text, New Game Choice & Win32 Menus:** Window title, version string (`1.02 [EN v1.0]`), New Game Poiman voice selection (`custom.ks`), confirmation/quick-save messages, all help/tips text, Config sample text, Standing Gallery text editor, BGM track list, native English space-delimited word wrapping (`global.LanguageWordBreaks = [ 0 ]`), English font sizing, and all 80 Win32 menu bar items (`File`, `Display`, `Controls`, `Text`, `Help`).
- **Baked UI Graphics (`*.pimg`):** Reproducibly localized at build time across all 8 Japanese UI/boot screens (**189 textures** across `warning.pimg`, `dialog.pimg`, `file.pimg`, `option.pimg`, `extra.pimg`, `extra_cgview.pimg`, `extra_stand.pimg`, and `extra_voice.pimg`, including the boot warning screen, all confirmation dialogs, Save/Load plates, Config tabs, and the 29-label Keyboard Shortcuts diagram). Already-English `.pimg` screens (`title`, `message`, `bgmtitle`, `backlog`) are left untouched in `data.xp3` to keep the patch minimal.

## Install (Drag & Drop)

1. Copy `patch.xp3` into your game folder (next to `maid01.exe` and `data.xp3`).
2. Launch `maid01.exe` normally.

No `.exe` modifications, no DLL overrides, no `.sig` files, and works on both Windows and Linux/SteamOS (Proton/Wine). To uninstall, delete `patch.xp3`.

## How It Works

- The game's `system/Initialize.tjs` natively calls `useArchiveIfExists("patch.xp3")` after mounting `data.xp3` and before loading `AppConfig.tjs`, `Config.tjs`, `default.tjs`, `custom.tjs`, UI `.pimg` archives, and scenario `.scn` files.
- `src/patch_packer` (`maid-patch-pack`) recovers the game's static Hxv4 parameters from your local `maid01.exe`, rebuilds edited PSB v3 scenario scripts (`.scn`), patches TLG5 textures inside `.pimg` containers (`dump-pimg` / `patch-pimg`), and packs only modified files (69 files total) into a zlib-compressed, authenticated Hxv4 `patch.xp3`.
- Native English word-wrapping is enabled via `global.LanguageWordBreaks = [ 0 ]` in `custom.tjs` (supported directly by the engine's `LangRender` and `BacklogMultiLangModule`).

## Project Layout

- `src/patch_packer/` — Rust CLI (`maid-patch-pack`) for PSB v3 rebuilding, `.pimg` TLG texture patching, and Hxv4 `patch.xp3` packing
- `scripts/extract.py` — Extracts all 49 scenarios (7,588 lines) and UI text files from unpacked `data.xp3`
- `scripts/validate.py` — Checks translation integrity (formatting tags, raw newlines, leftover Japanese, line lengths) and reports progress
- `scripts/localize_ui_graphics.py` — Reproducibly generates localized English `.pimg` UI screens from unpacked `data.xp3` assets
- `scripts/build_patch.py` — Injects translations + UI/engine/menu overrides + localized `.pimg` graphics and builds `dist/patch.xp3`
- `translations/glossary.json` — Character names (all 44 speaker pairs), chapter titles, terminology, and style guide
- `translations/scenarios/` — Per-scenario JSON translation files (49 files, 7,588 lines)
- `translations/ui/en/` — Translated UI/help/config/system text files

## Building From Source

1. Unpack your local `data.xp3` with `xp3brute`:
   ```bash
   xp3brute unpack "/path/to/data.xp3" extracted/data --exe "/path/to/maid01.exe" --tjs decompile --psb json
   ```
2. Build the packer:
   ```bash
   cargo build --release --manifest-path src/patch_packer/Cargo.toml
   ```
3. Validate and build `dist/patch.xp3` (requires Python 3 + Pillow):
   ```bash
   python3 scripts/validate.py
   python3 scripts/build_patch.py --game-dir "/path/to/メイド教育"
   ```
   Pass `--install` to copy `dist/patch.xp3` directly into the game directory, or `--no-ui-graphics` to build a text-only (~1.3 MB) patch.
