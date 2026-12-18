# -*- coding: UTF-8 -*-
"""Offline Paradox .gui parser and Jomini RawContainer/RawNode simulator for CK3 1.21."""

from __future__ import annotations

import os
from pathlib import Path
import re
import string
import sys

ADDON_ROOT = Path(__file__).resolve().parents[1] / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import RawContainer, RawNode, ScreenPoint, WidgetKind  # noqa: E402
from appModules.ck3_core.text_cleaner import (  # noqa: E402
    DECORATIVE_WIDGET_NAMES,
    clean_jomini_text,
    resolve_fallback_label,
)


def _resolve_steam_ck3_dir() -> Path:
    """Resolve CK3 install directory dynamically across Steam and SteamLibrary drives."""
    primary = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Crusader Kings III")
    candidates: list[Path] = [primary]
    seen_drives: set[str] = set()
    for drive in ("E", "D", *string.ascii_uppercase):
        if drive in seen_drives:
            continue
        seen_drives.add(drive)
        root = Path(f"{drive}:\\")
        try:
            exists = root.exists()
        except OSError:
            exists = False
        if exists:
            candidates.append(root / "SteamLibrary" / "steamapps" / "common" / "Crusader Kings III")
    for cand in candidates:
        try:
            if (cand / "game" / "gui").is_dir():
                return cand
        except OSError:
            continue
    return primary


STEAM_CK3_DIR = _resolve_steam_ck3_dir()
STEAM_CK3_GUI_DIR = STEAM_CK3_DIR / "game" / "gui"
STEAM_CK3_EN_LOC_DIR = STEAM_CK3_DIR / "game" / "localization" / "english"

_TOKEN_RE = re.compile(r'"(?:[^"\\]|\\.)*"|\{|\}|=|[^\s\{\}=#]+|#[^\n]*')
_LOC_LINE_RE = re.compile(r'^\s*([A-Za-z0-9_.\-]+):\d*\s+"((?:[^"\\]|\\.)*)"', re.M)
_RE_DYN_BRACKET = re.compile(r"\[[^\]]+\]")
_RE_DOLLAR_VAR = re.compile(r"\$[A-Za-z0-9_.\-|]+\$")


def resolve_italian_loc_dir() -> Path | None:
    """Resolve optional Italian translation mod localization directory via environment variables."""
    onedrive = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer") or ""
    userprofile = os.environ.get("USERPROFILE") or ""
    candidates: list[Path] = []
    if onedrive:
        od_mods = Path(onedrive) / "Documenti" / "Paradox Interactive" / "Crusader Kings III" / "mod"
        candidates.append(od_mods / "ck3_italian_translate" / "localization")
        od_converted = od_mods / "mod_converted" / "localization"
    else:
        od_converted = None
    if userprofile:
        up_mods = Path(userprofile) / "Documents" / "Paradox Interactive" / "Crusader Kings III" / "mod"
        candidates.append(up_mods / "mod_converted" / "localization")
    if od_converted is not None:
        candidates.append(od_converted)
    for cand in candidates:
        if cand.is_dir():
            return cand
    return None


def load_localization_map(*, include_english: bool = True) -> dict[str, str]:
    """Load English fallback + Italian mod localization keys from disk if present."""
    loc: dict[str, str] = {}
    dirs: list[Path] = []
    if include_english and STEAM_CK3_EN_LOC_DIR.is_dir():
        dirs.append(STEAM_CK3_EN_LOC_DIR)
    it_dir = resolve_italian_loc_dir()
    if it_dir is not None:
        dirs.append(it_dir)
    for d in dirs:
        for yml in d.rglob("*.yml"):
            txt = yml.read_text(encoding="utf-8-sig", errors="ignore")
            for k, v in _LOC_LINE_RE.findall(txt):
                loc[k] = v
    return loc


