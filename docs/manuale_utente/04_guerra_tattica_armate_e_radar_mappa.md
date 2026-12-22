# 04 — Guerra Tattica, Armate e Radar Mappa Zero-Mod

Questo capitolo illustra gli strumenti tattici Zero-Mod introdotti per comandare armate, monitorare assedi e battaglie ed esplorare i segnali sullo schermo senza dipendere dal mouse.

---

## 1. Centro Comando Guerre (`Alt + Shift + T` oppure `NVDA + Shift + T`)

- **Se premi `Alt + Shift + T` oppure `NVDA + Shift + T`** durante una partita attiva (senza finestre modali aperte):
  - **Allora** si apre il pannello virtuale **Centro Comando Guerre**, costruito combinando i banner guerra della HUD con la lettura diretta dalla RAM di guerre (`CWar`), armate (`CArmy`), assedi (`CSiege`) e combattimenti (`CCombat`).
- **Struttura delle zone** (cambia zona con **`Alt + Freccia Destra`** oppure **`Alt + Freccia Sinistra`**, scorri le voci con **`Freccia Giù`** e **`Freccia Su`**):
  - **Guerre e Razzie Attive**: banner interattivi delle tue guerre e razzie con punteggio e stato `Pronto a imporre richieste` (senza duplicati decorativi degli stemmi).
  - **Emergenze e Minacce Immediate**: assedi nemici sul tuo territorio, tue battaglie in corso e armate nemiche o razziatori dentro i tuoi confini. Gli assedi interni tra vassalli in tempo di pace non generano falsi allarmi.
  - **Le Tue Armate**: elencate con numerazione progressiva inequivocabile (`Tua armata 1`, `Tua armata 2` e così via), comandante reale, forza in soldati, stato operativo (in assedio con percentuale, in battaglia, in marcia, in ritirata, in raduno, imbarcata) e rifornimenti.
  - **Nemici e Alleati nelle Tue Guerre**: armate ostili e alleate coinvolte nei tuoi conflitti, con proprietario, comandante, direzione cardinale e distanza rispetto a te.
  - **Assedi Attivi e Battaglie Attive**: filtrati sulle tue guerre, con avanzamento assedio, eventuale assalto in corso, forze attaccanti contro difensori e fase di inseguimento.
  - **Altre Guerre nel Mondo**: tutte le altre guerre attive ordinate per vicinanza al tuo regno, con attaccante, difensore, numero di eventuali alleati, titolo conteso in italiano, punteggio obiettivi (ticking warscore, quando attivo) e direzione cardinale.
    - **Se premi `Invio`** su una guerra estera: **Allora** apri `Trova Titolo` (`V`) precompilato sul territorio conteso per centrare subito la camera.
    - **Se premi `Shift + Invio`** su una guerra estera: **Allora** apri il sottomenu **Opzioni guerra** con `Centra territorio conteso`, `Cerca attaccante` (`C`), `Cerca difensore` (`C`) per aprire la scheda personaggio e raggiungere la `Panoramica Guerra` completa, più eventuali assedi e battaglie attive sulle contee contese (`Escape` torna al Centro Comando Guerre).
  - **Riepilogo Partita**: separa in modo netto i tuoi dati (guerre attive, assedi nemici su tuo territorio, tuoi assedi, tue battaglie, tue armate) dai totali mondiali (altre guerre, assedi tra vassalli, altri assedi, altre battaglie).
- **Azioni sugli elementi tattici (armate, assedi, battaglie)**:
  - **Se l'elemento è dentro lo schermo visibile (viewport)**:
    - **Se premi `Invio`**: **Allora** invii un clic sinistro sulle coordinate proiettate dell'armata o provincia per selezionarla subito.
    - **Se premi `Shift + Invio`**: **Allora** invii un clic destro per ordinare la marcia di un'armata già selezionata verso quella posizione.
  - **Se l'elemento è fuori dallo schermo visibile**:
    - **Se premi `Shift + Invio`**: **Allora** l'add-on rifiuta il clic destro con un avviso vocale sicuro per impedire ordini involontari fuori visuale.
    - **Se premi `Invio`**: **Allora** l'add-on apre automaticamente `Trova Titolo` centrando la camera sulla provincia di quell'armata, assedio o battaglia.
