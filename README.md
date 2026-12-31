# CK3Access (CK3 Next Gen v2.0.0)

[Versione italiana](README_ita.md)

CK3 Next Gen is a Zero-Mod NVDA add-on that lets blind and low-vision players navigate and play Crusader Kings III (`1.21.2 Florin`) entirely with the keyboard, speech output, and Braille.

## Main Features in v2.0.0

- **Direct out-of-process UI reading**: reads `CPdxGuiWidget` trees and game state snapshots directly from `ck3.exe` memory in read-only mode (`ReadProcessMemory`), with zero game file edits and zero OCR.
- **Bilingual add-on interface (Italian and English)**: all exclusive add-on announcements, synthetic labels, help catalogs, and dialogs follow the chosen language (`auto`, `it`, or `en`) while leaving CK3 game text untouched.
- **Startup version announcement and optional GitHub Releases auto-updater**: announces the active version once at startup and performs a non-blocking HTTPS check against `Nemex81/CK3Access` with strict SHA-256, ZIP, and `manifest.ini` verification (fail-safe silent on HTTP `403`/`404` while the repository is private).
- **Manual Quick Save (`Control+S`)**: drives CK3's pause menu and save dialog safely with deferred `VK_ESCAPE` (never firing `Ctrl+Esc`), automatic Ironman detection, overwrite confirmation handling, and audio confirmation.
- **Persistent Settings Dialog (`Alt+Shift+S` or `NVDA+Alt+Shift+S`)**: modal accessible dialog storing 15 validated options in NVDA `config.conf["ck3Access"]` with bidirectional shortcut sync, log folder shortcut, manual update check, and transactional reset.
- **Complete gameplay accessibility**: semantic zones, entity Master-Detail navigation, searchable Quick Navigator, Geographic Atlas Tree, War Command Center, 4-level war commentary, 100-entry notification history, Coat of Arms heraldic decoding with Robin Hood table overflow fix, radio/exclusive option detection, and adventurer domicile/intrigue refinements.

## Repository Layout

- `addon/`: NVDA add-on source (`manifest.ini`, `appModules/ck3.py`, `appModules/ck3_core/`, `appModules/ck3_platform/`, `doc/`).
- `companion_mod/`: optional companion mod assets.
- `tests/`: automated `unittest` suite including static invariants and docs anti-drift checks.
- `tools/`: read-only live probes and automatic schema extraction tools (`tools/extract_pdxgui_schema.py`).
- `scripts/`: deployment (`scripts/deploy_nvda_addon.ps1`), packaging (`scripts/build_nvda_addon_package.ps1`), and build-update scripts (`scripts/update_ck3_schema_and_deploy.ps1`).
- `docs/`: technical specs and Italian user manual ([User Manual Index](docs/manuale_utente/00_indice_generale_e_primi_passi.md)).

## Technical Documentation

- [Architecture Specification (EN)](docs/ARCHITECTURE.md) and [Architettura (IT)](docs/ARCHITECTURE_ita.md)
- [Internal API & Contracts (EN)](docs/API.md) and [API interne e contratti (IT)](docs/API_ita.md)
- [Changelog (EN)](CHANGELOG.md) and [Changelog (IT)](CHANGELOG_ita.md)

## Build, Verification, and Packaging

Run the full automated suite from the repository root:

```powershell
python -B -m unittest discover -s tests -p "test_*.py"
```

Deploy locally to NVDA with backup and SHA-256 verification:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\deploy_nvda_addon.ps1
```

Build the installable `.nvda-addon` package into `dist/`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_nvda_addon_package.ps1
```

Note: several historical replay tests consume archived local captures when present in the project manager folder and skip gracefully when absent.
