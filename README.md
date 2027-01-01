# Maid Education — English Translation Patch

Lightweight, holistic, single-file drag-and-drop English translation patch for **メイド教育。―没落貴族・瑠璃川椿とメイドたち―** (*Maid Education: Fallen Aristocrat Tsubaki Rurikawa and the Maids*, Kyockcho-kyoku / Purple software, v1.02).

## Install (Drag & Drop)

1. Copy `patch.xp3` into your game folder (next to `maid01.exe` and `data.xp3`).
2. Launch `maid01.exe` normally.

No `.exe` modifications, no DLL overrides, no `.sig` files, and works on both Windows and Linux/SteamOS (Proton/Wine). To uninstall, delete `patch.xp3`.

## How It Works

- The game's `system/Initialize.tjs` natively calls `useArchiveIfExists("patch.xp3")` after mounting `data.xp3` and before loading `AppConfig.tjs`, `Config.tjs`, `default.tjs`, `custom.tjs`, and scenario `.scn` files.
- `src/patch_packer` (`maid-patch-pack`) recovers the game's static Hxv4 parameters from your local `maid01.exe`, rebuilds edited PSB v3 scenario scripts (`.scn`), and packs only modified files into a zlib-compressed, authenticated Hxv4 `patch.xp3`.
- Native English word-wrapping is enabled via `global.LanguageWordBreaks = [ 0 ]` in `custom.tjs` (supported directly by the engine's `LangRender` and `BacklogMultiLangModule`).

## Project Layout

- `src/patch_packer/` — Rust CLI (`maid-patch-pack`) for PSB v3 rebuilding and Hxv4 `patch.xp3` packing
- `scripts/extract.py` — Extracts all 49 scenarios (7,588 lines) and UI text files from unpacked `data.xp3`
- `scripts/validate.py` — Checks translation integrity (formatting tags, leftover Japanese, line lengths) and reports progress
- `scripts/build_patch.py` — Injects translations + UI/engine overrides and builds `dist/patch.xp3`
- `translations/glossary.json` — Character names (all 44 speaker pairs), chapter titles, terminology, and style guide
- `translations/scenarios/` — Per-scenario JSON translation files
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
3. Validate and build `dist/patch.xp3`:
   ```bash
   python3 scripts/validate.py
   python3 scripts/build_patch.py --game-dir "/path/to/メイド教育"
   ```
   Pass `--install` to copy `dist/patch.xp3` directly into the game directory.