def _resolve_loc_string(raw_val: str, loc_map: dict[str, str], fallback_hint: str = "") -> str:
    """Resolve a Paradox text/raw_text key into a readable simulated display string."""
    val = (raw_val or "").strip()
    if not val:
        return ""
    if val in loc_map:
        val = loc_map[val]
    val = _RE_DOLLAR_VAR.sub("voce", val)
    val = _RE_DYN_BRACKET.sub(fallback_hint or "valore", val)
    cleaned = clean_jomini_text(val.replace(r"\n", "\n"))
    if cleaned:
        return cleaned
    return fallback_hint


def _format_simulated_progressbar(name: str, val: float = 65.0, pmax: float = 100.0) -> str:
    pct = max(0, min(100, int(round(val * 100.0 / pmax))))
    if name == "soldiers_max":
        return "Soldati 650/1000"
    if name == "levies_max":
        return "Leve 650/1000"
    if name in ("points_bar", "points_bar_over_limit"):
        fb = resolve_fallback_label(name) or "Punti"
        return f"{fb}: {int(round(val))}/400"
    fb = resolve_fallback_label(name)
    if fb and name not in ("progress", "progress_bar"):
        return f"{fb}: {pct}%"
    if name and name not in ("progress", "progress_bar", "background") and "tutorial_uses_this" not in name:
        return f"{name.replace('_', ' ')}: {pct}%"
    return f"Progresso: {pct}%"


