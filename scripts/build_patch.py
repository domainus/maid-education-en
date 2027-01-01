#!/usr/bin/env python3
"""Build a lightweight, single-file Hxv4 drag-and-drop patch.xp3."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GAME_DIR = Path("/home/ryan/Games/doujin_d_823484/メイド教育_v102/メイド教育")
DEFAULT_EXTRACTED = REPO_ROOT / "extracted" / "data"
TRANSLATIONS_DIR = REPO_ROOT / "translations"
PACKER_BIN = REPO_ROOT / "src" / "patch_packer" / "target" / "release" / "maid-patch-pack"
DIST_OUT = REPO_ROOT / "dist" / "patch.xp3"


def psb_str(s: str) -> dict:
    return {"$type": "string", "value": s}


def psb_int(n: int) -> dict:
    return {"$type": "int", "value": int(n)}


def psb_dict_get(obj: dict, key: str):
    if obj.get("$type") in ("object", "dict"):
        for entry in obj.get("entries", []):
            if entry["key"] == key:
                return entry["value"]
    return None


def psb_dict_set(obj: dict, key: str, value: dict):
    if obj.get("$type") in ("object", "dict"):
        for entry in obj.get("entries", []):
            if entry["key"] == key:
                entry["value"] = value
                return True
    return False


def strip_tags(s: str) -> str:
    s = re.sub(r"%[^;]*;", "", s)
    s = s.replace("\\n", " ").replace("\n", " ")
    return re.sub(r"  +", " ", s).strip()


def resolve_speaker(entry: dict, glossary: dict) -> str | None:
    """Resolve English display name for a dialogue entry (None for narration)."""
    raw = entry.get("speaker_raw")
    disp_jp = entry.get("speaker_disp_jp")
    if raw is None and disp_jp is None:
        return None
    if entry.get("speaker_en"):
        return entry["speaker_en"]
    disp_map = glossary.get("speaker_display_overrides", {})
    raw_map = glossary.get("speakers", {})
    if disp_jp is not None:
        if disp_jp in disp_map:
            return disp_map[disp_jp]
        if disp_jp in raw_map:
            return raw_map[disp_jp]
        return disp_jp
    if raw in raw_map:
        return raw_map[raw]
    return raw


def write_utf16le(path: Path, text: str):
    # KiriKiri scripts expect UTF-16LE with BOM and CRLF line endings
    normalized = text.replace("\r\n", "\n").replace("\n", "\r\n")
    path.write_bytes(b"\xff\xfe" + normalized.encode("utf-16le"))


def build_scenarios(extracted_root: Path, staging_dir: Path, work_dir: Path, glossary: dict, include_untranslated: bool):
    scn_dir = TRANSLATIONS_DIR / "scenarios"
    chapter_titles = glossary.get("chapter_titles", {})
    rebuilt_count = 0
    translated_lines_total = 0

    for tr_path in sorted(scn_dir.glob("*.json")):
        tr = json.loads(tr_path.read_text(encoding="utf-8"))
        entries = tr.get("entries", [])
        translated = [e for e in entries if (e.get("en") or "").strip()]
        if not translated and not include_untranslated:
            continue

        src_bin = extracted_root / tr["source_bin_rel"]
        src_json = extracted_root / tr["source_json_rel"]
        doc = json.loads(src_json.read_text(encoding="utf-8"))
        root = doc["psb"]["root"]
        scenes_node = psb_dict_get(root, "scenes")
        if not scenes_node or scenes_node.get("$type") not in ("array", "list"):
            continue

        scenes = scenes_node["items"]
        # Patch chapter/scene title if translated
        title_en = tr.get("scene_title_en") or chapter_titles.get(tr.get("scene_title_jp", ""), "")
        if title_en:
            for sc in scenes:
                if psb_dict_get(sc, "title") is not None:
                    psb_dict_set(sc, "title", psb_str(title_en))

        for e in entries:
            en = (e.get("en") or "").strip()
            spk_en = resolve_speaker(e, glossary)
            if not en and not include_untranslated:
                continue
            sc = scenes[e["scene_idx"]]
            texts_node = psb_dict_get(sc, "texts")
            t_node = texts_node["items"][e["text_idx"]]
            # t_node: [raw_speaker, [ [disp_name, fmt_text, char_len, (plain1, plain2)] ], ...]
            langs = t_node["items"][1]["items"]
            l0 = langs[0]["items"]

            if spk_en is not None:
                l0[0] = psb_str(spk_en)

            if en:
                plain_en = strip_tags(en)
                l0[1] = psb_str(en)
                l0[2] = psb_int(len(plain_en))
                if len(l0) >= 5:
                    l0[3] = psb_str(plain_en)
                    l0[4] = psb_str(plain_en)
                translated_lines_total += 1

        edited_json = work_dir / f"{tr['name']}.edited.bin.json"
        edited_json.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        out_scn = staging_dir / tr["source_file"].lower()
        subprocess.run(
            [str(PACKER_BIN), "rebuild-psb", str(src_bin), str(edited_json), str(out_scn)],
            check=True,
        )
        rebuilt_count += 1

    print(f"Rebuilt {rebuilt_count} scenario .scn files ({translated_lines_total} translated lines)")


def tjs_escape(s: str) -> str:
    return (
        s.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "")
        .replace("\n", "\\n")
    )


def norm_jp_preview_key(s: str) -> str:
    s = re.sub(r"%[^;]*;", "", s)
    s = re.sub(r"\[[^\]]*\]", "", s)
    s = s.replace("\\n", "").replace("\n", "").replace("\r", "")
    s = re.sub(r"[\s\u3000…]+", "", s)
    return s


def build_save_preview_map(staging_dir: Path, glossary: dict) -> None:
    """Emit lazy-loaded en_savepreview.tjs so pre-patch Japanese saves, Continue
    popups, and Favorite Voices automatically translate stored JP text.
    """
    scn_dir = TRANSLATIONS_DIR / "scenarios"
    title_map = dict(glossary.get("chapter_titles", {}))
    speaker_map = {}
    speaker_map.update(glossary.get("speakers", {}))
    speaker_map.update(glossary.get("speaker_display_overrides", {}))
    prefix_map: dict[str, str] = {
        "ポイマンの音声を再生する": "Play Poiman's voice",
        "ポイマンの音声を再生しない": "Mute Poiman's voice",
    }
    short_prefix_map: dict[str, str] = {}
    for tr_path in sorted(scn_dir.glob("*.json")):
        tr = json.loads(tr_path.read_text(encoding="utf-8"))
        for e in tr.get("entries", []):
            en = (e.get("en") or "").strip()
            jp = (e.get("jp") or "").strip()
            if not en or not jp:
                continue
            plain_en = strip_tags(en)
            key = norm_jp_preview_key(jp)
            if not key:
                continue
            # Store longer 24-char prefix (or full short line) first to avoid collisions,
            # plus 12-char fallback for truncated save previews.
            k24 = key[:24]
            if k24 not in prefix_map:
                prefix_map[k24] = plain_en
            k12 = key[:12]
            if k12 not in short_prefix_map:
                short_prefix_map[k12] = plain_en
    for k12, v in short_prefix_map.items():
        if k12 not in prefix_map:
            prefix_map[k12] = v

    lines = [
        "// Auto-generated English preview map for pre-patch Japanese saves / Continue popups",
        "global._enSaveTitleMap = %[",
    ]
    for k, v in title_map.items():
        lines.append(f'\t"{tjs_escape(k)}" => "{tjs_escape(v)}",')
    lines.append("];")
    lines.append("global._enSaveSpeakerMap = %[")
    for k, v in speaker_map.items():
        lines.append(f'\t"{tjs_escape(k)}" => "{tjs_escape(v)}",')
    lines.append("];")
    lines.append("global._enSavePreviewMap = %[")
    for k, v in prefix_map.items():
        lines.append(f'\t"{tjs_escape(k)}" => "{tjs_escape(v)}",')
    lines.append("];")
    write_utf16le(staging_dir / "en_savepreview.tjs", "\n".join(lines) + "\n")


def build_ui_and_engine_overrides(extracted_root: Path, staging_dir: Path, include_ui_graphics: bool, glossary: dict | None = None):
    # 1. Copy translated UI files from translations/ui/en/
    ui_en_dir = TRANSLATIONS_DIR / "ui" / "en"
    copied = 0
    if ui_en_dir.exists():
        for p in sorted(ui_en_dir.iterdir()):
            if p.is_file():
                text = p.read_text(encoding="utf-8")
                write_utf16le(staging_dir / p.name.lower(), text)
                copied += 1

    # 2. Patch custom.tjs to enable native English word-wrapping & Win32 menu bar localization
    custom_src = next((extracted_root / "_hxv4_hash" / "F051058EFED71C42").glob("0000006e_*.txt"))
    custom_text = custom_src.read_bytes()[2:].decode("utf-16le")
    en_hook = r"""

