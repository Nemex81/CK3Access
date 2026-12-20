# 05 — HUD, Avvisi Attivi, Cronologia e Finestre Principali di CK3

Questo capitolo descrive il controllo dell'interfaccia HUD, l'orologio di gioco, il feed nativo privo di rumore visivo e l'elenco completo delle scorciatoie principali di Crusader Kings III.

---

## 1. Pannello HUD, Riepilogo Sovrano e Orologio Jomini

- **Se premi `Alt + I` oppure `NVDA + Shift + I`**:
  - **Allora** sulla mappa libera NVDA annuncia la data Jomini corrente, lo stato di pausa o la velocità attiva e il riepilogo del tuo sovrano (risorse o stato disponibile); dentro l'HUD o nelle finestre legge le informazioni sintetiche principali.
- **Se premi `Alt + O` oppure `NVDA + Shift + O`**:
  - **Allora** apri o chiudi il **Pannello Completo HUD e Outliner**, suddiviso in barra superiore, risorse, pulsanti rapidi laterali, Outliner e azioni correnti.
  - Usa **`Alt + Freccia Destra`** e **`Alt + Freccia Sinistra`** per cambiare zona e **`Invio`** per aprire qualunque finestra dell'interfaccia.

---

## 2. Pannello Avvisi e Azioni Attive, Cronologia Rapida e Annunci Live

- **Se premi `NVDA + Shift + F`** (sempre disponibile) **oppure `Alt + F`**:
  - **Allora** apri il pannello **Avvisi e Azioni Attive** a zona unica, con l'elenco diretto degli elementi cliccabili: avvisi urgenti (`GUIAlertItem`), offerte diplomatiche con giorni alla scadenza, situazioni critiche, suggerimenti di Situazione Corrente (`Tab`) e banner attivi. Premi **`Invio`** per aprire l'elemento, **`Shift + Invio`** per scartare un avviso o offerta diplomatica, oppure **`NVDA + D`** per leggere i dettagli del tooltip.
  - **Passthrough selettivo di `Alt + F`**: se ti trovi in una delle `8` finestre di CK3 che usano `Alt + F` nativamente (Fede, Luoghi Santi, Creazione Luogo Sacro, Esercito, Il Mio Reame, Personaggio, Impostazioni Messaggi o Conferma Interazione), `Alt + F` viene passato direttamente al gioco per attivare vista compatta o divisione armate; in quelle finestre puoi aprire comunque il pannello in ogni momento con **`NVDA + Shift + F`**.
- **Se premi `Control + Alt + Pagina Su`, `Pagina Giù`, `Inizio` oppure `Fine`**:
  - **Allora** scorri al volo la **cronologia circolare delle ultime 100 notifiche** (avvisi, offerte diplomatiche, messaggi feed e toast) senza aprire alcun pannello e senza interrompere la schermata in cui ti trovi.
  - **Se premi `Shift + Pagina Su` oppure `Shift + Pagina Giù`** (fuori dai campi di modifica testo): cambi il **filtro di consultazione** della cronologia scegliendo ciclicamente tra *Tutte*, *Emergenze e Avvisi*, *Guerra e Battaglie*, *Diplomazia e Reame*, *Famiglia e Dinastia*, *Intrighi e Segreti*, *Corte, Fede e Cultura* e *Attività, Epidemie ed Eventi*; NVDA annuncia subito il filtro attivo e il numero di notifiche presenti.
- **Se premi `Alt + Shift + F`**:
  - **Allora** cambi ciclicamente il profilo di lettura automatica dei feed vocali tra **Standard** (attivo di default), **Essenziale** (solo eventi, emergenze, avvisi e offerte diplomatiche) e **Silenzioso** (annunci automatici disattivati, cronologia comunque salvata).
- **Se premi `Control + Shift + F` (nativo CK3)**:
  - **Allora** il comando passa al gioco per scartare tutte le notifiche nel registro del feed.

---

## 3. Barra Rapida HUD di CK3 Next Gen (`Control + Shift + 1..0` e `V, Y, E, O`)

Per aprire al volo le finestre dell'HUD principale che in CK3 non hanno scorciatoia nativa (oppure sono bloccate da add-on globali di NVDA), premi direttamente durante la partita (senza campo testo né finestre modali aperte):