def parse_gui_text_to_containers(
    gui_text: str,
    *,
    layer_name: str = "windows_layer",
    loc_map: dict[str, str] | None = None,
    base_id: int = 0x700000,
) -> list[RawContainer]:
    """Parse Paradox .gui text and synthesize realistic RawContainer/RawNode trees."""
    loc = loc_map or {}
    tokens = [m.group(0) for m in _TOKEN_RE.finditer(gui_text) if not m.group(0).startswith("#")]
    stack: list[dict] = []
    containers: list[RawContainer] = []
    widget_seq = 0
    top_containers: list[tuple[str, list[RawNode]]] = []

    i = 0
    n = len(tokens)
    in_types_depth: int | None = None

    while i < n:
        tok = tokens[i]
        if i + 2 < n and tokens[i + 1] == "=" and tokens[i + 2] == "{":
            btype = tok.lower()
            if in_types_depth is None and btype in ("types", "template"):
                in_types_depth = len(stack)
            node = {
                "type": btype,
                "name": "",
                "text": "",
                "raw_text": "",
                "visible": "",
                "in_types": in_types_depth is not None,
                "idx": widget_seq,
                "in_scroll": any(
                    anc["type"] in ("scrollarea", "scrollbox") or anc["name"] == "scrollbox"
                    for anc in stack
                ),
            }
            widget_seq += 1
            stack.append(node)
            if len(stack) == 1 and not node["in_types"] and btype in ("window", "widget", "vbox", "hbox"):
                top_containers.append(("", []))
            i += 3
            continue

        if tok == "{":
            stack.append(
                {
                    "type": "{",
                    "name": "",
                    "text": "",
                    "raw_text": "",
                    "visible": "",
                    "in_types": in_types_depth is not None,
                    "idx": widget_seq,
                    "in_scroll": stack[-1]["in_scroll"] if stack else False,
                }
            )
            widget_seq += 1
            i += 1
            continue

        if tok == "}":
            if not stack:
                i += 1
                continue
            popped = stack.pop()
            if in_types_depth is not None and len(stack) == in_types_depth:
                in_types_depth = None

            if popped["in_types"] or popped["visible"].lower() in ("no", "false"):
                i += 1
                continue

            # Resolve root container emission at stack depth == 0
            if len(stack) == 0 and top_containers:
                rname = popped["name"] or f"anon_{popped['idx']}"
                _, rnodes = top_containers.pop()
                if rname and rnodes:
                    containers.append(
                        RawContainer(
                            container_id=base_id + len(containers) + 1,
                            layer_name=layer_name,
                            root_name=rname,
                            nodes=tuple(rnodes),
                        )
                    )
                i += 1
                continue

            if not top_containers:
                i += 1
                continue

            root_node = stack[0]
            root_name = root_node["name"] or popped["name"] or "window"
            path_parts = [f"/{layer_name}/{root_name}"]
            for anc in stack[1:]:
                if anc["name"]:
                    path_parts.append(anc["name"])
                elif anc["type"] != "{":
                    path_parts.append(anc["type"])
            if popped["name"]:
                path_parts.append(popped["name"])
            elif popped["type"] != "{":
                path_parts.append(popped["type"])
            cur_path = "/".join(path_parts)

            bt = popped["type"]
            nm = popped["name"]
            if nm in DECORATIVE_WIDGET_NAMES:
                i += 1
                continue

            wid = base_id + popped["idx"]
            sx = float((popped["idx"] % 8) * 180 + 40)
            sy = float((popped["idx"] // 8) * 42 + 40)
            pt = ScreenPoint(int(sx), int(sy))
            raw_lbl = popped["text"] or popped["raw_text"]
            resolved_lbl = _resolve_loc_string(raw_lbl, loc, nm.replace("_", " "))

            emitted: RawNode | None = None
            if bt.startswith("progressbar"):
                pb_lbl = _format_simulated_progressbar(nm)
                emitted = RawNode(
                    widget_id=wid,
                    name=nm or "progress_bar",
                    class_name="CPdxGuiProgressBar",
                    kind=WidgetKind.LABEL,
                    label=pb_lbl,
                    enabled=True,
                    interactive=False,
                    client_point=pt,
                    width=200.0,
                    height=18.0,
                    path=cur_path,
                    scrollable=popped["in_scroll"],
                    sort_y=sy,
                    sort_x=sx,
                    progress_val=65.0,
                    progress_min=0.0,
                    progress_max=100.0,
                )
            elif bt.startswith("scrollbar") and nm not in ("vertical_scrollbar", "horizontal_scrollbar", ""):
                emitted = RawNode(
                    widget_id=wid,
                    name=nm,
                    class_name="CPdxGuiScrollBar",
                    kind=WidgetKind.SLIDER,
                    label=resolve_fallback_label(nm) or nm.replace("_", " ").strip() or "Cursore",
                    enabled=True,
                    interactive=True,
                    client_point=pt,
                    width=220.0,
                    height=22.0,
                    path=cur_path,
                    scrollable=popped["in_scroll"],
                    sort_y=sy,
                    sort_x=sx,
                    progress_val=50.0,
                    progress_min=0.0,
                    progress_max=100.0,
                )
            elif bt.startswith("editbox"):
                emitted = RawNode(
                    widget_id=wid,
                    name=nm or "editbox",
                    class_name="CPdxGuiEditbox",
                    kind=WidgetKind.EDIT,
                    label=resolve_fallback_label(nm) or resolved_lbl or nm.replace("_", " ").strip() or "Casella di testo",
                    enabled=True,
                    interactive=True,
                    client_point=pt,
                    width=240.0,
                    height=30.0,
                    edit_text="",
                    path=cur_path,
                    scrollable=popped["in_scroll"],
                    sort_y=sy,
                    sort_x=sx,
                )
            elif bt.startswith("dropdown"):
                emitted = RawNode(
                    widget_id=wid,
                    name=nm or "dropdown",
                    class_name="CPdxGuiDropdown",
                    kind=WidgetKind.DROPDOWN,
                    label=resolved_lbl or resolve_fallback_label(nm) or nm.replace("_", " ").strip() or "Menu",
                    enabled=True,
                    interactive=True,
                    client_point=pt,
                    width=200.0,
                    height=32.0,
                    path=cur_path,
                    scrollable=popped["in_scroll"],
                    sort_y=sy,
                    sort_x=sx,
                )
            elif bt.startswith("button_tab"):
                emitted = RawNode(
                    widget_id=wid,
                    name=nm,
                    class_name="CPdxGuiPushButton",
                    kind=WidgetKind.TAB,
                    label=resolved_lbl or resolve_fallback_label(nm),
                    enabled=True,
                    interactive=True,
                    client_point=pt,
                    width=130.0,
                    height=38.0,
                    path=cur_path,
                    scrollable=popped["in_scroll"],
                    sort_y=sy,
                    sort_x=sx,
                )
            elif bt.startswith("button_checkbox") or bt.startswith("checkbutton"):
                emitted = RawNode(
                    widget_id=wid,
                    name=nm,
                    class_name="CPdxGuiCheckButton",
                    kind=WidgetKind.TOGGLE,
                    label=resolved_lbl or resolve_fallback_label(nm),
                    enabled=True,
                    interactive=True,
                    client_point=pt,
                    width=32.0,
                    height=32.0,
                    path=cur_path,
                    scrollable=popped["in_scroll"],
                    sort_y=sy,
                    sort_x=sx,
                )
            elif bt == "button_group" or "coa_realm" in bt or "portrait" in bt:
                kind = WidgetKind.PORTRAIT if "portrait" in bt else WidgetKind.BUTTON_GROUP
                emitted = RawNode(
                    widget_id=wid,
                    name=nm,
                    class_name="CPdxGuiButtonGroup" if kind == WidgetKind.BUTTON_GROUP else "Portrait",
                    kind=kind,
                    label=resolved_lbl or resolve_fallback_label(nm),
                    enabled=True,
                    interactive=True,
                    client_point=pt,
                    width=64.0,
                    height=64.0,
                    path=cur_path,
                    scrollable=popped["in_scroll"],
                    sort_y=sy,
                    sort_x=sx,
                )
            elif bt == "button" or bt.startswith("button_"):
                # Do NOT inject tooltip here so missing WIDGET_NAME_FALLBACKS surface truthfully!
                emitted = RawNode(
                    widget_id=wid,
                    name=nm,
                    class_name="CPdxGuiPushButton",
                    kind=WidgetKind.BUTTON,
                    label=resolved_lbl,
                    enabled=True,
                    interactive=True,
                    client_point=pt,
                    width=140.0,
                    height=36.0,
                    path=cur_path,
                    scrollable=popped["in_scroll"],
                    sort_y=sy,
                    sort_x=sx,
                )
            elif bt.startswith("text_") or bt == "textbox":
                if resolved_lbl:
                    emitted = RawNode(
                        widget_id=wid,
                        name=nm,
                        class_name="CPdxGuiTextbox",
                        kind=WidgetKind.LABEL,
                        label=resolved_lbl,
                        enabled=True,
                        interactive=False,
                        client_point=pt,
                        width=220.0,
                        height=28.0,
                        path=cur_path,
                        scrollable=popped["in_scroll"],
                        sort_y=sy,
                        sort_x=sx,
                    )
            elif nm.startswith("widget_mastery_perk_unlocked") and "character_lifestyle_window" in cur_path.lower():
                emitted = RawNode(
                    widget_id=wid,
                    name="perk_unlocked",
                    class_name="CPdxGuiWidget",
                    kind=WidgetKind.BUTTON,
                    label=resolved_lbl or "Perk sbloccato",
                    enabled=True,
                    selected=True,
                    interactive=True,
                    client_point=pt,
                    width=64.0,
                    height=64.0,
                    path=cur_path,
                    scrollable=popped["in_scroll"],
                    sort_y=sy,
                    sort_x=sx,
                )

            if emitted is not None:
                top_containers[-1][1].append(emitted)
            i += 1
            continue

        if i + 2 < n and tokens[i + 1] == "=":
            key = tok.lower()
            val = tokens[i + 2]
            if val.startswith('"') and val.endswith('"'):
                val = val[1:-1]
            if stack and key in ("name", "text", "raw_text", "visible"):
                cur = stack[-1]
                if not cur[key]:
                    cur[key] = val
            i += 3
            continue

        i += 1

    return containers


def simulate_gui_file(
    gui_path: Path,
    *,
    loc_map: dict[str, str] | None = None,
    layer_name: str = "windows_layer",
    base_id: int = 0x700000,
) -> list[RawContainer]:
    """Parse a real CK3 .gui file into simulated RawContainers."""
    txt = gui_path.read_text(encoding="utf-8-sig", errors="ignore")
    return parse_gui_text_to_containers(txt, layer_name=layer_name, loc_map=loc_map, base_id=base_id)