// === English Translation Patch: Word-Wrapping, Typography & Win32 Menu Localization ===
// word_break = 0 enables proper English space-delimited word wrapping in TextRender/LangRender & Backlog.
global.LanguageWordBreaks = [ 0 ];
global.LanguageWidthTimeScales = [ 1 ];
try {
	if (typeof global.SystemConfig == "Object") {
		SystemConfig.gameContSuspendBootAskMessage = "Skip the title screen and continue from where you last left off?";
		SystemConfig.EmergencyRebootFailed = "Failed to load resume data. Starting normally.";
		SystemConfig.ErrorSaveSystemVars = "Failed to save system data.\n(${reason})";
		SystemConfig.DisableWindowResizeTextFormat = "Fixed at ${w} x ${h} (${amp}F)";
		SystemConfig.voiceClipRepairConfirm = "Voice clip index is corrupted. Attempt repair?\n(This may take a while depending on the number of clips.)";
		SystemConfig.voiceClipRepairSkipped = "Starting without repair; the voice clip index will be reset.";
		SystemConfig.voiceClipRepairComplete = "Repair complete.";
		SystemConfig.voiceClipRepairFailed = "Repair failed. Starting with a reset index.\n(${_1})";
	}
} catch (e) {}

addKagHookCallback("onAutoLabelStoreHook", function(info) {
	try {
		if (typeof info == "Object" && info !== null && typeof info.text == "String" && info.text.indexOf("スキップ中のため") >= 0) {
			info.text = "▲ (History paused during Skip mode; resumes when Skip stops)";
		}
	} catch (e) {}
} incontextof global);