- **Se premi `Escape` oppure ripremi `Alt + Shift + T`**: chiudi il Centro Comando Guerre e torni al gioco.

---

## 2. Bollettino Rapido (`Alt + Shift + B` oppure `NVDA + Shift + B`) e Telecronaca di Guerra a 4 Livelli (`Control + Shift + W`)

- **Se premi `Alt + Shift + B` oppure `NVDA + Shift + B`**:
  - **Allora** NVDA legge un bollettino sintetico immediato con guerre attive, eventuali emergenze (assedi subiti esclusi quelli tra vassalli, tue battaglie, nemici nei confini) e forza delle tue armate.
- **Se premi `Control + Shift + W`**:
  - **Allora** cicli tra i 4 livelli della telecronaca e allarmi proattivi di guerra (il tasto funziona sempre, anche in pace o nei menu, con zero letture RAM quando sei in pace o su `Spento`):
    - **Principali (predefinito)**: solo emergenze critiche (soglie punteggio guerra `+100%`, `-50%`, `-80%`, `-100%`, nuovo assedio nemico su tuo territorio, ingresso nemico nei confini, inizio tua battaglia, assedio tuo concluso).
    - **Estesi**: aggiunge sulla mappa principale spostamenti significativi di tue armate e nemiche (solo cambio provincia o destinazione), soglie assedio `50%` e `80%`, avvio assalto, passaggio battaglia a fase inseguimento e conclusione battaglia.
    - **Dettagliati**: aggiunge ritirate, imbarchi o sbarchi, rifornimenti critici sotto il `50%`, movimenti delle armate alleate e variazioni del punteggio obiettivi pari o superiori al `10%`.
    - **Spento**: nessun avviso proattivo e zero letture RAM in background.
  - Quando apri una finestra di gioco o un evento narrativo, i livelli `Estesi` e `Dettagliati` scendono automaticamente a `Principali` per non interrompere la lettura della schermata.

---

## 3. Radar Mappa Tattico (`NVDA + Shift + R`) e Outliner (`Alt + U`)

- **Se premi `NVDA + Shift + R`** (senza finestre modali aperte; `Alt + R` è stato lasciato libero per aprire la Fede nativa di CK3):
  - **Allora** apri il **Radar Mappa Tattico Zero-Mod**, che combina i widget interattivi della mappa visibile con i pin tattici proiettati dalla memoria, indicando per ogni elemento il settore dello schermo (Nord-Ovest, centro schermo, Sud-Est e così via).
  - **Se premi `Invio`** su un pin: lo selezioni con clic sinistro e il radar si chiude.
  - **Se premi `Shift + Invio`** su un pin: invii il clic destro di marcia su quelle coordinate e il radar si chiude.
- **Se premi `Alt + U` oppure `NVDA + Shift + U`**:
  - **Allora** salti direttamente alla sezione **Outliner e Armate** dell'HUD per selezionare o ispezionare subito i tuoi reggimenti, cantieri o feudi principali.

---

## 4. Protezione Finestre Modali e Uso di Ricerca Nativa

- Se è aperta una finestra prioritaria o modale (come un Evento, una Conferma oppure un menu a discesa), l'add-on blocca l'apertura di Radar e Vista Tattica chiedendoti di risolvere o chiudere prima la finestra modale, evitando sovrapposizioni invisibili.
- In gioco CK3 puoi inoltre usare **`V`** (Trova Titolo) e **`C`** (Trova Personaggio) per aprire le ricerche native indicizzate da `CPdxGuiEditbox`.
