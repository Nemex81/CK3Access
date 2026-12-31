# CK3Access (CK3 Next Gen v2.0.0)

[English version](README.md)

CK3 Next Gen è un componente aggiuntivo Zero-Mod per NVDA che permette ai giocatori non vedenti e ipovedenti di navigare e giocare a Crusader Kings III (`1.21.2 Florin`) interamente con tastiera, sintesi vocale e display Braille.

## Funzionalità principali della v2.0.0

- **Lettura nativa fuori processo**: legge la gerarchia `CPdxGuiWidget` e lo stato di gioco direttamente dalla memoria di `ck3.exe` in sola lettura (`ReadProcessMemory`), senza modificare file di gioco e senza OCR.
- **Interfaccia bilingue dell'add-on (Italiano e Inglese)**: tutti gli annunci esclusivi, le etichette sintetiche, i cataloghi di aiuto e i dialoghi seguono la lingua selezionata (`auto`, `it` o `en`) lasciando intatti i testi nativi di CK3.
- **Annuncio versione all'avvio e auto-updater GitHub Releases**: annuncia la versione attiva una sola volta all'avvio e controlla in modo asincrono `Nemex81/CK3Access` via HTTPS con verifica rigorosa SHA-256, sicurezza ZIP e `manifest.ini` (silenzioso e fail-safe su HTTP `403`/`404` finché il repository è privato).
- **Salvataggio rapido manuale (`Control+S`)**: pilota in sicurezza il menu di pausa e la finestra di salvataggio con `VK_ESCAPE` differito (evitando `Ctrl+Esc`), rilevamento automatico della modalità Ironman, gestione popup di sovrascrittura e conferma sonora.
- **Finestra Impostazioni persistenti (`Alt+Shift+S` o `NVDA+Alt+Shift+S`)**: dialogo modale accessibile con 15 opzioni validate e salvate in `config.conf["ck3Access"]`, sincronizzazione bidirezionale con le scorciatoie rapide, apertura cartella log, controllo aggiornamenti manuale e ripristino predefiniti transazionale.
- **Accessibilità completa del gameplay**: zone semantiche, navigazione entità Master-Detail, Navigatore Rapido ricercabile, Atlante Geografico ad albero, Centro Comando Guerre, telecronaca di guerra a 4 livelli, cronologia 100 notifiche, decodifica araldica CoA con fix overflow Robin Hood, rilevamento opzioni radio/esclusive e rifiniture domicilio/intrigo per Avventuriero Senza Terra.

## Struttura del repository

- `addon/`: sorgenti dell'add-on NVDA (`manifest.ini`, `appModules/ck3.py`, `appModules/ck3_core/`, `appModules/ck3_platform/`, `doc/`).
- `companion_mod/`: file opzionali della companion mod.
- `tests/`: suite automatizzata `unittest` comprensiva di invarianti statici e test anti-drift documentali.
- `tools/`: sonde read-only live ed estrattore automatico schema (`tools/extract_pdxgui_schema.py`).
- `scripts/`: script di deploy (`scripts/deploy_nvda_addon.ps1`), pacchettizzazione (`scripts/build_nvda_addon_package.ps1`) e aggiornamento schema/build (`scripts/update_ck3_schema_and_deploy.ps1`).
- `docs/`: specifiche tecniche e manuale utente in italiano ([Indice Manuale Utente](docs/manuale_utente/00_indice_generale_e_primi_passi.md)).

## Documentazione tecnica

- [Architettura (IT)](docs/ARCHITECTURE_ita.md) e [Architecture Specification (EN)](docs/ARCHITECTURE.md)
- [API interne e contratti (IT)](docs/API_ita.md) e [Internal API & Contracts (EN)](docs/API.md)
- [Changelog (IT)](CHANGELOG_ita.md) e [Changelog (EN)](CHANGELOG.md)

## Verifica, deploy e pacchetto

Eseguire la suite completa dalla radice del repository:

```powershell
python -B -m unittest discover -s tests -p "test_*.py"
```

Distribuire localmente in NVDA con backup preventivo e verifica SHA-256:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\deploy_nvda_addon.ps1
```

Generare il pacchetto installabile `.nvda-addon` in `dist/`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_nvda_addon_package.ps1
```

Nota: alcuni test storici di replay utilizzano acquisizioni archiviate localmente nella cartella manager del progetto quando disponibili e vengono saltati in sicurezza se assenti.