global._enPatchWalkMenu = function(item, enMenuMap) {
	if (item === void || item === null) return;
	try {
		var cap = item.caption;
		if (typeof cap == "String" && cap != "" && enMenuMap[cap] !== void) {
			item.caption = enMenuMap[cap];
		}
	} catch (e) {}
	try {
		var ch = item.children;
		if (typeof ch == "Object" && ch !== null) {
			for (var i = 0; i < ch.count; i++) global._enPatchWalkMenu(ch[i], enMenuMap);
		}
	} catch (e) {}
};

addKagHookCallback("onKAGSetupMenuVisible", function(kag) {
	var enMenuMap = %[
		// File menu
		"ファイル(&F)" => "&File",
		"セーブ(&S)" => "&Save",
		"セーブ(F2)" => "Save (F2)",
		"ロード(&L)" => "&Load",
		"ロード(F3)" => "Load (F3)",
		"クイックセーブ(&W)" => "Quick Save (&W)",
		"クイックセーブ(F11)" => "Quick Save (F11)",
		"クイックロード(&Q)" => "Quick Load (&Q)",
		"クイックロード(F12)" => "Quick Load (F12)",
		"タイトルへ戻る(&T)" => "Return to &Title",
		"タイトルへ戻る(F10)" => "Return to Title (F10)",
		"終了(&X)" => "E&xit",
		// Display menu
		"画面(&S)" => "&Display",
		"ウィンドウ表示(&W)" => "&Windowed",
		"フルスクリーン(&F)" => "&Fullscreen",
		"窓表示⇔全画面 切り替え" => "Toggle Windowed / Fullscreen",
		"窓表示⇔全画面 切り替え(F4)" => "Toggle Windowed / Fullscreen (F4)",
		"ウィンドウ表示時サイズ(&S)" => "Window &Size",
		"標準：等倍サイズ(&D)" => "&Default (100%)",
		"固定(&F)" => "&Fixed Size",
		"フルスクリーン時解像度(&R)" => "Fullscreen &Resolution",
		"解像度を変えない(&O)" => "&Original Resolution",
		"内接で拡大：端に黒帯(&I)" => "Fit &Inside (Letterbox)",
		"外接で拡大：端をカット(&C)" => "Fill &Outside (Crop)",
		"拡大しない：中央に表示(&D)" => "&Do Not Scale (Centered)",
		"中間で拡大：カットして黒帯(&M)" => "&Medium Scale",
		"拡大割合指定(&Z)" => "Custom &Zoom...",
		"描画スレッド分割数(&N)" => "Render &Threads",
		"無効：スレッド分割しない(&D)" => "&Disabled (Single Thread)",
		"自動：プロセッサ数で分割(&A)" => "&Auto (Match CPU Cores)",
		"2スレッド" => "2 Threads",
		"4スレッド" => "4 Threads",
		"8スレッド" => "8 Threads",
		"拡大時スムージング(&T)" => "Scale Smoo&thing",
		"画面効果(&E)" => "Visual &Effects",
		"最大フレームレート(&M)" => "&Max Frame Rate",
		"制限なし(&N)" => "&Unlimited",
		"1&44フレーム/秒" => "1&44 FPS",
		"1&20フレーム/秒" => "1&20 FPS",
		"&90フレーム/秒" => "&90 FPS",
		"&75フレーム/秒" => "&75 FPS",
		"&60フレーム/秒" => "&60 FPS",
		"4&5フレーム/秒" => "4&5 FPS",
		"&30フレーム/秒" => "&30 FPS",
		"&15フレーム/秒" => "&15 FPS",
		// Playback / Control menu
		"進行制御(&M)" => "&Controls",
		"バックログ(&L)" => "Back&log",
		"オート(&A)" => "&Auto Mode",
		"オート(F6)" => "Auto Mode (F6)",
		"スキップ(&S)" => "&Skip Mode",
		"スキップ(F7)" => "Skip Mode (F7)",
		"1クリック戻る(&1)" => "Step Back &1 Line",
		"次の選択肢へ進む(&N)" => "&Next Choice",
		"前の選択肢に戻る(&B)" => "Previous Choice (&B)",
		"オプション(&O)" => "&Config",
		"オプション(F8)" => "Config (F8)",
		"音声リプレイ(&R)" => "&Replay Voice",
		"音声リプレイ(F9)" => "Replay Voice (F9)",
		// Text display menu
		"文字表示(&C)" => "&Text",
		"表示速度(&C)" => "Text &Speed",
		"遅い(&S)" => "&Slow",
		"普通(&N)" => "&Normal",
		"速い(&F)" => "&Fast",
		"オート待ち時間(&D)" => "Auto &Delay",
		"短い(&1)" => "Short (&1)",
		"やや短い(&2)" => "Slightly Short (&2)",
		"普通(&3)" => "Normal (&3)",
		"やや長い(&4)" => "Slightly Long (&4)",
		"長い(&5)" => "Long (&5)",
		"左クリックでオートを停止(&K)" => "Stop Auto on Left Clic&k",
		"未読台詞スキップ(&I)" => "Skip Unread Text (&I)",
		"アンチエイリアス(&A)" => "&Antialiasing",
		"フォント(&F) ..." => "&Font...",
		"テキスト読み上げ...(&S)" => "Text-to-&Speech...",
		// Help menu
		"ヘルプ(&H)" => "&Help",
		"目次(&I) ..." => "&Contents...",
		"Read Me(&R)..." => "&Read Me...",
		"&WEBサイトを開く" => "Open &Website",
		"開始メニューの表示(&S)" => "Show &Startup Menu",
		"環境依存の不具合回避(&T)" => "&Troubleshooting",
		"ムービー表示" => "Movie Playback",
		"自動設定" => "Auto",
		"オーバーレイ" => "Overlay",
		"ミキサー" => "Mixer",
		"レイヤー" => "Layer",
		"マウスカーソルの自動移動を禁止" => "Disable Auto Cursor Move",
		"マウスホイールの取得方法を変更" => "Alternate Mouse Wheel Input",
		"ゲームパッドの使用禁止" => "Disable Gamepad",
		"ゲームパッドのボタン割り当て変更" => "Configure Gamepad Buttons",
		"省メモリ動作モード" => "Low Memory Mode",
		"バージョン情報(&A)" => "&About",
		"バージョン情報(F1)" => "About (F1)",
	];
	global._enPatchWalkMenu(kag.menu, enMenuMap);
	// Also localize Continue prompt, ConfirmDialogMessages, About title, GetSystemLangMessage, askYesNo & inputString
	try {
		if (typeof global.SystemConfig == "Object") {
			SystemConfig.gameContSuspendBootAskMessage = "Skip the title screen and continue from where you last left off?";
			SystemConfig.EmergencyRebootFailed = "Failed to load resume data. Starting normally.";
			if (typeof SystemConfig.ConfirmDialogMessages == "Object") {
				var m = SystemConfig.ConfirmDialogMessages;
				m.AskTitle = "Return to Title?";
				m.AskExit = "Exit the game?";
				m.AskInit = "Reset all settings to defaults?";
				m.AskLoad = "Load this data?";
				m.AskSave = "Save here?";
				m.AskOverwrite = "Overwrite this data?";
				m.AskQSave = "Quick-save here?";
				m.AskQLoad = "Quick-load data?";
				m.DoneQSave = "Quick-saved.";
				m.DoneQLoad = "Quick-loaded.";
				m.AskBackTo = "Return to the previous choice?";
				m.AskNext = "Skip to the next choice?";
				m.AskJump = "Jump to this line?";
				m.AskQuitReplay = "Exit scene replay?";
				m.AskPrevScn = "Return to the previous scene?";
				m.AskNextScn = "Skip to the next scene?";
				m.AskCopy = "Copy data here?";
				m.AskMove = "Move data here?";
				m.AskSwap = "Swap these two save slots?";
				m.AskDelete = "Delete this data?";
				m.AskTryFirst = "Save data mismatch detected.\nRestart from the beginning of this scene?";
				m.AskStartFail = "Save data mismatch detected.\nRestart from the beginning of this scene?";
				m.AskJumpFirst = "Cannot jump to that position.\nStart from the beginning of this scene?";
				m.AskLabelChanged = "Scenario data has changed.\nIgnore and resume anyway?";
				m.AskBackOne = "Return to the previous line?";
				m.AskFusenInit = "Reset all bookmarks?";
			}
		}
		if (typeof kag.aboutDialogConfig == "Object" && kag.aboutDialogConfig !== null) {
			kag.aboutDialogConfig.title = "About";
		}
		if (typeof kag._saveBookMarkWithAskPrompt == "String") {
			kag._saveBookMarkWithAskPrompt = "Save to ${index}${exist} (${curpage})?";
		}
		if (typeof kag._loadBookMarkWithAskPrompt == "String") {
			kag._loadBookMarkWithAskPrompt = "Load ${index}${pagename}?";
		}
		if (typeof kag._errorInformMessageMap == "Object" && kag._errorInformMessageMap !== null) {
			var em = kag._errorInformMessageMap;
			em.savefail = "Could not save file (unable to open file or write-protected).";
			em.loadfail = "Attempted to load save data from a different system.";
			em.loadforce = %[ message:"Save data ID mismatch, but forcing load in debug mode.", caption:"Warning" ];
			em.loadexception = "Save data could not be loaded, is corrupted, or is in an incompatible format (${_1}).";
			em.initexception = "System variable data could not be loaded or is corrupted (${_1}).\nStarting with all settings reset.";
			em.savemydoc = %[ message:"No write permission in the game folder. Saving data under Documents instead.", caption:"Information" ];
			em.readonly = %[ message:"No write permission to save files. Running in Read-Only Mode.", caption:"Warning" ];
			em.gamefatal = "A fatal error has occurred.\nDepending on the severity, gameplay may become unstable\nor progress flags may be lost.";
			em.nobmpmem = "Failed to allocate memory for bitmap.\nRestart the game and attempt to recover?";
			em.tracelog = "*To help resolve this issue, please share the details below with support\n(Press Ctrl+C to copy this message to the clipboard)";
			em.btn_yes = "Yes";
			em.btn_no = "No";
			em.btn_ok = "OK";
			em.btn_cancel = "Cancel";
			em.btn_retry = "Retry";
			em.btn_abort = "Abort";
			em.btn_ignore = "Ignore";
			em.btn_continue = "Continue";
			em.btn_try = "Try Again";
			em.press_title = "- Press \"${_1}\" to return to the Title screen.";
			em.press_exit = "- Press \"${_1}\" to force-exit the game.";
			em.press_reboot = "- Press \"${_1}\" to restart the game.";
			em.press_restore = "- Press \"${_1}\" to restart and attempt to resume gameplay.";
		}
		if (typeof global._enOrigGetSysLang == "undefined" && typeof global.GetSystemLangMessage == "Object") {
			global._enOrigGetSysLang = global.GetSystemLangMessage;
			global._enSysLangMap = %[
				"DialogOK" => "OK",
				"DialogCancel" => "Cancel",
				"EditStickyLabelComment" => "Comment:",
				"EditStickyLabelIcon" => "Icon:",
				"PanicModeConfirm" => "Confirm",
				"PanicModeExit" => "Exit the game?",
				"PanicModeMenu1" => "&Edit",
				"PanicModeMenu3" => "&View",
				"LangChangeConfirm" => "Return to the title screen to apply changes?",
				"GamePadFailed" => "Could not enable gamepad because the plugin is not loaded.",
				"MenuTreeSeparator" => " / ",
				"D3DFail" => "Failed to initialize DirectX. The latest version of DirectX is required: ${message}",
				"Live2D" => "Failed to initialize Live2D: ${message}",
				"Skia" => "Failed to initialize Skia: ${message}",
			];
			global.GetSystemLangMessage = function(key, def) {
				if (typeof key == "String") {
					if (key == "SaveCommentDialog") {
						return (typeof def == "String" && def.indexOf("%s") >= 0) ? "Edit Comment (%s)" : "Edit Comment (${num})";
					}
					if (global._enSysLangMap[key] !== void) {
						return global._enSysLangMap[key];
					}
				}
				return global._enOrigGetSysLang(key, def);
			} incontextof global;
		}
		if (typeof global._enOrigAskYesNo == "undefined" && typeof global.askYesNo == "Object") {
			global._enOrigAskYesNo = global.askYesNo;
			global._enAskExactMap = %[
				"タイトル画面を飛ばして前回終了時の状態に復帰しますか？" => "Skip the title screen and continue from where you last left off?",
				"ボイス登録しますか？" => "Add this voice to Favorites?",
				"クイックセーブしました" => "Quick-saved.",
				"クイックロードしました" => "Quick-loaded.",
				"シナリオのラベル位置変更が検出されました。不整合の可能性がありますがそのまま再開しますか？" => "Scenario label positions changed.\nThere may be a mismatch. Resume anyway?",
				"シナリオのラベル不整合が検出されました。正常動作は保障されませんが、該当シナリオの冒頭から再開しますか？" => "Scenario label mismatch detected.\nRestart from the beginning of this scenario?",
				"セーブデータの不整合が検出されました。正常動作は保障されませんが、該当シナリオの冒頭から再開しますか？" => "Save data mismatch detected.\nRestart from the beginning of this scenario?",
				"error:セーブデータの不整合が検出されました。正常動作は保障されませんが。該当シーンの冒頭から再開しますか？" => "Save data mismatch detected.\nRestart from the beginning of this scene?",
				"変更を反映するにはタイトル画面に戻る必要があります。よろしいですか？" => "Return to the title screen to apply changes?",
			];
			global._enCapMap = %[
				"確認" => "Confirm",
				"通知" => "Notice",
			];
			global.askYesNo = function(msg, cap, yesfunc, nofunc, param, done) {
				var c2 = (typeof cap == "String" && global._enCapMap[cap] !== void) ? global._enCapMap[cap] : cap;
				var m2 = msg;
				if (typeof msg == "String") {
					var mappedByDialog = false;
					try {
						if (typeof global.MyYesNoDialog == "Object" && MyYesNoDialog.instance !== void && MyYesNoDialog.instance.yesnoMap[msg] !== void) {
							mappedByDialog = true;
						}
					} catch (e) {}
					if (!mappedByDialog) {
						if (global._enAskExactMap[msg] !== void) {
							m2 = global._enAskExactMap[msg];
						} else if (msg.indexOf("まで戻りますか?") >= 0) {
							m2 = "Return to this line?\n" + msg.replace("まで戻りますか?", "");
						} else if (msg.indexOf("まで移動できません。") >= 0) {
							m2 = "Could not jump to the saved position.\nRestart from the beginning of this scenario?";
						}
					}
				}
				return global._enOrigAskYesNo(m2, c2, yesfunc, nofunc, param, done);
			} incontextof global;
		}
		if (typeof global._enOrigInputString == "undefined" && typeof System.inputString == "Object") {
			global._enOrigInputString = System.inputString;
			System.inputString = function(caption, prompt, initial) {
				var c2 = caption;
				var p2 = prompt;
				if (typeof c2 == "String") {
					if (c2 == "拡大割合指定") c2 = "Custom Zoom";
					else if (c2 == "カラー値を入力") c2 = "Enter Color Value";
					else if (c2.indexOf("のコメントを編集") >= 0) c2 = "Edit Save Comment (" + c2.replace("のコメントを編集", "").trim() + ")";
				}
				if (typeof p2 == "String") {
					if (p2 == "0(内接)～100(外接)を入力") p2 = "Enter a value from 0 (Fit) to 100 (Fill):";
					else if (p2.indexOf("のコメントを編集") >= 0) p2 = "Edit comment for " + p2.replace("のコメントを編集", "").trim() + ":";
				}
				return global._enOrigInputString(c2, p2, initial);
			} incontextof global;
		}
		// Localize pre-patch Japanese save, Continue popup, Edit Comment, and Favorite Voice preview text on the fly
		if (typeof global._enSavePreviewHooked == "undefined" && typeof global.SystemConfig == "Object" && typeof SystemConfig.qlpopupTextMap == "Object") {
			global._enSavePreviewHooked = true;
			global._enEnsureSavePreviewMap = function() {
				if (typeof global._enSavePreviewMap == "undefined") {
					try { Scripts.execStorage("en_savepreview.tjs"); } catch (e) {}
				}
			} incontextof global;
			global._enTranslateSaveTitle = function(t) {
				if (typeof t != "String" || t == "") return t;
				global._enEnsureSavePreviewMap();
				if (typeof global._enSaveTitleMap == "Object" && global._enSaveTitleMap[t] !== void) {
					return global._enSaveTitleMap[t];
				}
				return t;
			} incontextof global;
			global._enTranslateSpeakerName = function(n) {
				if (typeof n != "String" || n == "") return n;
				global._enEnsureSavePreviewMap();
				if (typeof global._enSaveSpeakerMap == "Object" && global._enSaveSpeakerMap[n] !== void) {
					return global._enSaveSpeakerMap[n];
				}
				return n;
			} incontextof global;
			global._enTranslateSaveText = function(t) {
				if (typeof t != "String" || t == "") return t;
				// Fast path: pure ASCII needs no lookup
				var hasNonAscii = false;
				for (var i = 0; i < t.length; i++) {
					if (#(t.charAt(i)) > 0x7F) { hasNonAscii = true; break; }
				}
				if (!hasNonAscii) return t;
				// Translate voice playlist labels ("【プレイリスト】\n（N個のボイス）")
				if (t.indexOf("【プレイリスト】") >= 0) {
					var m = /([0-9]+)個のボイス/.match(t);
					if (m.count >= 2) {
						var cnt = +m[1];
						return "[Playlist]\n(" + m[1] + (cnt == 1 ? " voice)" : " voices)");
					}
					return "[Playlist]";
				}
				global._enEnsureSavePreviewMap();
				if (typeof global._enSavePreviewMap != "Object") return t;
				var norm = t.replace(/[\r\n\t 　…]+/g, "");
				if (global._enSavePreviewMap[norm] !== void) {
					return global._enSavePreviewMap[norm];
				}
				if (norm.length > 24) {
					var k24 = norm.substr(0, 24);
					if (global._enSavePreviewMap[k24] !== void) {
						return global._enSavePreviewMap[k24];
					}
				}
				var k12 = norm.length > 12 ? norm.substr(0, 12) : norm;
				if (global._enSavePreviewMap[k12] !== void) {
					return global._enSavePreviewMap[k12];
				}
				return t;
			} incontextof global;
			var qm = SystemConfig.qlpopupTextMap;
			global._enOrigQlTitle = qm.title;
			qm.title = function(info, idx) {
				var v = "";
				if (typeof global._enOrigQlTitle == "Object") v = global._enOrigQlTitle(info, idx);
				else if (info !== void && info !== null && typeof global._enOrigQlTitle == "String") v = info[global._enOrigQlTitle];
				else if (info !== void && info !== null) v = info.title;
				return global._enTranslateSaveTitle(v);
			} incontextof global;
			global._enOrigQlText = qm.text;
			qm.text = function(info, idx) {
				var v = "";
				if (typeof global._enOrigQlText == "Object") v = global._enOrigQlText(info, idx);
				else if (info !== void && info !== null) v = (info.comment != "" ? info.comment : info.lastText);
				return global._enTranslateSaveText(v);
			} incontextof global;
			// Localize Favorite Voice & Voice Playlist slot previews
			if (typeof SystemConfig.voiceClipPopupTextMap == "Object" && SystemConfig.voiceClipPopupTextMap !== null) {
				var vm = SystemConfig.voiceClipPopupTextMap;
				global._enOrigVcText = vm.text;
				vm.text = function(info, idx) {
					if (info === void || info === null) return void;
					var rawTxt = info.text;
					if (typeof rawTxt == "String" && rawTxt != "") {
						if (rawTxt.indexOf("【プレイリスト】") >= 0) {
							return global._enTranslateSaveText(rawTxt);
						}
						var trTxt = global._enTranslateSaveText(rawTxt);
						var spk = info.name;
						if (typeof spk == "String" && spk != "") {
							return "[" + global._enTranslateSpeakerName(spk) + "] " + trTxt;
						}
						return trTxt;
					}
					if (typeof global._enOrigVcText == "Object") return global._enOrigVcText(info, idx);
					return void;
				} incontextof global;
			}
			// Localize Edit Comment initial text when SaveLoadBase.getCommentText falls back to JP lastText
			if (typeof global._enOrigEditCommentText == "undefined" && typeof global.EditCommentText == "Object") {
				global._enOrigEditCommentText = global.EditCommentText;
				global.EditCommentText = function(prompt, text, title, dlg, opt) {
					var t2 = (typeof text == "String") ? global._enTranslateSaveText(text) : text;
					return global._enOrigEditCommentText(prompt, t2, title, dlg, opt);
				} incontextof global;
			}
		}
	} catch (e) {}
}, 1);
"""
    write_utf16le(staging_dir / "custom.tjs", custom_text + en_hook)
    copied += 1

    if glossary is not None:
        build_save_preview_map(staging_dir, glossary)
        copied += 1

    # 3. Patch default.tjs for English UI strings (speed sample, color picker, stream notice, English font sizing)
    default_src = next((extracted_root / "_hxv4_hash" / "F051058EFED71C42").glob("0000006f_*.txt"))
    default_text = default_src.read_bytes()[2:].decode("utf-16le")
    replacements = [
        ('配信外シーンをスキップしました', 'Skipped non-streamable scene.'),
        ('配信外シーンのためＱロード不可', 'Cannot Quick-Load non-streamable scene.'),
        ('※配信対象外', '*Not available in Stream Mode'),
        ('テキストとオートモード速度のサンプルです\\n１２３４５６７８９０１２３４５６７８９０',
         'Sample text for message speed and auto-mode timing.\\nThe quick brown fox jumps over the lazy dog.'),
        ('１２３４５６７８９０１２３４５６７８９０\\nテキストとオートモード速度のサンプルです',
         'The quick brown fox jumps over the lazy dog.\\nSample text for message speed and auto-mode timing.'),
        ('text:"未読カラー", read:"既読カラー"', 'text:"Unread Color", read:"Read Color"'),
        ('"message" => %[ size:36, linespacing:16+5, bigsize:48 ]',
         '"message" => %[ size:32, linespacing:14, bigsize:44 ]'),
        ('"exnovel" => %[ size:36, linespacing:16+5, bigsize:48 ]',
         '"exnovel" => %[ size:32, linespacing:14, bigsize:44 ]'),
    ]
    for old, new in replacements:
        if old in default_text:
            default_text = default_text.replace(old, new)
    write_utf16le(staging_dir / "default.tjs", default_text)
    copied += 1

    # 4. Patch Config.tjs defaultFontSize & defaultLineSpacing to match English message window tuning
    config_src = next((extracted_root / "_hxv4_hash" / "F051058EFED71C42").glob("0000006c_*.txt"))
    config_text = config_src.read_bytes()[2:].decode("utf-16le")
    config_text = config_text.replace(";defaultFontSize = 36;", ";defaultFontSize = 32;")
    config_text = config_text.replace(";defaultLineSpacing = 16;", ";defaultLineSpacing = 14;")
    write_utf16le(staging_dir / "config.tjs", config_text)
    copied += 1

    # 5. Patch custom.ks New Game Poiman voice selection prompt
    custom_ks_src = next((extracted_root / "_hxv4_hash" / "F051058EFED71C42").glob("0000006d_*.txt"))
    custom_ks_text = custom_ks_src.read_bytes()[2:].decode("utf-16le")
    ks_replacements = [
        ('text="ポイマンの音声を再生する"', 'text="Play Poiman\'s voice"'),
        ('text="ポイマンの音声を再生しない"', 'text="Mute Poiman\'s voice"'),
    ]
    for old, new in ks_replacements:
        assert old in custom_ks_text, f"Missing expected custom.ks string: {old}"
        custom_ks_text = custom_ks_text.replace(old, new)
    write_utf16le(staging_dir / "custom.ks", custom_ks_text)
    copied += 1

    # 6. Generate and stage localized UI .pimg graphics (dialog, file, option, extra*, warning)
    if include_ui_graphics:
        ui_pimg_out = REPO_ROOT / "work" / "ui_pimg_out"
        subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "localize_ui_graphics.py"),
             "--extracted", str(extracted_root), "--out-dir", str(ui_pimg_out)],
            check=True,
        )
        for pimg in sorted(ui_pimg_out.glob("*.pimg")):
            shutil.copy2(pimg, staging_dir / pimg.name.lower())
            copied += 1

    print(f"Staged {copied} UI/engine override files")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--game-dir", type=Path, default=DEFAULT_GAME_DIR)
    parser.add_argument("--extracted", type=Path, default=DEFAULT_EXTRACTED)
    parser.add_argument("--out", type=Path, default=DIST_OUT)
    parser.add_argument("--include-untranslated", action="store_true")
    parser.add_argument("--no-ui-graphics", action="store_true", help="Skip localized .pimg UI graphics")
    parser.add_argument("--install", action="store_true", help="Also copy patch.xp3 into game-dir")
    args = parser.parse_args()

    if not PACKER_BIN.exists():
        print(f"ERROR: {PACKER_BIN} not found. Build it with:")
        print(f"  cargo build --release --manifest-path {REPO_ROOT / 'src/patch_packer/Cargo.toml'}")
        sys.exit(1)

    glossary = json.loads((TRANSLATIONS_DIR / "glossary.json").read_text(encoding="utf-8"))

    work_dir = REPO_ROOT / "work" / "build_tmp"
    staging_dir = REPO_ROOT / "work" / "staging"
    for d in (work_dir, staging_dir):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    build_scenarios(args.extracted, staging_dir, work_dir, glossary, args.include_untranslated)
    build_ui_and_engine_overrides(args.extracted, staging_dir, include_ui_graphics=not args.no_ui_graphics, glossary=glossary)

    exe_path = args.game_dir / "maid01.exe"
    data_xp3 = args.game_dir / "data.xp3"
    subprocess.run(
        [str(PACKER_BIN), "pack-hxv4", str(exe_path), str(data_xp3), str(staging_dir), str(args.out)],
        check=True,
    )

    if args.install:
        dst = args.game_dir / "patch.xp3"
        shutil.copy2(args.out, dst)
        print(f"Installed patch -> {dst}")


if __name__ == "__main__":
    main()
