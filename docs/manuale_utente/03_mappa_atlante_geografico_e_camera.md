# 03 — Mappa, Atlante Geografico e Camera

Questo capitolo descrive gli strumenti Zero-Mod per orientarti sul mondo di Crusader Kings III, cercare qualsiasi feudo del pianeta e verificare in tempo reale cosa inquadra la telecamera.

---

## 1. Atlante Geografico ad Albero NVDA

- **Se premi `NVDA + Shift + A` oppure `Alt + Shift + M`**:
  - **Allora** si apre l'**Esploratore Atlante ad Albero**, sincronizzato con il database geografico reale del gioco (`Continenti`, `Imperi`, `Regni`, `Ducati` e `Contee`).
  - Naviga tra continenti, regni e contee con le normali frecce dell'albero ad accessibilità nativa (`Freccia Destra` espande, `Freccia Sinistra` comprime o risale al genitore, `Freccia Su` e `Freccia Giù` scorrono i titoli).
  - Usa il filtro testuale o il pulsante di sincronizzazione con la camera per partire subito dalla provincia inquadrata in gioco.
  - Quando scegli un titolo dall'Atlante e confermi di centrarlo in gioco, l'add-on apre automaticamente `Trova Titolo` compilando il nome scelto; l'attesa deterministica di fine movimento camera (`is_camera_moving()`) interviene poi nel flusso di selezione sovrano in Lobby.

---

## 2. Esploratore Geografico Rapido in Gioco

- **Se premi `Alt + M` oppure `NVDA + Shift + M`**:
  - **Allora** attivi o chiudi l'Esploratore Geografico interno senza uscire dalla finestra di CK3.
  - **Se premi `Freccia Su`, `Freccia Giù`, `Freccia Sinistra` o `Freccia Destra`**: **Allora** esplori i titoli confinanti rispettivamente a Nord, Sud, Ovest ed Est.
  - **Se premi `Pagina Giù` oppure `Pagina Su`**: **Allora** scendi nelle suddivisioni del titolo corrente (`children`) oppure risali al titolo superiore (`parent`).
  - **Se premi `Alt + Freccia Destra` oppure `Alt + Freccia Sinistra`**: **Allora** scorri in sequenza i confinanti o le suddivisioni locali.
  - **Se premi `NVDA + W`, `Alt + Shift + W` oppure `Asterisco sul tastierino`**: **Allora** leggi i 4 confinanti più vicini con direzione cardinale e distanza.
  - **Se premi `Invio`**: **Allora** apri `Trova Titolo` sul territorio selezionato e chiudi l'esploratore rapido.
  - **Se premi `Escape` oppure ripremi `Alt + M`**: chiudi l'Esploratore Geografico rapido.

---

## 3. Lettura Camera Live e Clic al Centro Mappa

- **Se premi `Alt + Shift + C` oppure `NVDA + Shift + C`**:
  - **Allora** NVDA legge in tempo reale dai dati di `CJominiMap` e del mondo tattico in RAM:
    - nome della provincia e della contea attualmente al centro della visuale con contesto de jure (ducato, regno, impero);
    - proprietà o controllo (tua, di un vassallo o altrui), eventuale fortezza e livello d'assedio;
    - presenza di battaglie o armate locali, armata attualmente selezionata, data Jomini con stato pausa e livello di zoom.
- **Se premi `Control + Invio`**:
  - **Allora** esegui un clic sinistro esattamente al centro attuale della mappa (utile in Lobby per scegliere il sovrano centrato con `Trova Titolo`, oppure in partita per selezionare una contea o un'armata inquadrata).
- **Se premi `Control + Shift + Invio`**:
  - **Allora** esegui un clic destro esattamente al centro attuale della mappa (utile per inviare la marcia di un'armata già selezionata verso la contea centrata al centro schermo).
- Nota di sicurezza anti-occlusione: se una finestra di dialogo o evento sta coprendo il centro della mappa, l'add-on ti avvisa esplicitamente invece di cliccare alla cieca.
