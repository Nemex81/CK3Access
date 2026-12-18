# Manuale Utente CK3 Next Gen (Edizione Italiana Accessibile NVDA)

Benvenuto nel manuale ufficiale per giocatori non vedenti di **CK3 Next Gen**, l'add-on **NVDA** progettato per rendere accessibile **Crusader Kings III (`1.21.2 Florin`)** in modalità **Strada 1 Zero-Mod**. Tutto funziona leggendo in sola lettura i controlli reali del motore grafico `CPdxGui`, lo stato del mondo e i testi direttamente dalla memoria, senza modificare alcun file del gioco e mantenendo intatto il checksum multiplayer.

Tutti i documenti di questa cartella sono formattati in modo **100% lineare per lo screen reader NVDA** con logica *"Se premi... Allora..."*, senza tabelle visuali né simboli direzionali.

---

## Profilo NVDA Consigliato per `ck3`

- **Avvio pulito**: utilizza **NVDA `2026.1 x64`** oppure una versione compatibile a 64 bit con il profilo attivo dell'add-on `ck3`.
- **Nessuna modalità riposo**: non attivare mai la Modalità Riposo (*Sleep Mode*) di NVDA dentro Crusader Kings III, altrimenti i comandi dell'add-on vengono bloccati.
- **Tastiera italiana ed esecuzione Zero Mouse**: tutti i controlli avvengono tramite tastiera completa, tastierino numerico e combinazioni dedicate.

---

## I Due Comandi di Aiuto In Gioco

Proprio come nell'ecosistema SkyrimAccess, puoi consultare i comandi in qualsiasi momento direttamente dentro il gioco senza aprire finestre esterne che rubano il focus:

- **Catalogo Comandi a Categorie — `Alt + H`, `NVDA + Shift + H` oppure `Alt + Shift + F1`**:
  - **Se premi uno di questi tasti**: **Allora** si apre il catalogo vocale suddiviso in **6 categorie** identiche ai capitoli di questo manuale, e NVDA legge il totale delle categorie e il conteggio esatto dei comandi nella categoria selezionata.
  - Scorri le categorie con **`Freccia Giù`** e **`Freccia Su`** (oppure **`Home`** e **`Fine`**).
  - Premi **`Invio`** oppure **`Freccia Destra`** per entrare dentro la categoria scelta e ascoltare i comandi voce per voce.
  - Premi **`Backspace`** oppure **`Freccia Sinistra`** per tornare all'elenco delle categorie mantenendo la posizione sulla categoria appena aperta.
  - Premi **`Escape`** (oppure ripremi **`Alt + H`**, **`NVDA + Shift + H`** o **`Alt + Shift + F1`**) per chiudere il catalogo tornando subito al punto esatto in cui eri, senza chiudere eventuali finestre o eventi del gioco sottostanti.

- **Aiuto Contestuale Finestra Attiva — `Alt + Shift + H` oppure `Alt + Shift + F2`**:
  - **Se premi uno di questi tasti sulla mappa libera o nell'HUD**: **Allora** NVDA elenca solo i comandi legati al controllo del sovrano, mappa, tempo, radar, vista tattica, feed messaggi e tasti nativi di Crusader Kings III.
  - **Se premi uno di questi tasti dentro una finestra di gioco aperta** (esempio: Finestra Personaggio, Il Mio Reame, Militare, Consiglio, Corte, Corte Reale, Intrigo, Fazioni, Decisioni, Commercio, Contea, Trova Titolo, Lobby oppure un Evento modale): **Allora** NVDA elenca esclusivamente i comandi attivi per quella specifica finestra, insieme alle scorciatoie native di CK3 lette in tempo reale dal gioco.
  - **Se sei dentro una modalità dell'add-on** (Vista Tattica, Radar Mappa, Cronologia Messaggi, Esploratore Geografico o modifica campo testo): **Allora** vengono elencati solo i tasti di quella modalità.
  - Scorri le voci con **`Freccia Su`** e **`Freccia Giù`** (oppure **`Pagina Su`** e **`Pagina Giù`**) e chiudi con **`Escape`**, **`Alt + Shift + H`** oppure **`Alt + Shift + F2`**.

---

## Indice dei Capitoli del Manuale

1. **[01 — Navigazione Schermate, Zone e Campi Testo](./01_navigazione_schermate_zone_e_testo.md)**: scorrimento voci, salti tra zone semantiche, schede multiple, attivazione, clic destro contestuale e scrittura sicura nei campi testo.
2. **[02 — Tooltip Smart Hover, Dettagli e Navigatore Rapido](./02_tooltip_dettagli_e_navigatore_rapido.md)**: lettura completa dei tooltip bloccati o informativi, lettura narrativa della finestra, ricerca istantanea di qualsiasi pulsante nel Navigatore Rapido e filtro etichette.
3. **[03 — Mappa, Atlante Geografico e Camera](./03_mappa_atlante_geografico_e_camera.md)**: Esploratore Atlante ad Albero (Continenti, Imperi, Regni, Ducati e Contee), Esploratore Geografico a frecce cardinali, lettura provincia sotto la camera, clic al centro mappa e flusso in Lobby.
4. **[04 — Guerra Tattica, Armate e Radar Mappa Zero-Mod](./04_guerra_tattica_armate_e_radar_mappa.md)**: Vista Tattica di Guerra e Armate letta in tempo reale dalla memoria, ordini di selezione e marcia su viewport, fallback fuori schermo con Trova Titolo, Radar Mappa Tattico e Outliner.
5. **[05 — HUD, Avvisi Attivi, Cronologia e Finestre Principali di CK3](./05_hud_cronologia_messaggi_e_finestre_di_gioco.md)**: Pannello Avvisi e Azioni Attive (`NVDA + Shift + F`, `Alt + F`), cronologia rapida (`Control + Alt + Pagina Su/Giù/Inizio/Fine`) con filtri categoria (`Shift + Pagina Su/Giù`), lettura RAM di avvisi, progressi e offerte diplomatiche, barra rapida HUD (`Control + Shift + 1..0` e `V, Y, E, O`), pannello HUD completo, orologio Jomini e tasti rapidi nativi di Crusader Kings III.
6. **[06 — Diagnostica, Servizio e Risoluzione Problemi](./06_diagnostica_servizio_e_risoluzione_problemi.md)**: verifica stato memoria, sospensione temporanea, istantanee diagnostiche sicure per la privacy (`NVDA + Shift + D`/`K`), log runtime centralizzato a doppio livello (`Alt + Shift + L`) e aggiornamento schema dopo una patch del gioco.
