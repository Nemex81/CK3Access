# 06 — Diagnostica, Servizio e Risoluzione Problemi

Questo capitolo illustra i comandi di servizio dell'add-on, il salvataggio delle segnalazioni tecniche sicure per la privacy e cosa fare dopo un aggiornamento ufficiale di Crusader Kings III.

---

## 1. Comandi di Servizio e Diagnostica in Gioco

- **Se premi `NVDA + Shift + S`**:
  - **Allora** NVDA annuncia la versione dell'add-on, il PID del processo `ck3.exe`, la scala grafica rilevata e il riepilogo della finestra e del controllo attivo (oppure il motivo esatto se CK3 è in avvio o non compatibile).
- **Se premi `NVDA + Shift + D`**:
  - **Allora** l'add-on salva nella cartella sessione una **istantanea diagnostica completa in JSON** che include metadati macchina (`machine_name`, `os_version`, `cpu_arch`, `nvda_version`), struttura UI, `window_rect`, statistiche di latenza (`perf_stats`), stato mondo tattico e log eventi vocali recenti, oscurando automaticamente testi privati o password dei campi editbox.
- **Se premi `NVDA + Shift + K`**:
  - **Allora** apri una finestra accessibile per allegare una nota testuale facoltativa (fino a `1200` caratteri) all'ultima segnalazione diagnostica salvata (oppure ne crei una preliminare se non ancora acquisita); quando l'add-on è sospeso, in modifica campo testo o con la guida comandi aperta, il comando non apre finestre sovrapposte.
- **Se premi `Alt + Shift + L`**:
  - **Allora** alterni a caldo il livello del **log runtime centralizzato** (`%LOCALAPPDATA%\CK3NextGen\logs\ck3_access_runtime.log`) tra **Leggero** (default distribuibile: sessione, errori, polling lento, transizioni schermata e C-06) e **Debug completo** (traccia anche ogni frase pronunciata da NVDA redatta per la privacy, tutti i comandi, i filtri cronologia e i delta feed/avvisi), persistendo la scelta in `logger_config.json`. Il comando resta disponibile anche quando l'add-on è sospeso o durante la modifica di un campo testo.
- **Se premi `NVDA + Shift + P` oppure `Alt + Shift + P`**:
  - **Allora** sposti manualmente il puntatore del mouse fuori dai controlli attivi del gioco (sulla barra del titolo o sul monitor esterno in modalità finestra, oppure sul margine inferiore sicuro con distanza superiore alla soglia di scorrimento bordo schermo), chiudendo subito eventuali tooltip o anteprime invadenti. Lo spostamento sicuro avviene automaticamente anche ai cambi schermata, alla chiusura dei pannelli virtuali o delle finestre note e alla sospensione dell'add-on.
- **Se premi `NVDA + Shift + E` oppure `Alt + Shift + E`**:
  - **Allora** sospendi o riattivi temporaneamente **CK3 Next Gen**: quando l'add-on è sospeso, nessun tasto di navigazione o aiuto viene intercettato (restano attivi solo riattivazione con `NVDA + Shift + E` o `Alt + Shift + E`, stato lettore con `NVDA + Shift + S`, salvataggio istantanea diagnostica con `NVDA + Shift + D` e cambio livello log runtime con `Alt + Shift + L`), restituendo il comportamento predefinito della tastiera verso il gioco.

---

## 2. Comportamento dopo Aggiornamento Patch di Crusader Kings III

- `CK3 Next Gen` verifica ad ogni aggancio `MZ`/`PE`, `PE TimeDateStamp`, `SizeOfImage`, eventuale `titus_rev.txt` e integrità dei puntatori `CPdxGui`.
- **Se dopo una nuova patch di Steam vedi o ascolti l'avviso `"Versione CK3 cambiata"` (`UNSUPPORTED_VERSION`)**:
  - L'add-on si arresta in modo **fail-closed** evitando qualsiasi lettura errata in memoria.
  - Rigenera lo schema aggiornato dalla cartella del progetto eseguendo l'estrattore cross-patch in pura stdlib Python (`ck3_nextgen\tools\extract_pdxgui_schema.py`) e poi riesegui il deploy dell'add-on verso NVDA (`ck3_nextgen\scripts\deploy_nvda_addon.ps1`).
  - Se solo uno dei sottosistemi opzionali (ad esempio letture tattiche avanzate, feed nativo o DataContext) risultasse cambiato in una patch minore, l'add-on disabilita soltanto quel sottosistema continuando a far funzionare tutta la navigazione UI principale e il fallback GUI/Smart Hover.

---

## 3. Problemi Comuni e Soluzioni Rapide

- **I tasti dell'add-on non rispondono più in gioco**:
  - Verifica con **`NVDA + Shift + E`** oppure **`Alt + Shift + E`** di non aver sospeso l'accessibilità, oppure premi **`NVDA + Ctrl + F3`** per ricaricare i plugin di NVDA se il processo di gioco è stato appena riavviato.
- **Un evento o popup blocca Vista Tattica, Radar o Feed**:
  - Usa **`Alt + Shift + H`** oppure **`Alt + Shift + F2`** per leggere i comandi della finestra modale attiva, scegli la tua opzione con **`Freccia Su`/`Freccia Giù`** e **`Invio`**, oppure chiudi con **`Escape`**.
- **Un pulsante risulta privo di etichetta esplicita**:
  - Premi **`NVDA + D`** (Smart Hover) oppure **`NVDA + W`** per leggere tutti i testi associati e verifica che la versione dello schema corrisponda alla build di CK3 in uso.
