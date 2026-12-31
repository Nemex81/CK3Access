# -*- coding: UTF-8 -*-
"""Read-only CLI live probe for CK3 CPdxGuiWidget memory inspection."""

from __future__ import annotations

import argparse
import ctypes
from pathlib import Path
import sys

if sys.platform == "win32":
    try:
        ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass

ADDON_ROOT = Path(__file__).resolve().parent.parent / "addon"
if str(ADDON_ROOT) not in sys.path:
    sys.path.insert(0, str(ADDON_ROOT))

from appModules.ck3_core.models import ProviderStatus  # noqa: E402
from appModules.ck3_platform.pdxgui_reader import PdxGuiMemoryProvider  # noqa: E402

DEFAULT_SNAPSHOT_DIR = (
    Path(__file__).resolve().parents[2] / "docs" / "report" / "allegati" / "live_snapshots"
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Probe live ck3.exe GUI tree in read-only mode.")
    parser.add_argument("--include-labels", action="store_true", help="Include static labels in zones")
    parser.add_argument("--hud", action="store_true", help="Include HUD and Outliner in snapshot")
    parser.add_argument("--save-snapshot", action="store_true", help="Save JSON snapshot to docs/report/allegati/live_snapshots")
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR, help="Output directory for JSON snapshot")
    parser.add_argument("--tooltip", action="store_true", help="Read current active tooltip text only")
    args = parser.parse_args(argv)

    provider = PdxGuiMemoryProvider()
    try:
        if args.tooltip:
            print("Tooltip:", repr(provider.read_tooltip_only()))
            return 0

        snap = provider.read_snapshot(include_labels=args.include_labels, hud_mode=args.hud)
        print(f"Status: {snap.status.value}")
        print(f"PID: {snap.pid}, Viewport: {snap.viewport_w}x{snap.viewport_h}, Scale: {snap.scale:.2f}")
        if snap.error_detail:
            print(f"Error detail: {snap.error_detail}")
        if snap.version_banner:
            print(f"Banner: {snap.version_banner}")
        print(f"Active screens: {len(snap.screens)}")
        for scr in snap.screens:
            print(f"\n[SCREEN] key={scr.screen_key!r} title={scr.title!r} modal={scr.is_modal}")
            if scr.summary_text:
                print(f"  [SUMMARY] {scr.summary_text}")
            if scr.active_shortcuts:
                print(f"  [SHORTCUTS] {scr.active_shortcuts}")
            for z in scr.zones:
                print(f"  [ZONE] key={z.key!r} title={z.title!r} items={len(z.items)} scrollable={z.scrollable}")
                for idx, it in enumerate(z.items, 1):
                    pt = f"({it.client_point.x:.0f},{it.client_point.y:.0f})" if it.client_point else "None"
                    sel = " sel=True" if it.selected else ""
                    print(
                        f"    {idx:2d}. {it.label!r} | kind={it.kind.value} ena={it.enabled}{sel} "
                        f"name={it.name!r} pt={pt}"
                    )
            if scr.narrative_texts:
                print(f"  [NARRATIVE] {len(scr.narrative_texts)} lines (first 5: {scr.narrative_texts[:5]})")

        if args.save_snapshot:
            out_path = provider.dump_diagnostic_snapshot(str(args.snapshot_dir))
            print(f"\nSaved JSON snapshot: {out_path}")

        return 0 if snap.status == ProviderStatus.READY else 2
    finally:
        provider.close()


if __name__ == "__main__":
    raise SystemExit(main())
