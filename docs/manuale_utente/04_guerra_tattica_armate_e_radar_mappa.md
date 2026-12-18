# 04 — Guerra Tattica, Armate e Radar Mappa Zero-Mod

Questo capitolo illustra gli strumenti tattici Zero-Mod introdotti per comandare armate, monitorare assedi e battaglie ed esplorare i segnali sullo schermo senza dipendere dal mouse.

---

## 1. Vista Tattica di Guerra e Armate (`Alt + Shift + T` oppure `NVDA + Shift + T`)

- **Se premi `Alt + Shift + T` oppure `NVDA + Shift + T`** durante una partita attiva (senza finestre modali aperte):
  - **Allora** si apre il pannello virtuale **Vista Tattica di Guerra e Armate**, costruito leggendo direttamente dalla RAM tutte le armate attive (`CArmy`), gli assedi (`CSiege`) e i combattimenti (`CCombat`) tramite proiezione 3D della telecamera.
- **Struttura delle 4 zone** (cambia zona con **`Alt + Freccia Destra`** oppure **`Alt + Freccia Sinistra`**, scorri le voci con **`Freccia Giù`** e **`Freccia Su`**):
  1. **Armate**: distingue le tue armate dalle altre armate attive (alleate o nemiche) annunciando nome, forza in soldati, provincia attuale, provincia di destinazione, avanzamento della marcia in percentuale, rifornimenti e stati speciali (selezionata, in ritirata, in razzia, imbarcata, in raduno).
  2. **Assedi**: indica provincia assediata, percentuale di avanzamento calcolata sul livello fortezza e stato di eventuale assalto in corso.
  3. **Battaglie**: indica provincia dello scontro, truppe attaccanti contro truppe difensori e fase di inseguimento.
  4. **Riepilogo Tattico**: totali aggregati di armate proprie, soldati totali, assedi e scontri in corso.
- **Azioni sugli elementi della Vista Tattica**:
  - **Se l'elemento è dentro lo schermo visibile (viewport)**:
    - **Se premi `Invio`**: **Allora** invii un clic sinistro sulle coordinate proiettate dell'armata o provincia per selezionarla subito.
    - **Se premi `Shift + Invio`**: **Allora** invii un clic destro per ordinare la marcia di un'armata già selezionata verso quella posizione.
  - **Se l'elemento è fuori dallo schermo visibile**:
    - **Se premi `Shift + Invio`**: **Allora** l'add-on rifiuta il clic destro con un avviso vocale sicuro per impedire ordini involontari fuori visuale.
    - **Se premi `Invio`**: **Allora** l'add-on apre automaticamente `Trova Titolo` centrando la camera sulla provincia di quell'armata, assedio o battaglia.
- **Se premi `Escape` oppure ripremi `Alt + Shift + T`**: chiudi la Vista Tattica e torni al gioco.

---

## 2. Radar Mappa Tattico (`NVDA + Shift + R`) e Outliner (`Alt + U`)

- **Se premi `NVDA + Shift + R`** (senza finestre modali aperte; `Alt + R` è stato lasciato libero per aprire la Fede nativa di CK3):
  - **Allora** apri il **Radar Mappa Tattico Zero-Mod**, che combina i widget interattivi della mappa visibile con i pin tattici proiettati dalla memoria, indicando per ogni elemento il settore dello schermo (Nord-Ovest, centro schermo, Sud-Est e così via).
  - **Se premi `Invio`** su un pin: lo selezioni con clic sinistro e il radar si chiude.
  - **Se premi `Shift + Invio`** su un pin: invii il clic destro di marcia su quelle coordinate e il radar si chiude.
- **Se premi `Alt + U` oppure `NVDA + Shift + U`**:
  - **Allora** salti direttamente alla sezione **Outliner e Armate** dell'HUD per selezionare o ispezionare subito i tuoi reggimenti, cantieri o feudi principali.

---

## 3. Protezione Finestre Modali e Uso di Ricerca Nativa

- Se è aperta una finestra prioritaria o modale (come un Evento, una Conferma oppure un menu a discesa), l'add-on blocca l'apertura di Radar e Vista Tattica chiedendoti di risolvere o chiudere prima la finestra modale, evitando sovrapposizioni invisibili.
- In gioco CK3 puoi inoltre usare **`V`** (Trova Titolo) e **`C`** (Trova Personaggio) per aprire le ricerche native indicizzate da `CPdxGuiEditbox`.