- **Barra fissa principale (`Control + Shift + 1` fino a `0`)**:
  - **`Control + Shift + 1`**: **Stile di Vita** (apre automaticamente **Focus ed Educazione** se il sovrano è minorenne).
  - **`Control + Shift + 2`**: **Casata e Dinastia** (oppure decisione dinastia teocratica se senza casata).
  - **`Control + Shift + 3`**: **Fede** (affianca il tasto nativo `Alt + R`).
  - **`Control + Shift + 4`**: **Cultura** (affianca il tasto nativo `Alt + T`).
  - **`Control + Shift + 5`**: **Inventario Manufatti**.
  - **`Control + Shift + 6`**: **Elenco Attività** (per organizzare banchetti, cacce, tornei e pellegrinaggi).
  - **`Control + Shift + 7`**: **Titolo Primario del Sovrano**.
  - **`Control + Shift + 8`**: **Corte Reale** (consigliato al posto di `Shift + F2` se usi `logViewer` su NVDA; se il sovrano non ha Corte Reale, NVDA ti avvisa chiaramente).
  - **`Control + Shift + 9`**: **Discendenza / Linea Dinastica** (espande in automatico il menu aggiuntivo dell'HUD e apre la scheda).
  - **`Control + Shift + 0`**: **Lettore Musicale** (espande in automatico il menu aggiuntivo dell'HUD e apre il lettore).
- **Barra condizionale (`Control + Shift + V / Y / E / O`)**:
  - **`Control + Shift + V`**: **Pianifica Viaggio** (quando un viaggio è in corso).
  - **`Control + Shift + Y`**: **Diarchia / Condivisione del Potere** (quando la diarchia è attiva nell'HUD).
  - **`Control + Shift + E`**: **Gestione Esattorie / Giurisdizioni Fiscali** (per clan e governi con esattorie).
  - **`Control + Shift + O`**: **Obiettivo del Sovrano** (apre o chiude il pannello dell'obiettivo se attivo nell'HUD).
  - Se uno di questi controlli condizionali non è attivo per il tuo sovrano o momento di partita, NVDA lo annuncia esplicitamente invece di rimanere muto.

---

## 4. Tasti Rapidi Nativi di Crusader Kings III (`1.21.2`)

Quando non sei dentro la guida comandi o un campo testo, puoi aprire direttamente le finestre con tasto nativo di CK3 (tutti leggibili anche tramite `Alt + Shift + H` oppure `Alt + Shift + F2` per vedere le scorciatoie della finestra appena aperta):

- **Controllo tempo, ricerca e pannelli speciali**:
  - **`Spazio`**: mette o toglie la pausa.
  - **`Più`** e **`Meno`**: aumenta o diminuisce la velocità di scorrimento del tempo.
  - **`Tab`**: apre **Situazione Corrente e Suggerimenti** (tutte le priorità e gli avvisi restano consultabili anche nel pannello Avvisi e Azioni Attive con `Alt + F` o `NVDA + Shift + F`).
  - **`Control + Shift + F`**: scarta tutte le notifiche del registro feed.
  - **`Q`**: apre o chiude **Outliner**.
  - **`,` (Virgola)**: apre **Coda Costruzioni** (quando disponibile per il governo).
  - **`0`**: apre l'elenco generale delle **Situazioni**.
  - **`V`**: apre **Trova Titolo**.
  - **`C`**: apre **Trova Personaggio**.
  - **`M`**: apre **Impostazioni Messaggi**.
  - **`P`**: apre **Epidemie**.
  - **`L`**: apre **Leggende**.
- **Finestre principali del sovrano (`F1` fino a `F10`, `Shift + F1`, `Alt + F1`)**:
  - **`F1`**: **Finestra Personaggio**.
  - **`F2`**: **Il Mio Reame** (Dominio, Vassalli, Leggi e Successione).
  - **`F3`**: **Militare** (Coscritti, Uomini d'Arme, Mercenari, Ordini Sacri e Cavalieri).
  - **`F4`**: **Consiglio** (Cancellieri, incarichi sulla mappa e coniuge).
  - **`F5`**: **Commercio e Mercati** (introdotti in CK3 `1.21` Florin).
  - **`F6`**: **Corte** (Posizioni di Corte, Ospiti e Cortigiani).
  - **`F7`**: **Intrigo** (Complotti, Segreti e Ganci).
  - **`F8`**: **Fazioni** (Fazioni contro il reame e soglie di rivolta).
  - **`F9`**: **Decisioni** (oppure **Contratti** per avventurieri senza terra).
  - **`F10`**: **Enciclopedia**.
  - **`Shift + F1`**: **Libro Mastro**.
  - **`Shift + F2`**: **Corte Reale** (nativo CK3; se intercettato da `logViewer` su NVDA usa **`Control + Shift + 8`**).
  - **`Alt + F1`**: **Governo Amministrativo o Repubblicano**.
- **Altre schede dirette con `Alt` e `Control + Alt`**:
  - **`Alt + R`**: **Fede** (liberato da CK3 Next Gen spostando il Radar Mappa su `NVDA + Shift + R`).
  - **`Alt + T`**: **Cultura**.
  - **`Control + Alt + R`**: **Convinzioni Personali / Appagamento Spirituale**.
  - **`Alt + D`**: **Domicilio, Campo Avventuriero o Tenuta**.
  - **`Alt + G`**: **Collegio Cardinalizio** (per fedi con elettori clericali).
  - **`Alt + S`**: **Vista Contea della Capitale**.
  - **`Alt + W`**: **Panoramica Guerra** (quando sei in guerra).
  - **`Alt + A`**: **Attività già in corso** (mentre stai partecipando a un'attività; per aprire l'elenco attività usa **`Control + Shift + 6`**).
- **Nota per utenti di SkyrimAccess**: siccome `F1` ed `F2` in CK3 aprono rispettivamente Personaggio e Il Mio Reame, i comandi di aiuto dell'add-on usano **`Alt + H`** / **`NVDA + Shift + H`** / **`Alt + Shift + F1`** per il Catalogo Comandi e **`Alt + Shift + H`** / **`Alt + Shift + F2`** per l'Aiuto Contestuale della finestra attiva.

---

## 5. Impostazioni di Gioco, Regole di Gioco e Impostazioni Messaggi

- **Impostazioni di Gioco (`Gioco`, `Grafica`, `Audio`)**:
  - Apri le Impostazioni dal Menu Principale o dal Menu di Pausa. Cambia scheda con **`Invio`** sulle schede in `Categorie Impostazioni`, poi spostati in `Opzioni, Slider e Menu` con **`Alt + Freccia Destra`**.
  - Ogni opzione annuncia il proprio nome, la categoria e l'eventuale valore formattato o richiesta di riavvio.
  - **Caselle di spunta e Menu a tendina**: premi **`Invio`** per spuntare o per aprire il menu a tendina (scegli la voce con **`Freccia Su`/`Giù`** e conferma con **`Invio`**).
  - **Cursori (`Slider`)**: regola in modo fine con **`Freccia Destra`** e **`Freccia Sinistra`**, oppure a salti ampi con **`Pagina Giù`** e **`Pagina Su`**.
  - **Salvataggio**: in CK3 il tasto **`Escape`** equivale a `Salva e chiudi`; per annullare le modifiche scegli **`Scarta modifiche`** nella zona `Applica e Salva Modifiche`.
- **Regole di Gioco (`game_rules` e Preset)**:
  - Apri le Regole di Gioco dal bottone dedicato nel Menu Principale, nella scelta scenario (`frontend_bookmarks`), in lobby o dal Menu di Pausa.
  - Pre-partita ogni regola è letta come scheda completa (`Titolo regola: valore attuale`, eventuale avviso `blocca obiettivi` e descrizione leggibile con **`NVDA + D`**). Usa **`Freccia Destra`/`Sinistra`** oppure **`Invio`/`Shift + Invio`** per cambiare valore con scorrimento automatico su tutte le `86` regole.
  - In partita dal Menu di Pausa tutte le regole restano comunque consultabili in sola lettura con nome, valore, descrizione e stato **Ironman / Obiettivi**.
  - Nella finestra **Salva Preset Regole di Gioco** puoi scrivere il nome del preset, gestire i preset salvati e leggere con certezza le eventuali conferme di sovrascrittura o eliminazione.
- **Impostazioni Messaggi (`window_message_settings`)**:
  - Ogni riga associa il nome del tipo di messaggio al menu **Aspetto** (`Feed`, `Toast`, `Popup`, `Mai`) e alla casella **Pausa automatica**, oltre alla ricerca per testo, al registro storico e ai messaggi personalizzati.

## Territori e Confini e Guerre in Corso nella scheda personaggio

- **Salto diretto tra le zone interne**: in qualsiasi finestra o pannello virtuale premi **`Control + Alt + 1..9`** (o **`Control + Alt + 0`** per la zona 10) per saltare direttamente alla zona desiderata, lasciando liberi `Control + 1..0` e `Alt + 1..0` per le schede native di CK3.
- **Zona unica `Territori e Confini`**: i confini vengono caricati automaticamente in silenzio `400 ms` dopo l'apertura della scheda (sfruttando la cache sui personaggi già visitati). Il pulsante **Carica/Aggiorna confini e territori** resta in cima alla zona: premi **`Invio`** per forzare l'aggiornamento e **`Freccia Giù`** nella stessa zona per scorrere i confini.
- Se NVDA annuncia dati parziali, alcuni titoli o territori non sono stati riconosciuti. Se il cursore è fuori da `Territori e Confini`, il caricamento automatico e la scadenza restano silenziosi. Riprova manualmente in pausa se cambia la data durante il calcolo.
- Su un confine, **`Invio`** cerca la contea e **`Shift + Invio`** cerca il titolo del vicino. In Trova Titolo digita il nome annunciato. Sul risultato usa **`Shift + Invio`** per centrare la mappa.
- **Zona `Guerre e Conflitti in Corso`**: appare nella scheda personaggio (propria e di terzi) **solo** quando ci sono guerre attive, subito dopo le Schede e prima di `Diplomazia e Alleanze`. Premi **`Invio`** su una guerra per aprire la finestra nativa **Panoramica Guerra** (`war_overview_window`).
- Nella zona **Vassalli e Sottoposti**, le contee vengono associate ai ritratti quando il personaggio è identificabile in memoria.
