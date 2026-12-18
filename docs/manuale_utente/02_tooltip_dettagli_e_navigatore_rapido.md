# 02 — Tooltip Smart Hover, Dettagli e Navigatore Rapido

Questo capitolo spiega come ottenere ogni descrizione nascosta dei pulsanti, consultare tutti i testi di una schermata e saltare istantaneamente a qualsiasi comando tramite ricerca testuale.

---

## 1. Tooltip e Letture Complete della Schermata

- **Se premi `NVDA + D`, `Alt + Shift + D` oppure `Diviso sul tastierino`**:
  - **Allora** NVDA legge il tooltip completo del controllo selezionato. I tooltip statici o pre-caricati da `CPdxGuiTooltipText` e `SDataContext` vengono letti a zero ritardo; se il tooltip viene generato su richiesta dal gioco, l'add-on esegue uno Smart Hover silenzioso e parcheggia poi il cursore in sicurezza per evitare blocchi grafici sui clic successivi.
  - Sui pulsanti disabilitati, questa lettura rivela quasi sempre i requisiti esatti mancanti (pietà, prestigio, relazioni, cultura o età).
- **Se premi `NVDA + W`, `Alt + Shift + W` oppure `Asterisco sul tastierino`**:
  - **Allora** NVDA legge in sequenza tutti i testi informativi, descrittivi o narrativi presenti nella finestra attiva (testi di eventi, effetti di decisioni, caratteristiche storiche o biografie).
- **Se premi `Alt + N` oppure `NVDA + Shift + N`**:
  - **Allora** l'add-on legge le scorciatoie native reali registrate da `CPdxGuiShortcutManager` nella finestra attualmente aperta.
- **Se premi `Alt + L` oppure `NVDA + Shift + L`**:
  - **Allora** includi o escludi nella navigazione con `Freccia Su` e `Freccia Giù` le etichette puramente informative non cliccabili (utile quando vuoi concentrarti solo sui pulsanti oppure leggere ogni statistica sparsa nella schermata).

---

## 2. Navigatore Rapido Ricercabile NVDA

- **Se premi `NVDA + Shift + G` oppure `Alt + Shift + G`**:
  - **Allora** si apre una finestra accessibile NVDA che raccoglie tutte le zone e tutti i controlli della schermata o vista tattica attiva in un elenco istantaneamente filtrabile.
  - Digita qualsiasi parola chiave nel campo filtro (esempio: `"matrimonio"`, `"dichiara"`, `"roma"`, `"costruisci"`) per ridurre subito l'elenco.
  - **Se premi `Invio` sulla voce trovata**: **Allora** il dialogo si chiude, il focus torna al gioco e il controllo scelto viene attivato con clic sinistro.
  - **Se premi `Shift + Invio` sulla voce trovata**: **Allora** viene inviato il clic destro sul controllo selezionato.
  - **Se premi `Control + Invio` nel dialogo oppure scegli `Vai alla voce`**: sposti il cursore dell'add-on sulla voce scelta senza attivarla subito.
  - **Se premi `Escape`**: chiudi il Navigatore Rapido tornando esattamente dove eri nel gioco.
