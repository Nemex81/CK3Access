# -*- coding: UTF-8 -*-
"""Structured in-game Help Catalog (categorized & context-aware) for CK3 Next Gen."""

from __future__ import annotations

from dataclasses import dataclass

from .i18n import is_english, localize_key_combo, t, tr
from .locales import CATEGORY_TITLES_EN, HELP_SUMMARY_EN

from .models import ScreenDialog, WidgetKind
from .notifications_catalog import NATIVE_ALT_F_SCREEN_KEYS


@dataclass(frozen=True)
class HelpEntry:
    """Single keyboard shortcut entry with keys and linear Italian explanation."""

    keys: str
    description: str

    def format_speech(self) -> str:
        return f"{self.keys}: {self.description}"


@dataclass(frozen=True)
class HelpCategory:
    """Named help category mirroring a chapter of the user manual."""

    key: str
    title: str
    entries: tuple[HelpEntry, ...]


_CATEGORY_SPEC: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    (
        "navigation",
        "Navigazione Schermate, Zone e Testo",
        (
            ("Frecce Su e Giù", "Scorri le voci della zona attiva con auto-scorrimento negli elenchi."),
            ("NVDA più Tab oppure 5 sul tastierino (anche senza Bloc Num, Clear)", "Rilegge finestra, zona e controllo attualmente selezionato."),
            ("Frecce Sinistra e Destra", "Regola i cursori oppure esplora Ovest ed Est in modalità Mappa."),
            ("Home e Fine", "Salta alla prima o all'ultima voce della zona corrente."),
            ("Pagina Su e Pagina Giù", "Indietreggia o avanza di 5 voci alla volta."),
            ("Shift più A..Z", "Salta ciclicamente alla voce successiva nella lista attiva che inizia con la lettera premuta (disattivato nei campi di testo per scrivere le maiuscole)."),
            ("Alt più Shift più 1 e Alt più Shift più 2", "Esegue al volo l'azione primaria o l'azione secondaria della riga o entità selezionata."),
            ("Alt più Shift più 3", "Legge ad alta voce le azioni dirette disponibili per la riga o entità selezionata senza attivarle."),
            ("Alt più Freccia Su oppure Alt più Freccia Giù", "Scorre manualmente l'elenco visibile e annuncia la percentuale."),
            ("Alt più Freccia Destra oppure Alt più Freccia Sinistra", "Passa alla zona semantica successiva o precedente."),
            ("Control più Alt più 1 fino a 9 e 0", "Salta direttamente alla zona semantica da 1 a 10 della finestra o pannello attivo (0 per la zona 10)."),
            ("Control più Freccia Giù oppure Control più Freccia Su", "Salta direttamente al personaggio o entità successiva o precedente nella zona (o al dettaglio adiacente se una vista dettaglio è aperta)."),
            ("Control più Freccia Destra", "Apre la vista dettaglio dedicata al solo personaggio o entità corrente raccogliendo azioni, incarichi e tratti da tutta la finestra."),
            ("Control più Freccia Sinistra", "Chiude la vista dettaglio entità e riporta il cursore esattamente alla voce originale nella lista completa."),
            ("Control più Tab oppure Control più Shift più Tab", "Passa alla finestra o pannello aperto successivo o precedente."),
            ("Tab nativo", "Apre i suggerimenti o i comandi nativi di CK3 nella schermata corrente."),
            ("Invio oppure Invio sul tastierino", "Attiva il controllo, apre una scheda o entra in modifica su un campo testo."),
            ("Shift più Invio, Shift più Invio sul tastierino oppure Tasto Applicazioni", "Esegue il clic destro contestuale sul controllo, ritratto o titolo."),
            ("Escape", "Chiude la finestra attiva, la vista virtuale oppure esce dal campo testo."),
            ("Alt più Q", "Chiude rapidamente la finestra di gioco o la modalità virtuale attiva."),
            ("Alt più Backspace", "Torna indietro nella finestra corrente oppure esce dal dettaglio entità o modalità virtuale."),
            ("Alt più Fine", "Salta direttamente alla zona Azioni Finestra (Chiudi, Indietro, Centra nella mappa)."),
        ),
    ),
    (
        "details_quicknav",
        "Tooltip, Dettagli e Navigatore Rapido",
        (
            ("NVDA più D oppure Alt più Shift più D oppure Diviso sul tastierino", "Legge il tooltip completo o il motivo di blocco tramite Smart Hover."),
            ("NVDA più W oppure Alt più Shift più W oppure Asterisco sul tastierino", "Legge tutti i testi informativi o narrativi della finestra attiva."),
            ("NVDA più Shift più G oppure Alt più Shift più G", "Apre il Navigatore Rapido ricercabile NVDA per saltare a qualsiasi controllo della schermata."),
            ("Alt più N oppure NVDA più Shift più N", "Legge tutte le scorciatoie native di CK3 attive nella finestra aperta."),
            ("Alt più L oppure NVDA più Shift più L", "Include o esclude le etichette informative non interattive dalla navigazione."),
        ),
    ),
    (
        "map_atlas",
        "Mappa, Atlante Geografico e Camera",
        (
            ("NVDA più Shift più A oppure Alt più Shift più M", "Apre l'Esploratore Atlante Geografico ad Albero (Continenti, Imperi, Regni, Ducati, Contee)."),
            ("Alt più M oppure NVDA più Shift più M", "Attiva o chiude l'Esploratore Geografico rapido sulla mappa a frecce cardinali."),
            ("Alt più Shift più C oppure NVDA più Shift più C", "Legge provincia, contea, proprietà, fortezza, assedio, battaglie, armate e zoom al centro della mappa."),
            ("Control più Invio oppure Control più Invio sul tastierino", "Esegue un clic sinistro esattamente al centro attuale della mappa."),
            ("Control più Shift più Invio oppure Control più Shift più Invio sul tastierino", "Esegue un clic destro esattamente al centro attuale della mappa."),
            ("Alt più G", "Collegio Cardinalizio su mappa libera oppure Centra finestra sulla mappa se una finestra è aperta."),
        ),
    ),
    (
        "tactical_radar",
        "Guerra Tattica, Armate e Radar Mappa",
        (
            ("Alt più Shift più T oppure NVDA più Shift più T", "Apre o chiude il Centro Comando Guerre: tue guerre, emergenze, armate numerate con comandante, assedi, battaglie e Altre Guerre nel Mondo (Invio centra, Shift più Invio opzioni)."),
            ("Alt più Shift più B oppure NVDA più Shift più B", "Legge il bollettino rapido di tutte le guerre attive, assedi subiti, tue battaglie, nemici nei confini e tue armate."),
            ("Control più Shift più W", "Cicla il livello della telecronaca e allarmi proattivi di guerra: Principali, Estesi, Dettagliati o Spento (utilizzabile sempre, anche in pace)."),
            ("NVDA più Shift più R", "Apre o chiude il Radar Mappa Tattico Zero-Mod combinando pin grafici ed elementi militari proiettati sullo schermo."),
            ("Alt più U oppure NVDA più Shift più U", "Salta direttamente a Outliner e riepilogo rapido Armate."),
            ("V in gioco CK3", "Apre Trova Titolo nativo di CK3 per cercare qualsiasi provincia o titolo sulla mappa."),
            ("C in gioco CK3", "Apre Trova Personaggio nativo di CK3 per cercare sovrani, pretendenti e consiglieri."),
        ),
    ),
    (
        "hud_feed_windows",
        "HUD, Cronologia Messaggi e Finestre di Gioco",
        (
            ("Alt più I oppure NVDA più Shift più I", "Nella scheda personaggio Alt più I apre il Menu Interazioni da qualsiasi zona o vista dettaglio; altrove legge il riepilogo del sovrano, data e pausa o titolo e versione (NVDA più Shift più I legge sempre il riepilogo)."),
            ("Alt più O oppure NVDA più Shift più O", "Apre o chiude il pannello completo HUD e Outliner."),
            ("Alt più F oppure NVDA più Shift più F", "Apre o chiude il pannello Avvisi e Azioni Attive (NVDA più Shift più F apre sempre; Alt più F passa a CK3 nelle 8 finestre con vista compatta o divisione armate)."),
            ("Alt più Shift più F", "Cambia il profilo di lettura automatica dei feed vocali: Standard (attivo di default), Essenziale o Silenzioso."),
            ("Control più Alt più Pagina Su, Pagina Giù, Inizio e Fine", "Scorre al volo la cronologia delle ultime 100 notifiche senza aprire alcun pannello (Precedente, Successiva, Più vecchia, Più recente). Usa Shift più Pagina Su oppure Pagina Giù per cambiare filtro categoria."),
            ("Control più S", "Esegue un salvataggio rapido manuale della partita attiva senza navigare nei menu (segnala se Ironman è attivo)."),
            ("Control più Shift più F in CK3", "Scarta tutte le notifiche nel registro del gioco."),
            ("Spazio, Più e Meno in CK3", "Mette o toglie la pausa (Spazio) e regola la velocità di gioco (Più e Meno)."),
            ("Control più Shift più 1 fino a 5 (HUD rapido)", "Apre al volo Stile di Vita o Educazione (Control più Shift più 1), Casata e Dinastia (Control più Shift più 2), Fede (Control più Shift più 3), Cultura (Control più Shift più 4), Inventario Manufatti (Control più Shift più 5)."),
            ("Control più Shift più 6 fino a 0 (HUD rapido)", "Apre al volo Elenco Attività (Control più Shift più 6), Titolo Primario (Control più Shift più 7), Corte Reale (Control più Shift più 8), Discendenza (Control più Shift più 9), Lettore Musicale (Control più Shift più 0)."),
            ("Control più Shift più V, Y, E, O (HUD condizionale)", "Apre al volo Pianifica Viaggio (Control più Shift più V), Diarchia (Control più Shift più Y), Gestione Esattorie (Control più Shift più E), Obiettivo del Sovrano (Control più Shift più O) quando attivi."),
            ("F1 fino a F10, Shift più F1, Shift più F2 e Alt più F1 in CK3", "Apre Personaggio (F1), Reame (F2), Militare (F3), Consiglio (F4), Commercio (F5), Corte (F6), Intrigo (F7), Fazioni (F8), Decisioni o Contratti (F9), Enciclopedia (F10), Libro Mastro (Shift+F1), Corte Reale (Shift+F2), Governo (Alt+F1)."),
            ("Alt più R, T, D, G, S, W, A e Control più Alt più R in CK3", "Apre Fede (Alt+R), Cultura (Alt+T), Domicilio (Alt+D), Collegio Cardinalizio (Alt+G), Capitale (Alt+S), Guerra (Alt+W), Attività in corso (Alt+A), Convinzioni Personali (Ctrl+Alt+R)."),
            ("Q, Virgola, M, P, L, 0, V e C in CK3", "Apre Outliner (Q), Coda Costruzioni (,), Impostazioni Messaggi (M), Epidemie (P), Leggende (L), Situazioni (0), Trova Titolo (V), Trova Personaggio (C)."),
        ),
    ),
    (
        "help_diagnostics",
        "Aiuto, Diagnostica e Servizio",
        (
            ("Alt più H oppure NVDA più Shift più H oppure Alt più Shift più F1", "Apre o chiude questo Catalogo Comandi a categorie con conteggio voci."),
            ("Alt più Shift più H oppure Alt più Shift più F2", "Apre l'Aiuto Contestuale filtrato sui soli comandi della finestra o modalità attiva."),
            ("Backspace", "Torna all'elenco categorie dentro il Catalogo Comandi aperto oppure invia normalmente Backspace al gioco."),
            ("NVDA più Shift più S", "Annuncia lo stato del lettore memoria CPdxGui, PID e finestra attiva."),
            ("NVDA più Shift più D", "Salva una segnalazione diagnostica completa o parziale con cronologia comandi ed esiti."),
            ("NVDA più Shift più K", "Apre la finestra per aggiungere una nota facoltativa all'ultima segnalazione diagnostica."),
            ("Alt più Shift più S oppure NVDA più Alt più Shift più S", "Apre la finestra Impostazioni persistenti di CK3 Next Gen (lingua, feed, telecronaca guerra, suoni, Braille, polling, aggiornamenti e log)."),
            ("Alt più Shift più L", "Alterna il livello di log runtime (Leggero standard o Debug completo) in %LOCALAPPDATA%\\CK3NextGen\\logs."),
            ("NVDA più Shift più P oppure Alt più Shift più P", "Sposta il puntatore del mouse fuori dall'area attiva per chiudere tooltip o popup invadenti."),
            ("NVDA più Shift più E oppure Alt più Shift più E", "Attiva o sospende temporaneamente l'accessibilità CK3 Next Gen."),
        ),
    ),
)


def build_global_help_categories() -> tuple[HelpCategory, ...]:
    """Return the categorized command catalog mirroring the user manual chapters."""
    use_en = is_english()
    return tuple(
        HelpCategory(
            key=cat_key,
            title=CATEGORY_TITLES_EN.get(cat_key, cat_title) if use_en else cat_title,
            entries=tuple(
                HelpEntry(keys=localize_key_combo(k) if use_en else k, description=d)
                for k, d in raw_items
            ),
        )
        for cat_key, cat_title, raw_items in _CATEGORY_SPEC
    )


def format_global_help_summary(categories: tuple[HelpCategory, ...] | None = None) -> str:
    """Return single-paragraph bilingual speech summary of main CK3 Next Gen shortcuts."""
    cats = categories if categories is not None else build_global_help_categories()
    total = sum(len(c.entries) for c in cats)
    if is_english():
        return HELP_SUMMARY_EN.format(total=total, cat_count=len(cats))
    return (
        f"Comandi CK3 Next Gen ({total} voci in {len(cats)} categorie): "
        "Frecce Su e Giù per scorrere le voci, Frecce Sinistra e Destra per regolare i cursori, "
        "Home e Fine per inizio o fine, Alt più Freccia Destra e Alt più Freccia Sinistra per cambiare zona, "
        "Control più Alt più 1 fino a 9 e 0 per saltare direttamente alla zona da 1 a 10, "
        "Control più Freccia Giù o Su per saltare tra entità, Control più Freccia Destra per isolare i dettagli di un personaggio o entità e Control più Freccia Sinistra per tornare alla lista, "
        "Tab nativo per i suggerimenti di gioco, Control più Tab per cambiare pannello, "
        "Invio per attivare, Shift più Invio per clic destro, Escape per chiudere o tornare indietro, "
        "Alt più Q per chiudere finestra o modalità, Alt più Backspace per tornare indietro, Alt più Fine per saltare ad Azioni Finestra, Alt più G per centrare finestra sulla mappa, "
        "Alt più Shift più 1, 2 e 3 per eseguire o leggere le azioni dirette della riga selezionata, "
        "NVDA più Tab oppure 5 sul tastierino (anche senza Bloc Num) per rileggere finestra e controllo corrente, "
        "NVDA più Shift più G oppure Alt più Shift più G per aprire il Navigatore Rapido ricercabile, "
        "NVDA più Shift più A oppure Alt più Shift più M per aprire l'Esploratore Atlante ad Albero, "
        "NVDA più D oppure Diviso sul tastierino per leggere il tooltip, "
        "NVDA più W oppure Asterisco sul tastierino per leggere i testi della finestra, "
        "Alt più O per HUD completo, Alt più U per Outliner e Armate, NVDA più Shift più F oppure Alt più F per il pannello Avvisi e Azioni Attive, "
        "Alt più Shift più F per il profilo lettura automatica feed (Standard, Essenziale, Silenzioso), "
        "Control più Alt più Pagina Su, Pagina Giù, Inizio o Fine per scorrere la cronologia notifiche al volo e Shift più Pagina Su o Pagina Giù per filtrarla, Control più Shift più F per scartare tutti i messaggi, "
        "NVDA più Shift più R per Radar Mappa Tattico Zero-Mod, Alt più Shift più T per Centro Comando Guerre (con Altre Guerre nel Mondo), Alt più Shift più B per il bollettino rapido guerre, Control più Shift più W per il livello di telecronaca guerra (Principali, Estesi, Dettagliati, Spento), Alt più M per Esploratore Geografico rapido, "
        "Control più Shift più 1..0 e Control più Shift più V, Y, E, O per aprire al volo le finestre dell'HUD (con Alt più R libero per Fede), "
        "Alt più Shift più C oppure NVDA più Shift più C per leggere la provincia sotto il centro mappa, "
        "Alt più Su e Alt più Giù per scorrere gli elenchi, Alt più I per Menu Interazioni in scheda personaggio oppure riepilogo sovrano o HUD (NVDA più Shift più I legge sempre il riepilogo), "
        "Alt più N per scorciatoie finestra, Alt più H oppure NVDA più Shift più H oppure Alt più Shift più F1 per il Catalogo Comandi, "
        "Backspace per tornare alle categorie nella guida comandi, "
        "Alt più Shift più H oppure Alt più Shift più F2 per l'Aiuto Contestuale della finestra attiva, "
        "Shift più F2 in gioco per aprire Corte Reale, "
        "NVDA più Shift più P oppure Alt più Shift più P per spostare il cursore fuori area, "
        "Alt più Shift più L per alternare il livello di log runtime tra Leggero e Debug completo, "
        "Control più S per il salvataggio rapido manuale, "
        "Alt più Shift più S oppure NVDA più Alt più Shift più S per le Impostazioni persistenti, "
        "Control più Invio o Control più Shift più Invio (anche da tastierino) per cliccare al centro mappa."
    )


def format_global_help_structured(
    categories: tuple[HelpCategory, ...] | None = None,
    addon_version: str = "",
) -> str:
    """Return CRLF-formatted full catalog text without ASCII diagrams or arrow tokens."""
    cats = categories if categories is not None else build_global_help_categories()
    header = t("help.catalog_header", version=addon_version).strip()
    out: list[str] = [header, ""]
    for cat in cats:
        cmd_word = t("help.cmd_singular" if len(cat.entries) == 1 else "help.cmd_plural")
        out.append(f"{cat.title} ({len(cat.entries)} {cmd_word}):")
        for entry in cat.entries:
            out.append(f"- {entry.keys}: {entry.description}")
        out.append("")
    return "\r\n".join(out).rstrip()


_WINDOW_FAMILY_TIPS: dict[str, tuple[tuple[str, str], ...]] = {
    "character_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Sintesi/Tratti/Opinione verso di te, Schede (Famiglia/Relazioni/Corte/Sudditi), Guerre e Conflitti in Corso (se presenti), Diplomazia e Alleanze, Legami Chiave (sovrano ed eredi), Vassalli e Sottoposti, Famiglia/Corte/Relazioni, Territori e Confini e Azioni Finestra."),
        ("Control più Alt più 1..9 e 0", "Salta direttamente alla zona desiderata della scheda personaggio (0 per la zona 10), lasciando liberi Control più 1..4 per le schede native di CK3."),
        ("Control più 1..4", "Cambia direttamente scheda tra Famiglia (1), Relazioni (2), Corte (3) e Sudditi o Vassalli (4)."),
        ("Control più Frecce sui personaggi", "Salta tra i ritratti con Control più Giù/Su oppure apri il dettaglio di uno specifico personaggio con Control più Destra."),
        ("Alt più I", "Apre il Menu Interazioni del personaggio da qualsiasi zona o vista dettaglio della scheda (NVDA più Shift più I continua a leggere il riepilogo)."),
        ("NVDA più D su stemmi Casata/Titoli e Shift più Invio su un ritratto", "NVDA più D legge i dettagli di casata o titolo compresa la composizione araldica dello stemma; Shift più Invio apre le interazioni diplomatiche sul personaggio."),
        ("Territori e Confini", "I confini vengono caricati automaticamente in silenzio poco dopo l'apertura della scheda. Premi Invio su Carica o Aggiorna confini e territori per forzare l'aggiornamento e Freccia Giù nella stessa zona per scorrere i confini. Su un confine, Invio cerca la contea e Shift più Invio cerca il titolo del vicino in Trova Titolo. Nella zona Guerre e Conflitti in Corso (visibile solo se ci sono guerre attive), premi Invio su una guerra per aprire Panoramica Guerra."),
    ),
    "my_realm_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Schede (Dominio, Vassalli, Successione), Sintesi Reame e Leggi, Dominio e Contee, Vassalli e Tributari, Successione ed Eredi, Compagnia Mercantile, Ricerca e Filtri e Azioni Finestra."),
        ("Control più 1..4 o Invio su Schede", "Cambia scheda tra Dominio, Vassalli, Leggi e Successione; la lista si aggiorna subito per la scheda attiva."),
        ("Control più Frecce su contee e vassalli", "Salta tra contee o vassalli con Control più Giù/Su oppure isolane le voci con Control più Destra."),
        ("Shift più Invio su un titolo", "Apre i dettagli titolo o permette di saltare con la camera alla provincia."),
    ),
    "military_view": (
        ("Alt più Shift più T", "Apre la Vista Tattica live con soldati, marce, rifornimenti, assedi e battaglie."),
        ("Alt più Freccia Destra / Sinistra e Alt più 1..4", "Passa tra Contenuto e Schede per attivare Armate, Uomini d'Arme, Mercenari o Ordini Sacri (anche con Alt più 1..4)."),
    ),
    "military_window": (
        ("Alt più Shift più T", "Apre la Vista Tattica live con soldati, marce, rifornimenti, assedi e battaglie."),
        ("Alt più Freccia Destra / Sinistra e Invio su Schede", "Passa tra Contenuto e Schede per attivare Armate, Uomini d'Arme, Mercenari o Ordini Sacri (anche con Control più 1..3)."),
    ),
    "army_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra sintesi e ordini armata, reggimenti/truppe e comandante con tratti."),
        ("Alt più Shift più T oppure NVDA più Shift più R", "Individua la posizione su schermo dell'armata o usa il Radar Mappa per ordinare la marcia sulle province."),
        ("NVDA più D su ogni pulsante", "Legge lo stato di movimento, rifornimenti, ritirata o imbarco dell'armata."),
    ),
    "war_overview_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra punteggio di guerra (spaccato Obiettivi, Battaglie, Occupazioni e Prigionieri), schede esito e partecipanti o alleati."),
        ("Alt più Shift più T, Alt più Shift più B e Control più Shift più W", "Apre il Centro Comando Guerre (T), legge il bollettino rapido di tutte le guerre (B) oppure cicla il livello della telecronaca di guerra tra Principali, Estesi, Dettagliati e Spento (W)."),
        ("NVDA più W", "Legge il punteggio di guerra completo, obiettivi occupati e contributi."),
    ),
    "council_window": (
        ("Consiglieri e Frecce Su / Giù", "Scorre i seggi del consiglio in modo uniforme (una riga per consigliere, Coniuge incluso) con ruolo, nome, abilità, opinione e incarico attivo."),
        ("Control più Frecce sul consigliere", "Salta tra i consiglieri con Control più Giù/Su; premi Control più Destra per aprire il dettaglio con incarichi impartibili, sostituzione e scheda personaggio, oppure Control più Sinistra per tornare alla lista."),
        ("Incarichi di Coniuge, Visir e Kurultai", "Nel dettaglio del Coniuge (o Visir/Kurultai), premi Invio sulla voce Cambia incarico per espandere sul posto gli incarichi disponibili e sceglierli nella stessa vista."),
        ("Alt più Freccia Destra / Sinistra", "Passa tra la lista Consiglieri, le Schede (se sei vassallo) e Azioni Finestra (Chiudi o Indietro)."),
        ("Alt più Shift più 1, 2 e 3", "Esegue direttamente l'azione primaria (1), secondaria (2) oppure annuncia le azioni disponibili (3) sul consigliere selezionato."),
        ("Invio su un incarico e poi NVDA più Shift più R", "Seleziona l'incarico del consigliere e scegli la provincia obiettivo su mappa."),
    ),
    "trade_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Schede Commercio (Rotte commerciali, Esperienza, Mercanti clienti), Panoramica con guida sulla scheda attiva e contenuto dedicato."),
        ("Frecce Su / Giù e Invio", "Scorre rotte, partecipazioni o mercanti clienti; in Rotte commerciali trovi anche Automatizza rotte di distribuzione (quando attiva blocca creazione e modifica manuale) e su ogni mercante trovi subito Modifica contratto, Patente mercantile e Commissiona rotta."),
        ("NVDA più Shift più G", "Cerca rapidamente un bene, mercato o mercante nell'elenco corrente."),
    ),
    "trade_market_window": (
        ("Alt più Freccia Destra / Sinistra", "Parti da Sintesi Mercato e Dazi, poi esplora Carenze (da importare), Eccedenze (da esportare) e Merci in Pareggio."),
        ("NVDA più Shift più G", "Filtra istantaneamente beni, domanda, offerta e prezzi del mercato."),
    ),
    "trade_route_planner_window": (
        ("Alt più Freccia Destra / Sinistra", "Segui i due passi: Passo 1 (Stato Rotta, Mercati e Conferma) e Passo 2 (Merci da Caricare), oltre a Schede e Azioni Finestra."),
        ("NVDA più Shift più R", "Apre il Radar Mappa per aggiungere o rimuovere mercati lungo la rotta."),
        ("Shift più Invio su una merce caricata", "Rimuove o gestisce la merce selezionata; usa Svuota merci o Svuota mercati per azzerare."),
    ),
    "trade_market_interaction_window": (
        ("Alt più Freccia Destra / Sinistra", "Parti da Stato e Prossimo Passo, poi procedi in ordine tra Passo 1 (Mercato), Passo 2 (Merci Disponibili) e Passo 3 (Opzioni e Conferma); le merci non disponibili e le schede mercato sono in fondo."),
        ("Frecce Su / Giù e Invio", "Seleziona mercato, merce disponibile, livello pedaggio o pulsante di conferma finale."),
    ),
    "window_trade_good": (
        ("Alt più Freccia Destra / Sinistra e Frecce Su / Giù", "Legge il dettaglio del bene selezionato, alterna la modalità commercio o produzione potenziale e sceglie altri beni della stessa categoria."),
    ),
    "barter_window": (
        ("Frecce Su / Giù e Invio", "Legge missione, tempo rimanente, avanzamento percentuale e beni richiesti; apre la finestra Armata o Insediamento."),
    ),
    "trade_market_tolls_subwindow": (
        ("Frecce Su / Giù e Invio", "Usa Livello pedaggio precedente o successivo per regolare i dazi, verifica gli effetti stimati e scegli Cambia o Annulla."),
    ),
    "trade_market_traders_subwindow": (
        ("Alt più Freccia Destra / Sinistra e Frecce Su / Giù", "Ordina i compratori o venditori del mercato per competitività o volume e ispeziona ciascun mercante."),
    ),
    "trade_market_trade_posts_subwindow": (
        ("Frecce Su / Giù e Invio", "Scorre i distretti avamposto commerciali e apre direttamente il possedimento corrispondente."),
    ),
    "trade_market_profit_routes_subwindow": (
        ("Frecce Su / Giù e Invio", "Esplora le rotte di profitto attive che attraversano il mercato corrente."),
    ),
    "trade_market_distribution_routes_subwindow": (
        ("Frecce Su / Giù e Invio", "Esplora le rotte di distribuzione collegate al mercato corrente."),
    ),
    "window_trade_route_planner_needs": (
        ("Frecce Su / Giù e Invio", "Usa Mercato precedente o successivo sulla rotta per sfogliare i fabbisogni per contea e filtrare i soli tuoi possedimenti."),
    ),
    "trader_character_list_window": (
        ("Frecce Su / Giù e Invio", "Seleziona il mercante o compagno adatto da assegnare alla rotta commerciale."),
    ),
    "trader_planner_character_list_window": (
        ("Frecce Su / Giù e Invio", "Usa filtri, ordinamento e Frecce Su / Giù per assegnare un mercante alla rotta in pianificazione."),
    ),
    "competitors_leaderboard_window": (
        ("Frecce Su / Giù e Invio", "Esplora la classifica dei concorrenti commerciali, mercati condivisi e competitività."),
    ),
    "court_window": (
        ("Control più Frecce su cortigiani e prigionieri", "Salta tra i personaggi con Control più Giù/Su; premi Control più Destra su un cortigiano per isolare in una vista unica ritratto, casata, tratti e fede (Control più Sinistra o Escape per tornare)."),
        ("Alt più Freccia Destra / Sinistra e Alt più 1..3", "Passa a Schede (Posizioni di Corte, Cortigiani, Prigionieri) oppure usa Alt più 1..3 per cambiare scheda al volo."),
    ),
    "royal_court_window": (
        ("Alt più Freccia Destra / Sinistra e Invio su Camere", "Passa tra evento di corte attivo, sala del trono, comodità e grandiosità, ispirazioni, manufatti e camere (anche Control più 1..3), ignorando la scena 3D."),
        ("Frecce Su / Giù e Invio", "Seleziona il livello delle comodità di corte, gestisci i manufatti o rispondi alle petizioni."),
    ),
    "intrigue_window": (
        ("Control più Frecce su complotti e segreti", "Salta rapidamente tra complotti, segreti o ganci con Control più Giù/Su e isolane le opzioni con Control più Destra."),
        ("Alt più Freccia Destra / Sinistra", "Passa tra complotti attivi, segreti scoperti e ganci disponibili."),
        ("Contratti accettati non-complotto", "Gli incarichi da avventuriero o governatore che non avviano un complotto si consultano dalla barra HUD con Alt più O o NVDA più Shift più O."),
    ),
    "factions_window": (
        ("Control più Frecce sulle fazioni", "Salta tra fazioni con Control più Giù/Su o isolane i dettagli con Control più Destra."),
        ("Alt più Freccia Destra / Sinistra", "Passa tra fazioni contro di te, fazioni a cui puoi unirti e soglie militari."),
    ),
    "decisions_view": (
        ("Invio su una decisione", "Apre il dettaglio della decisione con requisiti e costi."),
        ("NVDA più W", "Legge integralmente gli effetti e i prerequisiti mancanti."),
    ),
    "decisiondetail_view": (
        ("NVDA più W", "Legge testo narrativo, requisiti dettagliati ed effetti della decisione."),
    ),
    "holding_view": (
        ("Alt più Freccia Destra / Sinistra", "Esplora contea, distretti (con indicazione Urbano o Rurale), costruzioni disponibili e possedimenti della contea."),
        ("Invio su un distretto o slot vuoto", "Apre il pannello di gestione distretto con edifici esistenti e pulsante Slot vuoto: costruisci nuovo edificio."),
        ("Diviso sul tastierino o NVDA più D sugli edifici e sul Controllo contea", "Legge costi, tempi, requisiti di costruzione e variazione mensile del controllo."),
        ("Virgola in CK3", "Apre la Coda Costruzioni autonoma con avanzamento attivo, coda e riserve."),
    ),
    "holding_district_view": (
        ("Invio su Slot vuoto: costruisci nuovo edificio", "Passa direttamente alla lista degli edifici disponibili da costruire in questo distretto."),
        ("Nella lista candidati, Frecce Su / Giù e Invio", "Seleziona l'edificio o il distretto desiderato (con indicazione Urbano o Rurale nella scelta nuovo distretto); poi Alt più Freccia Destra raggiunge dettagli e Avvia costruzione."),
        ("Alt più Freccia Destra / Sinistra", "Sposta tra Edificio Selezionato e Costruzione, Traccia Livelli e Dettagli, Lista Candidati e Azioni Pannello Distretto (Indietro / Chiudi)."),
    ),
    "build_queue_window": (
        ("Alt più Freccia Destra / Sinistra e Frecce Su / Giù", "Esplora Costruzioni Attive, Coda Costruzioni, Riserve Oro per Costruzioni (soglie Nessuna, 100, 250, 500) e Azioni Finestra."),
        ("Invio su una voce in lista oppure su Annulla / Rimuovi", "Sulle voci edificio legge o seleziona la costruzione nel possedimento; i pulsanti dedicati annullano la costruzione attiva o rimuovono dalla coda."),
    ),
    "find_title_view": (
        ("Digita il nome e premi Invio", "Filtra titoli e province; poi Invio su un risultato apre la schermata del titolo."),
        ("Shift più Invio su un risultato", "Centra la mappa su quel territorio senza aprire il titolo (utile per marciare con le armate)."),
    ),
    "character_finder_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra risultati dei personaggi e pannello di ricerca, filtri e ordinamento."),
        ("NVDA più Shift più G", "Salta rapidamente ai filtri di tratti, abilità o ai risultati della ricerca."),
    ),
    "ruler_designer": (
        ("Alt più Freccia Destra / Sinistra", "Scorre tra Identità/Cultura/Fede (incluso Nome del sovrano), Abilità e Tratti, Aspetto e DNA e Conferma/Salva/Carica; nei sottopannelli Fede, Cultura o Tratti apre subito la selezione in cima."),
        ("Frecce Su / Giù sui pulsanti Abilità e Famiglia", "Ogni abilità e conteggio figli espone pulsanti espliciti Riduci e Aumenta con nome e punteggio reali."),
        ("Invio su Modifica Aspetto o Personalizza Dinastia/Titolo", "Apre Personalizza Aspetto e DNA oppure Editor Stemma Dinastia o Titolo; nell'Editor Stemma colori, motivi, layout e simboli araldici sono tradotti in italiano."),
        ("Attiva modifica dettagli nell'Editor Stemma", "Apre i livelli emblema: premi Invio per modificare posizione, scala e rotazione in gradi o Maiusc più Invio per rimuovere un livello; il riordino dei livelli in CK3 usa solo il trascinamento grafico."),
        ("Frecce Sinistra / Destra sugli slider Età e Peso", "Legge e regola Età, Peso corporeo e slider morfologici con valore numerico reale anziché percentuale."),
    ),
    "dynasty_customization_window": (
        ("Alt più Freccia Destra / Sinistra", "Scorre tra Identità Dinastica/Azioni Rapide (con anteprima araldica dal vivo), Schede e Strumenti Stemma, Galleria Modelli/Simboli/Dettagli e Conferma."),
        ("Genera Casualmente e Galleria", "Premendo Genera Casualmente o Ripristina viene letta la composizione araldica (motivo, colori ed emblemi); colori, disposizioni e simboli hanno nomi italiani."),
    ),
    "dynasty_house_customization_window": (
        ("Alt più Freccia Destra / Sinistra", "Scorre tra Identità Casata/Azioni Rapide (con anteprima araldica dal vivo), Schede e Strumenti Stemma, Galleria Modelli/Simboli/Dettagli e Conferma."),
        ("Genera Casualmente e Galleria", "Premendo Genera Casualmente o Ripristina viene letta la composizione araldica (motivo, colori ed emblemi); sui livelli dettaglio usa Invio per modificare o Maiusc più Invio per rimuovere."),
    ),
    "title_customization_window": (
        ("Alt più Freccia Destra / Sinistra", "Scorre tra Identità Titolo/Colori (con anteprima araldica dal vivo), Schede e Strumenti Stemma, Galleria Modelli/Simboli/Dettagli e Conferma."),
        ("Genera Casualmente e Galleria", "Premendo Genera Casualmente o Ripristina viene letta la composizione araldica (motivo, colori ed emblemi); sui livelli dettaglio usa Invio per modificare o Maiusc più Invio per rimuovere."),
    ),
    "save_ruler_window": (
        ("Frecce Su / Giù e Invio", "Inserisci il nome del salvataggio sovrano, controlla eventuali sovrascritture e conferma con Salva."),
    ),
    "load_ruler_window": (
        ("Frecce Su / Giù e Invio", "Scegli un sovrano salvato dall'elenco (il gioco mostra il nome del file salvato e i punti personalizzazione) e premi Invio per aprirne i dettagli."),
        ("Alt più Freccia Destra", "Passa ai dettagli del sovrano selezionato e alle opzioni di caricamento o eliminazione; premi Indietro o Escape per chiudere."),
    ),
    "lobbyview": (
        ("V oppure Alt più Shift più M", "Cerca direttamente un titolo sulla mappa oppure naviga l'Atlante ad Albero."),
        ("Control più Invio", "Seleziona il sovrano attualmente al centro della mappa."),
    ),
    "jomini_settings_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Schede Impostazioni, Opzioni e Salva o Scarta Modifiche."),
        ("Frecce Sinistra / Destra e Pagina Su / Giù sui cursori", "Regola i valori dei cursori; Invio su un menu a tendina apre l'elenco delle scelte."),
        ("Escape", "Esegue Salva e Chiudi nelle Impostazioni; usa Scarta Modifiche se vuoi annullare."),
    ),
    "settings": (
        ("Frecce Sinistra / Destra e Pagina Su / Giù sui cursori", "Regola i valori dei cursori; Invio su un menu a tendina apre l'elenco delle scelte."),
    ),
    "game_rules": (
        ("Frecce Destra / Sinistra oppure Invio / Shift più Invio", "Scorre i valori disponibili della regola selezionata e verifica subito eventuali avvisi sugli Obiettivi."),
        ("Alt più Freccia Destra / Sinistra", "Passa tra Regole di Gioco, stato Ironman e Obiettivi, Preset/Categorie e Conferma o Ripristino."),
        ("NVDA più D su una regola", "Legge la descrizione completa dell'opzione attualmente impostata."),
    ),
    "game_rules_window": (
        ("Frecce Destra / Sinistra oppure Invio / Shift più Invio", "Scorre i valori disponibili della regola selezionata e verifica subito eventuali avvisi sugli Obiettivi."),
        ("NVDA più D su una regola", "Legge la descrizione completa dell'opzione attualmente impostata."),
    ),
    "game_rules_preset": (
        ("Invio sul campo testo", "Scrivi il nome del preset e conferma; oppure seleziona un preset salvato dall'elenco per sovrascriverlo o eliminarlo."),
    ),
    "window_message_settings": (
        ("Frecce Su / Giù e Invio", "Ogni tipo di messaggio offre un menu Aspetto (Feed, Toast, Popup, Mai) e la casella Pausa automatica."),
        ("Alt più Freccia Destra / Sinistra", "Passa tra Schede Messaggi, Ricerca e Messaggio Personalizzato, Elenco Messaggi e Applica/Ripristina."),
    ),
    "custom_message_window": (
        ("Invio sui campi testo", "Inserisci titolo e descrizione del messaggio personalizzato, imposta la data e scegli Invia."),
    ),
    "basic_confirmation_popup": (
        ("Frecce Su / Giù e Invio", "La prima voce legge il testo di conferma con i dettagli; poi scegli Conferma o Annulla."),
    ),
    "character_lifestyle_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra i percorsi disponibili, gli alberi dei tratti/perk e la scelta del focus."),
        ("NVDA più D sui perk", "Legge bonus, costo e prerequisiti oppure conferma se il perk è già sbloccato."),
    ),
    "character_focus_window": (
        ("Frecce Su / Giù e Invio", "Scorre e imposta il focus educativo del sovrano minorenne."),
    ),
    "dynasty_house_view": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra scheda della Casata, membri, capo casata e Retaggi Dinastici."),
        ("NVDA più D su stemma della casata", "Legge la composizione araldica completa dello stemma e i dettagli dell'elemento."),
    ),
    "faith_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora dogmi, dottrine, luoghi sacri e azioni di conversione o riforma."),
    ),
    "culture_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora pilastri, tradizioni culturali, epoche e innovazioni."),
    ),
    "inventory_view": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra slot di equipaggiamento personale, manufatti posseduti e dettagli."),
    ),
    "activity_list": (
        ("Frecce Su / Giù e Invio", "Scegli un'attività da ospitare o a cui partecipare; poi usa il Navigatore Rapido per impostare sede e invitati."),
    ),
    "title_view_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Sintesi e Azioni Titolo (Crea, Usurpa, Leggi, Storia, Pretendenti), Gerarchia De Iure e Baronie, Detentore e Linea di Successione e Azioni Finestra."),
        ("NVDA più D su stemma e Shift più Invio su ritratti", "NVDA più D legge lo stemma araldico e i dettagli; Shift più Invio apre le interazioni sul detentore o erede."),
    ),
    "lineage_window": (
        ("Frecce Su / Giù", "Scorre i sovrani precedenti della linea dinastica."),
    ),
    "travel_planner_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora tappe, pericoli, opzioni di viaggio e scelta capitano della carovana."),
    ),
    "diarchy_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Diarchia/Mandati, Diarchi Disponibili, Schede, Ricerca e Filtri e Azioni Finestra."),
    ),
    "window_manage_tax_slots": (
        ("Alt più Freccia Destra / Sinistra", "Gestisci esattorie, decreti fiscali e assegnazione dei vassalli."),
    ),
    "hud_ruler_objective": (
        ("Frecce Su / Giù e Invio", "Legge progresso e suggerimenti dell'Obiettivo del Sovrano; Escape o Chiudi per tornare alla mappa."),
    ),
    "domicile_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra edifici del domicilio, costruzione, seguaci e patroni e segnalibri laterali."),
    ),
    "task_contract": (
        ("Alt più Freccia Destra / Sinistra", "Esplora dettagli del contratto, esiti di successo o fallimento e pulsante di accettazione."),
    ),
    "government_administration_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra temi, esami di merito, famiglie potenti e schede di amministrazione."),
    ),
    "window_treasury_budget_change": (
        ("Frecce Su / Giù e Invio", "Usa Riduci o Aumenta bilancio per ciascuna voce di tesoreria e poi conferma le modifiche."),
    ),
    "assembly_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora proposte in assemblea, votazioni e fazioni o membri partecipanti."),
    ),
    "government_republic_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora cariche della repubblica, leggi e famiglie o catalizzatori."),
    ),
    "window_pam_christian_church": (
        ("Alt più Freccia Destra / Sinistra", "Esplora stato della Chiesa, scismi, riforme e partecipanti."),
    ),
    "window_gdp_guelph_ghibelline": (
        ("Alt più Freccia Destra / Sinistra", "Esplora fazioni Guelfi e Ghibellini, fasi dello scontro e catalizzatori."),
    ),
    "window_situation": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra fase attuale e decisioni, catalizzatori e partecipanti della situazione."),
    ),
    "great_project": (
        ("Alt più Freccia Destra / Sinistra", "Esplora avanzamento del Grande Progetto, contributi e requisiti."),
    ),
    "epidemics_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora epidemie attive, misure di isolamento e filtri."),
    ),
    "map_radar_panel": (
        ("Frecce Su / Giù e Invio", "Scorre segnali tattici, punti di interesse e province visibili; Invio seleziona, Shift più Invio invia azione destra."),
        ("Alt più Freccia Destra / Sinistra", "Passa tra segnali tattici, punti di interesse commerciali/DLC e province visibili."),
    ),
    "JominiServerBrowser": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Filtri e Ordinamento Server, Elenco Server Pubblici e Connessione Diretta tramite ID Server."),
    ),
    "JominiMultiplayerSetupWindow": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Configurazione Server Host (visibilità, nome, password mascherata, Hotjoin) e Conferma e Azioni."),
    ),
    "JominiMultiplayerView": (
        ("Alt più Freccia Destra / Sinistra", "Consulta versione/checksum e torna al menu principale."),
    ),
    "JominiJoinServerDialog": (
        ("Invio sul campo password", "Digita la password del server (mascherata vocalmente) e conferma l'ingresso; Escape annulla."),
    ),
    "JominiMultiplayerEndPreparationConfirmation": (
        ("Frecce Su / Giù e Invio", "Legge il riepilogo e conferma l'avvio immediato della partita multigiocatore oppure annulla."),
    ),
    "login_window": (
        ("Alt più Freccia Destra / Sinistra", "Inserisci email e password account Paradox (mascherata vocalmente) oppure chiudi la finestra."),
    ),
    "chat_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra schede chat, messaggi recenti e casella Scrivi Messaggio."),
    ),
    "social_chat_notification_window": (
        ("Frecce Su / Giù e Invio", "Legge le notifiche chat multigiocatore e apre la conversazione."),
    ),
    "JominiMusicPlayerView": (
        ("Frecce Su / Giù e Invio", "Controlla riproduzione, volume e brani della colonna sonora di CK3."),
    ),
    "JominiCreditsWindow": (
        ("Escape", "Scorre o chiude la finestra dei crediti."),
    ),
    "JominiFrontEndCreditsView": (
        ("Escape", "Scorre o chiude la vista crediti dal menu principale."),
    ),
    "mainmenu_panel_bottom": (
        ("Frecce Su / Giù e Invio", "Scegli Continua, Nuova Partita, Carica Partita, Multigiocatore, Impostazioni o Esci."),
    ),
    "frontend_bookmarks": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra epoche e segnalibri, personaggi consigliati, avvio/regole/Ironman e barra DLC."),
        ("Control più Invio sulla scelta personaggio", "Con Pick Any Character o Scegli qualsiasi personaggio apri la mappa della lobby."),
    ),
    "save_game_window": (
        ("Frecce Su / Giù e Invio", "Inserisci il Nome salvataggio, conferma con Salva Partita, imposta Salva su Cloud o annulla."),
        ("Alt più Freccia Destra", "Passa ai Salvataggi Precedenti (Invio per sovrascrivere) e alle Opzioni (mostra salvataggi non validi)."),
    ),
    "load_game_window": (
        ("Frecce Su / Giù e Invio", "Scorri l'Elenco Salvataggi e premi Invio su una partita per selezionarla."),
        ("Alt più Freccia Destra e NVDA più D", "Apri Dettagli e Azioni Salvataggio Selezionato per leggere i metadati e premere Carica Partita; NVDA più D legge la scheda completa da qualsiasi zona. Elimina tutti i salvataggi è isolato nell'ultima zona."),
    ),
    "mainmenu_load": (
        ("Frecce Su / Giù e Invio", "Scorri l'Elenco Salvataggi dal menu principale e premi Invio per selezionare la partita."),
        ("Alt più Freccia Destra e NVDA più D", "Passa a Dettagli e Azioni Salvataggio Selezionato per Carica Partita o Elimina questo salvataggio; NVDA più D legge l'anteprima completa. Elimina tutti i salvataggi è isolato in fondo."),
    ),
    "ingame_load_ingame": (
        ("Frecce Su / Giù e Invio", "Scorri l'Elenco Salvataggi e premi Invio per selezionare la partita da caricare in sessione."),
        ("Alt più Freccia Destra e NVDA più D", "Passa a Dettagli e Azioni Salvataggio Selezionato per Carica Partita; NVDA più D legge l'anteprima completa; Escape chiude la finestra."),
    ),
    "ingame_pausemenu": (
        ("Frecce Su / Giù e Invio", "Riprendi la partita, salva, carica, apri Impostazioni/Regole o esci al menu."),
    ),
    "ingame_resign_confirmation": (
        ("Frecce Su / Giù e Invio", "Conferma l'uscita al menu o al desktop oppure torna alla partita con Annulla."),
    ),
    "achievements_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra riepilogo, filtri/stato obiettivi e elenco degli Achievement."),
    ),
    "achievement_popup_window": (
        ("Escape", "Chiude l'avviso dell'obiettivo appena sbloccato."),
    ),
    "dlc_info": (
        ("Alt più Freccia Destra / Sinistra", "Legge lo stato e i dettagli del contenuto aggiuntivo selezionato."),
    ),
    "dlc_list_overlay": (
        ("Frecce Su / Giù", "Scorre i DLC installati o disponibili; Escape chiude l'elenco."),
    ),
    "encyclopedia": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra voci enciclopediche, categorie e barra di ricerca o cronologia."),
        ("Invio sul campo ricerca", "Digita il termine di ricerca (es. feudale, reclamo, cultura) e conferma."),
    ),
    "jomini_encyclopedia": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra voci enciclopediche, categorie e barra di ricerca o cronologia."),
        ("Invio sul campo ricerca", "Digita il termine da cercare e leggi le voci trovate nella prima zona."),
    ),
    "action_items": (
        ("Frecce Su / Giù e Invio", "Scorre i suggerimenti correnti della situazione; usa Invio per aprire o Shift più Invio per gestire."),
    ),
    "character_event": (
        ("Testo evento e Frecce Su / Giù", "La prima voce in Testo e Opzioni Evento legge l'intero racconto; scendendo trovi le opzioni con effetti, rischi e requisiti sulla stessa riga."),
        ("Alt più Freccia Destra / Sinistra e NVDA più D", "Passa alla zona Personaggi Coinvolti per ritratti e stemmi, oppure premi NVDA più D su un'opzione per leggere tutti i dettagli completi."),
    ),
    "letter_event": (
        ("NVDA più W oppure Alt più Shift più W", "Legge il testo completo della lettera ricevuta."),
        ("Frecce Su / Giù e Invio", "Esplora mittente, opzioni di risposta e conferma la scelta."),
    ),
    "fullscreen_event": (
        ("NVDA più W e Frecce Su / Giù", "Legge la narrazione dell'evento a schermo intero e sceglie una delle opzioni."),
    ),
    "big_event_window": (
        ("NVDA più W e Frecce Su / Giù", "Legge il grande evento storico o dinastico e sceglie la risposta con Invio."),
    ),
    "anonymous_letter_event": (
        ("NVDA più W e Frecce Su / Giù", "Legge la lettera anonima completa e valuta gli effetti delle opzioni con NVDA più D."),
    ),
    "duel_event": (
        ("Frecce Su / Giù e NVDA più D", "Confronta le mosse di duello, rischi e probabilità prima di confermare con Invio."),
    ),
    "activity_event": (
        ("NVDA più W e Frecce Su / Giù", "Legge l'evento dell'attività in corso e sceglie una risposta con Invio."),
    ),
    "scheme_preparations_event": (
        ("Frecce Su / Giù e NVDA più D", "Valuta preparativi, agenti ed esiti del complotto prima di avviare o rinunciare."),
    ),
    "scheme_successful_event": (
        ("NVDA più W e Invio", "Legge l'esito favorevole del complotto e conferma la conclusione."),
    ),
    "scheme_failed_event": (
        ("NVDA più W e Invio", "Legge l'esito del complotto fallito e conferma le conseguenze."),
    ),
    "scheme_conclusion_event_no_header": (
        ("NVDA più W e Invio", "Legge il riepilogo conclusivo del complotto e sceglie come procedere."),
    ),
    "visit_settlement_window": (
        ("NVDA più W e Frecce Su / Giù", "Legge il contesto della visita nell'insediamento ed esplora le opzioni disponibili."),
    ),
    "character_interaction_menu_window": (
        ("Frecce Su / Giù e Invio", "Scorre le azioni diplomatiche, di famiglia o ostili verso il personaggio; controlla la zona Altro per scelte estese."),
        ("Alt più Freccia Destra su Filtri Burattino", "Se hai un burattino attivo (come il vescovo), passa alla zona Filtri Burattino per agire come il tuo burattino contro questo personaggio."),
    ),
    "character_interaction_confirmation_window": (
        ("Procedura a passi e Alt più Freccia Destra", "Scegli prima il bersaglio in Passo 1 (se presente), poi passa ad Accettazione, Opzioni e Invio; quando la proposta è pronta l'invio sale subito in testa."),
        ("NVDA più D sul pulsante finale", "Legge il dettaglio completo di accettazione, motivazioni e costi prima di inviare."),
    ),
    "declare_war_window": (
        ("Alt più Freccia Destra / Sinistra", "Scegli prima un Casus Belli e l'eventuale obiettivo, poi controlla alleati e costi e attiva Dichiara Guerra."),
    ),
    "grant_titles_interaction_window": (
        ("Frecce Su / Giù e Alt più Freccia Destra", "Seleziona uno o più titoli da concedere dall'elenco e poi attiva Concedi Titoli."),
    ),
    "revoke_titles_interaction_window": (
        ("Frecce Su / Giù e Alt più Freccia Destra", "Scegli i titoli da revocare, verifica resistenza o tirannia nel tooltip e conferma."),
    ),
    "modify_vassal_contract_interaction_window": (
        ("Frecce Su / Giù e Alt più Freccia Destra", "Modifica obblighi feudali, tasse e privilegi nel contratto del vassallo e conferma."),
    ),
    "blackmail_interaction_window": (
        ("Frecce Su / Giù e NVDA più D", "Scegli il segreto da usare per il ricatto, verifica l'accettazione e invia."),
    ),
    "call_ally_interaction_window": (
        ("Alt più Freccia Destra / Sinistra", "Scegli la guerra per cui chiamare l'alleato, verifica il costo in prestigio e invia."),
    ),
    "concubine_interaction_window": (
        ("Alt più Freccia Destra / Sinistra", "Seleziona la candidata o il candidato e conferma la proposta."),
    ),
    "transfer_vassal_interaction_window": (
        ("Alt più Freccia Destra / Sinistra", "Scegli il vassallo da trasferire al destinatario selezionato e conferma."),
    ),
    "interfere_in_war_interaction_window": (
        ("Alt più Freccia Destra / Sinistra", "Valuta la fazione da sostenere o l'offerta di pace e invia la proposta."),
    ),
    "court_task_interaction_window": (
        ("Frecce Su / Giù e Invio", "Scegli il bersaglio o la contea per l'incarico di corte e conferma."),
    ),
    "council_task_interaction_window": (
        ("Frecce Su / Giù e Invio", "Seleziona la provincia o contea su cui assegnare l'incarico del consigliere."),
    ),
    "create_claimant_faction_against_interaction_window": (
        ("Alt più Freccia Destra / Sinistra", "Scegli il pretendente e il titolo per creare la fazione e poi conferma."),
    ),
    "create_ceremonial_claimant_faction_against_interaction_window": (
        ("Alt più Freccia Destra / Sinistra", "Scegli il pretendente cerimoniale e il titolo bersaglio in Passo 1, poi conferma nel Passo 2."),
    ),
    "window_puppet_selection": (
        ("Frecce Su / Giù e Invio", "Scegli direttamente il candidato burattino dall'elenco o usa Ricerca e Filtri per restringere i risultati."),
    ),
    "call_ally_interaction_notification_window": (
        ("Frecce Su / Giù e NVDA più D", "Legge la richiesta di aiuto in guerra e sceglie Accetta o Rifiuta."),
    ),
    "marriage_interaction_notification_window": (
        ("Frecce Su / Giù e NVDA più D", "Legge l'offerta matrimoniale ricevuta e sceglie Accetta o Rifiuta."),
    ),
    "character_interaction_notification_window": (
        ("Frecce Su / Giù e NVDA più D", "Legge la risposta o notifica diplomatica ricevuta e conferma."),
    ),
    "interfere_in_war_interaction_notification_window": (
        ("Frecce Su / Giù e NVDA più D", "Legge la richiesta di intervento in guerra e sceglie la risposta."),
    ),
    "army_reorganization_window": (
        ("Alt più Freccia Destra / Sinistra", "Sposta reggimenti tra armata sinistra e armata destra e conferma o sciogli le unità nella zona dedicata."),
    ),
    "army_automation_options_view": (
        ("Frecce Su / Giù e Invio", "Scegli la modalità automatica, limitata o manuale per ogni categoria militare (Comandanti, Razzia, Baratto, Assoldamento)."),
    ),
    "attach_to_army_window": (
        ("Frecce Su / Giù e Invio", "Scegli l'armata alleata a cui agganciare o sganciare le tue forze."),
    ),
    "select_commander_window": (
        ("Frecce Su / Giù e Invio", "Confronta abilità Marziale e tratti dei comandanti disponibili e assegna."),
    ),
    "war_declared_overview": (
        ("NVDA più W e Frecce Su / Giù", "Legge obiettivi della guerra appena dichiarata, schieramenti e forze in campo."),
    ),
    "war_results": (
        ("NVDA più W e Invio", "Legge il risultato finale della guerra, titoli ceduti o guadagnati e prigionieri."),
    ),
    "siege_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra stato avanzamento dell'assedio o assalto e guarnigione, difensori e macchine d'assedio."),
    ),
    "combat_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra stato o fasi della battaglia e comandanti, cavalieri e reggimenti."),
    ),
    "battle_summary": (
        ("Alt più Freccia Destra / Sinistra", "Consulta l'esito finale dello scontro, perdite per reggimento e catture."),
    ),
    "raid_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra stato razzia o bottino e incursiore o insediamento assalito."),
    ),
    "rally_point_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra raduno armate o uomini d'arme e la lista dei punti di raduno da selezionare, spostare o rimuovere."),
    ),
    "menatarms_view": (
        ("Frecce Su / Giù e Invio", "Consulta i dettagli del reggimento selezionato e usa Aumenta o Riduci dimensione, Cambia stazionamento oppure Sciogli."),
    ),
    "menatarmstype_view": (
        ("Frecce Su / Giù e Invio", "Confronta statistiche di attacco/difesa e recluta il reggimento scelto."),
    ),
    "knight_view": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra riepilogo e azioni, elenco cavalieri, permessi o soglia marziale, onorificenze e filtri."),
    ),
    "levy_view": (
        ("Frecce Su / Giù", "Consulta il riepilogo delle truppe coscritte e le statistiche di reclutamento."),
    ),
    "hired_troop_detail_view": (
        ("Alt più Freccia Destra / Sinistra", "Legge composizione, costo di ingaggio o rinnovo e durata della compagnia."),
    ),
    "potential_councillor_window": (
        ("Alt più Freccia Destra / Sinistra e Frecce Su / Giù", "Confronta candidati e pulsanti di assegnazione o sostituzione già nominati, consulta tratti o filtri."),
    ),
    "appoint_court_position_view": (
        ("Alt più Freccia Destra / Sinistra", "Esplora attitudine dei candidati, stipendio mensile ed effetti della posizione di corte."),
    ),
    "title_election": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Schede (Candidati/Elettori), Voto e Candidato Attuale, Candidati ed Elettori, Tratti/Casate, Ricerca/Ordinamento e Azioni Finestra."),
    ),
    "title_add_law_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Passa tra Titolo e Legge Selezionata, Leggi Disponibili, Conferma Legge e Azioni Finestra."),
    ),
    "law_change_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Passa tra Schede, Leggi di Successione e Reame (inclusi Approva/Respingi in votazione), Vassalli Favorevoli e Contrari e Azioni Finestra."),
    ),
    "claimants_window": (
        ("Alt più Freccia Destra / Sinistra e Shift più Invio", "Passa tra Pretendenti al Titolo (con tipo rivendicazione e forza), Casate e Tratti, Ordinamento e Azioni Finestra; Shift più Invio apre le interazioni."),
    ),
    "title_history_window": (
        ("Alt più Freccia Destra / Sinistra", "Scorre Cronologia Detentori con data e titolo detenuto, Casate Detentori Storici e Azioni Finestra."),
    ),
    "designate_heir": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Passa tra Scelta Erede Designato, Tratti/Casate, Conferma Designazione, Ricerca e Filtri e Azioni Finestra."),
    ),
    "title_appointment": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Candidati alla Nomina (con pulsanti di sostegno associati al candidato), Casate e Fede, Ricerca e Filtri e Azioni Finestra."),
    ),
    "holy_site_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Luogo Sacro e Fede, Slot Artefatti Sacri (inclusa rimozione) e Artefatti Selezionabili."),
    ),
    "holy_site_creation_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Scegli tipo di luogo sacro e baronia idonea, verifica lo stato e consacra."),
    ),
    "rite_creation_window": (
        ("Alt più Freccia Destra / Sinistra", "Configura Rito, Fede e Conferma e la sezione dedicata a Dogmi e Dottrine del Rito."),
    ),
    "faith_conversion_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Adozione del reame e Conferma e la sezione Costi, Requisiti e Tolleranza."),
    ),
    "window_personal_beliefs": (
        ("Invio e Control più Freccia Destra", "Premi Invio su Adotta il Principio Personale o su un principio in modalità scelta; usa Control più Freccia Destra su qualsiasi principio per leggere tutti gli effetti riga per riga."),
        ("Alt più Freccia Destra e NVDA più D", "Passa tra I Tuoi Principi e Appagamento, Principi Disponibili o Dottrine del Rito, Schede e Ordinamento; NVDA più D rilegge il riepilogo pulito."),
    ),
    "change_ghw_target_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Scegli il regno bersaglio con i relativi difensori attesi e conferma la modifica."),
    ),
    "hybridize_culture_window": (
        ("Alt più Freccia Destra / Sinistra", "Alterna le schede Pilastri, Tradizioni ed Estetica, rinomina la cultura e conferma l'ibridazione."),
    ),
    "diverge_culture_window": (
        ("Alt più Freccia Destra / Sinistra", "Verifica blocchi, costi e vassalli, personalizza pilastri e tradizioni e conferma la divergenza."),
    ),
    "add_tradition_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Filtra per categoria, scegli la tradizione verificando costo e durata e conferma o annulla."),
    ),
    "replace_pillar_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Confronta il nuovo pilastro culturale, verifica costo e durata e conferma o annulla."),
    ),
    "dynasty_legacy_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Passa tra Lasciti Dinastici e Fama e l'elenco delle Tracce e Benefici Dinastici."),
    ),
    "dynasty_house_members_view": (
        ("Alt più Freccia Destra / Sinistra", "Esplora l'Elenco Membri del Casato e il pannello dedicato Ricerca e Filtri."),
    ),
    "dynasty_tree_view": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Controlli Albero e Centratura e i nodi dei Membri nell'Albero Dinastico."),
    ),
    "window_house_aspiration": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Esamina stato, livelli disponibili e azioni dell'aspirazione del casato."),
    ),
    "window_house_relation_history": (
        ("Alt più Freccia Destra / Sinistra", "Legge ogni evento storico tra casati con variazione e data nella zona Cronologia."),
    ),
    "memories_window": (
        ("Alt più Freccia Destra / Sinistra", "Scorre i ricordi biografici con data e azioni di fissaggio o ordinamento."),
    ),
    "kill_list": (
        ("Alt più Freccia Destra / Sinistra e Shift più Invio", "Esplora l'elenco delle vittime e usa la zona Ricerca e Filtri."),
    ),
    "languages_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Confronta grandiosità della corte attuale e adotta una lingua di corte."),
    ),
    "activity_planner": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra riepilogo, opzioni/tappe/invitati e schede della pianificazione."),
    ),
    "activity_window": (
        ("Alt più Freccia Destra / Sinistra", "Monitora fasi dell'attività in corso, partecipanti e diario eventi."),
    ),
    "activity_list_detail_host": (
        ("Alt più Freccia Destra / Sinistra", "Configura tipo di attività speciale, costo previsto e avvia la pianificazione."),
    ),
    "activity_list_detail_invite": (
        ("Alt più Freccia Destra / Sinistra", "Leggi invito, ospite e scegli tra Accetta invito e Rifiuta invito."),
    ),
    "activity_intent_selection": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Scegli l'intento al passo 1, filtra eventuale bersaglio al passo 2 e conferma o annulla."),
    ),
    "activity_guest_list": (
        ("Alt più Freccia Destra / Sinistra", "Gestisci regole e categorie di invito, filtri personaggi, lista invitati e ospite d'onore."),
    ),
    "activity_log": (
        ("Frecce Su / Giù", "Legge il diario cronologico degli eventi accaduti durante l'attività."),
    ),
    "activity_locale_window": (
        ("Frecce Su / Giù e Invio", "Esplora i luoghi e le interazioni disponibili nella sede dell'attività."),
    ),
    "travel_option_selection_window": (
        ("Frecce Su / Giù e Invio", "Scegli scorte, guide o opzioni di sicurezza e velocità per il viaggio."),
    ),
    "travel_route_edit_window": (
        ("Alt più Freccia Destra / Sinistra", "Aggiungi o rimuovi deviazioni nell'itinerario valutando pericoli e durata."),
    ),
    "tournament_contest_information": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Informazioni Gara, Dettagli/Partecipanti/Registro e le Schede della gara."),
    ),
    "tournament_my_attending_knights_view": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Esplora i tuoi cavalieri partecipanti al torneo e scegli di osservare o partecipare alle sfide."),
    ),
    "accolade_view": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Onorificenza, Nome e Identità (con Rinomina), Storia e Riconoscimenti e Azioni Finestra."),
    ),
    "create_accolade_view": (
        ("Alt più Freccia Destra / Sinistra", "Imposta Nome Onorificenza, scegli cavaliere, attributi e conferma la creazione."),
    ),
    "accolade_attribute_selection_view": (
        ("Frecce Su / Giù e Invio", "Scegli l'attributo abbinato all'onorificenza e conferma."),
    ),
    "artifact_details_view": (
        ("Alt più Freccia Destra / Sinistra", "Esplora azioni sul manufatto, descrizione/storia/rivendicazioni e schede destre."),
    ),
    "reforge_artifact_window": (
        ("Frecce Su / Giù e Invio", "Scegli come riforgiare o trasformare il manufatto e verifica il costo."),
    ),
    "ledger_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra schede del Libro Mastro, voci, intestazioni di ordinamento e ricerca/filtri."),
    ),
    "great_holy_war_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora cassa di guerra, partecipanti, beneficiario scelto e schede."),
    ),
    "succession_event_window": (
        ("Alt più Freccia Destra / Sinistra", "Legge il riepilogo del passaggio ereditario, i titoli ricevuti e le azioni."),
    ),
    "succession_select_destiny_window": (
        ("Frecce Su / Giù e Invio", "Scegli con quale erede o personaggio proseguire la partita dopo la successione."),
    ),
    "cardinals_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora Collegio Cardinalizio, candidati preferiti e investimenti in pietà."),
    ),
    "confederation_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora membri, coesione e decisioni della confederazione o blocco."),
    ),
    "struggle_window": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra fase del conflitto, catalizzatori, decisioni finali e partecipanti."),
    ),
    "legends_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora leggende attive, semi nel reame, cronache e azioni di promozione."),
    ),
    "window_barbershop": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra controlli scena/ripristino, stili e colori, Schede, Ricerca e Filtri e chiusura."),
    ),
    "window_court_visuals": (
        ("Alt più Freccia Destra / Sinistra", "Scegli stili visivi della corte reale o ripristina le impostazioni predefinite."),
    ),
    "change_court_type_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Confronta il tipo di corte attuale con i tipi disponibili e conferma."),
    ),
    "window_appoint_tax_collector": (
        ("Alt più Freccia Destra / Sinistra", "Esamina l'esattore selezionato, scorre i candidati idonei e usa Ricerca e Filtri."),
    ),
    "window_tax_slot_assign_vassal": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Consulta contributi fiscali e assegna o gestisci i vassalli della giurisdizione."),
    ),
    "window_tax_slot_obligations": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Confronta i contributi attuali e scegli il decreto o obbligo fiscale."),
    ),
    "window_tax_slot_vassals": (
        ("Alt più Freccia Destra / Sinistra", "Alterna vassalli assegnati e non assegnati usando Schede, Ricerca e Filtri e Azioni Finestra."),
    ),
    "admin_vassal_detail_view": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra dettagli provincia, Successione e Candidati Nomina e le schede amministrative."),
    ),
    "window_title_selector": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Scegli il titolo desiderato dall'elenco e conferma la selezione."),
    ),
    "potential_agent_window": (
        ("Alt più Freccia Destra / Sinistra", "Esamina i potenziali agenti idonei e filtra per abilità o accettazione."),
    ),
    "potential_faction_member_window": (
        ("Alt più Freccia Destra / Sinistra", "Esamina forza e opinione dei potenziali membri della fazione con Ricerca e Filtri."),
    ),
    "organization_window": (
        ("Alt più Freccia Destra / Sinistra", "Scorre i membri dell'organizzazione e filtra tramite Ricerca e Filtri."),
    ),
    "legend_chronicle": (
        ("Alt più Freccia Destra / Sinistra", "Legge titolo e capitoli della cronaca della leggenda e scorre le pagine."),
    ),
    "legend_creation": (
        ("Alt più Freccia Destra / Sinistra", "Scegli qualità della leggenda tramite Schede, esamina effetti, invitati e conferma."),
    ),
    "potential_great_project_contributors_window": (
        ("Alt più Freccia Destra / Sinistra", "Consulta i potenziali contributori del Grande Progetto e filtra in Ricerca e Filtri."),
    ),
    "select_title_troop_assignment_window": (
        ("Frecce Su / Giù e Invio", "Legge le istruzioni di assegnazione truppe sulla mappa e chiude per tornare indietro."),
    ),
    "geographical_regions_window": (
        ("Alt più Freccia Destra / Sinistra", "Cerca e seleziona le regioni geografiche disponibili nell'elenco dedicato."),
    ),
    "window_silk_road": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra stato sotto-regioni Via della Seta e Catalizzatori e Gruppi Partecipanti."),
    ),
    "window_the_great_steppe": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra incarichi Gurkhan, Classifica Mandrie e Ricerca e Filtri."),
    ),
    "window_tgp_natural_disaster": (
        ("Alt più Freccia Destra / Sinistra", "Legge gravità e fasi del disastro naturale e consulta i gruppi partecipanti."),
    ),
    "window_situation_list": (
        ("Alt più Freccia Destra / Sinistra", "Alterna situazioni, leggende ed epidemie attive usando Schede e Contenuto principale."),
    ),
    "window_situation_participation": (
        ("Alt più Freccia Destra / Sinistra", "Esamina stato e partecipanti alla situazione usando Ricerca e Filtri."),
    ),
    "situation_sub_region_window": (
        ("Frecce Su / Giù", "Legge effetti e dettagli della sotto-regione selezionata."),
    ),
    "struggle_involvement_window": (
        ("Alt più Freccia Destra / Sinistra", "Consulta coinvolgimento, partecipanti, culture e fedi nella lotta e usa Ricerca e Filtri."),
    ),
    "window_landless_ruler_filter": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Scegli i tipi di governo senza terra da mostrare nella zona Tipi di Governo."),
    ),
    "decision_approval_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora votanti, motivazioni di voto e conferma della decisione."),
    ),
    "confirmation": (
        ("Frecce Su / Giù e Invio", "Legge il testo della richiesta e sceglie Conferma o Annulla."),
    ),
    "artifact_kill_list": (
        ("Frecce Su / Giù", "Scorre i personaggi sconfitti o uccisi registrati nella storia del manufatto."),
    ),
    "dynasty_perk_confirmation_popup": (
        ("Frecce Su / Giù e Invio", "Legge il dettaglio del retaggio dinastico selezionato e sceglie Conferma o Annulla."),
    ),
    "jomini_message": (
        ("NVDA più W e Frecce Su / Giù", "Legge il messaggio o evento diplomatico e conferma la chiusura."),
    ),
    "window_message_popup": (
        ("NVDA più W e Frecce Su / Giù", "Legge il messaggio in finestra popup e sceglie l'azione desiderata."),
    ),
    "lease_out_baronies_window": (
        ("Alt più Freccia Destra / Sinistra e Invio", "Scegli una baronia o titolo dalla lista e conferma l'affidamento."),
    ),
    "load_screen": (
        ("Attesa caricamento", "Schermata di caricamento in corso; attendi il completamento per tornare al menu o alla mappa."),
    ),
    "mainmenu_mp_game_setup": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra Avvio Host e Azioni, Impostazioni Server Host (visibilità, nome, password mascherata, Hotjoin), Schede e Scenari/Salvataggi."),
    ),
    "multiplayer_join_request_dialog": (
        ("Frecce Su / Giù e Invio", "Legge il riepilogo e sceglie Accetta ingresso o Rifiuta ingresso per il giocatore indicato."),
    ),
    "multiplayer_oos_message": (
        ("Alt più Freccia Destra / Sinistra", "Legge la scheda Dati Desincronizzazione e sceglie Risincronizza, Continua o Torna al menu."),
    ),
    "potential_plan_location_window": (
        ("Frecce Su / Giù e Invio", "Legge progetto e istruzioni per scegliere la provincia sulla mappa e chiude."),
    ),
    "potential_task_location_window": (
        ("Frecce Su / Giù e Invio", "Scegli la contea valida in cui inviare il consigliere o la corte per l'incarico."),
    ),
    "select_men_at_arms_origin_window": (
        ("Frecce Su / Giù e Invio", "Scegli la provincia di origine o stazionamento per il reggimento Uomini d'Arme."),
    ),
    "tutorial_prompt_overlay": (
        ("Frecce Su / Giù e Invio", "Scegli se avviare il tutorial guidato, saltarlo o proseguire direttamente."),
    ),
    "tutorial_window": (
        ("NVDA più W e Frecce Su / Giù", "Legge la spiegazione del passo tutorial attivo e prosegue o chiude."),
    ),
    "voting_session_result": (
        ("NVDA più W e Invio", "Legge l'esito completo della votazione conclusa e chiude la finestra."),
    ),
    "window_lobby_helper": (
        ("Frecce Su / Giù e Invio", "Scorre i suggerimenti rapidi dell'assistente iniziale nella lobby di selezione sovrano."),
    ),
    "confirm_trade_route_confirmation_popup": (
        ("Frecce Su / Giù e Invio", "Legge il riepilogo completo della rotta commerciale proposta e sceglie Conferma o Annulla."),
    ),
    "find_vassal_list_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora i vassalli o candidati da selezionare, Ricerca e Filtri e Azioni Finestra."),
        ("NVDA più Shift più G", "Trova rapidamente per nome un vassallo o titolo nella lista."),
    ),
    "holding_tracks_view": (
        ("Alt più Freccia Destra / Sinistra", "Scorre percorsi e progressi costruttivi dei possedimenti o grandi opere nella provincia."),
    ),
    "holding_type_selection_view": (
        ("Frecce Su / Giù e NVDA più D", "Confronta i tipi di possedimento disponibili (Castello, Città, Tempio o Tribù) e costi prima di premere Invio."),
    ),
    "marriage_interaction_window": (
        ("Procedura a passi e Alt più Freccia Destra", "Scegli prima il coniuge o i candidati in Passo 1, poi verifica alleanze, accettazione ed effetti prima di inviare."),
        ("NVDA più D sul pulsante finale", "Legge il dettaglio di accettazione, ereditarietà e prestigio dell'unione proposta."),
    ),
    "merit_pool_characters_window": (
        ("Alt più Freccia Destra / Sinistra", "Esplora i candidati del bacino di merito, ordinamento, Ricerca e Filtri e azioni di assegnazione."),
    ),
    "place_rally_point_window": (
        ("Frecce Su / Giù e Invio", "Legge le istruzioni per posizionare il punto di raccolta sulla mappa e chiude con Escape se vuoi annullare."),
    ),
    "plan_great_project": (
        ("Alt più Freccia Destra / Sinistra", "Esplora la selezione della grande opera, requisiti di provincia, costi e avvio pianificazione."),
    ),
    "raid_intent_selection_window": (
        ("Frecce Su / Giù e NVDA più D", "Scegli l'intento della razzia confrontandone effetti e bottino con NVDA più D prima di confermare."),
    ),
    "window_migration": (
        ("Alt più Freccia Destra / Sinistra", "Esplora mete di migrazione, compatibilità culturale, forze coinvolte e azioni di conferma."),
    ),
    "window_move_domicile": (
        ("Frecce Su / Giù e Invio", "Esplora le possibili nuove sedi per il domicilio e conferma lo spostamento."),
    ),
    "window_select_raise_troops_at_location": (
        ("Frecce Su / Giù e Invio", "Scegli il punto di raccolta o la contea in cui levare localmente le armate."),
    ),
    "window_situation_debug": (
        ("Alt più Freccia Destra / Sinistra", "Consulta i dati diagnostici della situazione corrente e chiudi con Escape."),
    ),
    "window_situation_participation_debug": (
        ("Alt più Freccia Destra / Sinistra", "Consulta i dati diagnostici di partecipazione alla situazione e chiudi con Escape."),
    ),
    "window_tgp_dynastic_cycle": (
        ("Alt più Freccia Destra / Sinistra", "Passa tra fase del ciclo dinastico, movimento e catalizzatori, partecipanti e azioni finestra."),
    ),
}


def _resolve_family_fallback_tips(screen_key: str) -> tuple[tuple[str, str], ...]:
    """Return contextual Alt+Shift+H tips for any cataloged window without a dedicated dict entry."""
    low = (screen_key or "").lower()
    if not low:
        return ()
    if low.endswith("_event") or "_event_" in low:
        return (
            ("NVDA più W oppure Alt più Shift più W", "Rilegge il testo narrativo completo dell'evento."),
            ("Frecce Su / Giù e NVDA più D", "Scorre le opzioni disponibili e legge costi ed effetti nel tooltip prima di premere Invio."),
        )
    if "_interaction_notification_window" in low:
        return (
            ("Frecce Su / Giù e NVDA più D", "Legge i dettagli della risposta ricevuta e seleziona Conferma, Accetta o Rifiuta."),
        )
    if "_interaction_" in low or low == "window_puppet_selection":
        return (
            ("Alt più Freccia Destra / Sinistra", "Scorre stato di accettazione, scelte o candidati, filtri e invio dell'interazione."),
            ("NVDA più D sul pulsante finale", "Verifica bonus, malus e costi dell'interazione prima di confermare."),
        )
    if any(tok in low for tok in ("army", "troop", "commander", "raid", "war", "siege", "combat", "rally")):
        return (
            ("Alt più Freccia Destra / Sinistra", "Passa tra riepilogo militare/tattico, unità o opzioni e azioni finestra."),
        )
    if any(tok in low for tok in ("tax", "budget", "trade", "barter", "market")):
        return (
            ("Alt più Freccia Destra / Sinistra", "Scorre riepilogo economico, voci assegnabili o commerciabili e azioni finestra."),
        )
    if any(tok in low for tok in ("situation", "struggle", "legend", "dynastic_cycle", "great_steppe", "silk_road", "disaster", "migration", "project")):
        return (
            ("Alt più Freccia Destra / Sinistra", "Passa tra stato attuale della situazione o progetto, dettagli/partecipanti, schede e filtri."),
        )
    if any(tok in low for tok in ("activity", "travel", "tournament", "domicile", "vassal", "faction", "agent", "councillor", "merit", "organization", "court")):
        return (
            ("Alt più Freccia Destra / Sinistra", "Esplora elenco candidati o opzioni, dettagli nella scheda riepilogo, filtri e conferma."),
        )
    if any(tok in low for tok in ("title", "holding", "region", "ruler_filter")):
        return (
            ("Alt più Freccia Destra / Sinistra", "Esplora selezione titolo o possedimento, filtri e conferma."),
        )
    return (
        ("Alt più Freccia Destra / Sinistra", "Scorre le zone della finestra (schede, contenuto, eventuali filtri e azioni finestra)."),
    )

_MODAL_EVENT_KEYS: frozenset[str] = frozenset(
    {
        "character_event",
        "letter_event",
        "fullscreen_event",
        "big_event_window",
        "anonymous_letter_event",
        "duel_event",
        "activity_event",
        "scheme_preparations_event",
        "scheme_successful_event",
        "scheme_failed_event",
        "scheme_conclusion_event_no_header",
        "visit_settlement_window",
        "confirmation",
        "ingame_resign_confirmation",
        "marriage_interaction_window",
        "character_interaction_menu_window",
        "call_ally_interaction_notification_window",
        "marriage_interaction_notification_window",
        "interfere_in_war_interaction_notification_window",
        "dynasty_perk_confirmation_popup",
        "decision_approval_window",
        "JominiJoinServerDialog",
        "multiplayer_join_request_dialog",
        "multiplayer_oos_message",
        "JominiMultiplayerEndPreparationConfirmation",
    }
)


def _format_native_shortcut_desc(raw_entry: str) -> HelpEntry:
    raw = raw_entry.strip()
    if ":" in raw:
        left, right = raw.split(":", 1)
        left_c = left.strip()
        right_c = right.strip()
        if left_c and right_c:
            return HelpEntry(keys=right_c, description=f"Azione nativa finestra: {left_c}.")
    return HelpEntry(keys=raw, description="Scorciatoia nativa di CK3 nella finestra attiva.")


def _dedupe_entries(entries: list[HelpEntry]) -> tuple[HelpEntry, ...]:
    out: list[HelpEntry] = []
    seen_keys: set[str] = set()
    for item in entries:
        norm = f"{item.keys.lower()}::{item.description.lower()}"
        if norm in seen_keys:
            continue
        seen_keys.add(norm)
        out.append(item)
    return tuple(out)


_COA_HERALDIC_SCREEN_KEYS: frozenset[str] = frozenset(
    {
        "character_window",
        "dynasty_house_view",
        "title_view_window",
        "ruler_designer",
        "dynasty_customization_window",
        "dynasty_house_customization_window",
        "title_customization_window",
        "window_barbershop",
    }
)


def build_context_help_entries(
    active_screen: ScreenDialog | None,
    *,
    editing_mode: bool = False,
    map_explorer_active: bool = False,
    tactical_war_mode: bool = False,
    map_radar_mode: bool = False,
    feed_mode: bool = False,
    hud_mode: bool = False,
    multi_screen_count: int = 0,
) -> tuple[str, tuple[HelpEntry, ...]]:
    """Return (context_title, filtered HelpEntry tuple) for the currently active window or mode."""
    if editing_mode:
        entries = [
            HelpEntry("Digita testo e Frecce Sinistra / Destra", "Scrivi nel campo attivo e sposta il cursore carattere per carattere."),
            HelpEntry("Backspace e Canc", "Cancella il carattere precedente o successivo al cursore."),
            HelpEntry("NVDA più Tab oppure 5 sul tastierino", "Rilegge il testo attuale del campo e la posizione del cursore."),
            HelpEntry("Invio", "Conferma l'immissione nel campo testo o avvia la ricerca."),
            HelpEntry("Escape", "Esce in sicurezza dal campo testo senza perdere il controllo della schermata."),
        ]
        return "Aiuto Modifica Campo Testo", tuple(entries)

    if tactical_war_mode:
        entries = [
            HelpEntry("Frecce Su e Giù oppure Pagina Su / Giù, Home e Fine", "Scorre armate, assedi, combattimenti e riepilogo tattico."),
            HelpEntry("Shift più A..Z", "Salta ciclicamente alla voce successiva nella zona attiva che inizia con la lettera premuta (disattivato nei campi di testo)."),
            HelpEntry("Alt più Shift più 1, 2 e 3", "Esegue azione primaria (1), secondaria (2) oppure legge le azioni dirette della riga selezionata (3)."),
            HelpEntry("Alt più Freccia Destra oppure Sinistra", "Passa tra le zone Armate, Assedi, Battaglie e Riepilogo."),
            HelpEntry("Invio oppure Invio sul tastierino", "Se l'elemento è sullo schermo seleziona armata o contea; se fuori schermo apre Trova Titolo per centrare la camera."),
            HelpEntry("Shift più Invio oppure Shift più Invio sul tastierino", "Invia ordine di marcia (clic destro) sulle coordinate proiettate dell'elemento visibile."),
            HelpEntry("NVDA più Tab oppure 5 sul tastierino (anche senza Bloc Num, Clear)", "Rilegge sezione e voce tattica corrente."),
            HelpEntry("NVDA più W oppure Alt più Shift più W oppure Asterisco", "Legge il riepilogo completo della situazione tattica visibile."),
            HelpEntry("NVDA più Shift più G oppure Alt più Shift più G", "Apre il Navigatore Rapido ricercabile sul Centro Comando Guerre."),
            HelpEntry("Altre Guerre nel Mondo: Invio e Shift più Invio", "Invio centra la camera sul territorio conteso (Trova Titolo, tasto V). Shift più Invio apre il menu opzioni rapide per cercare attaccante o difensore (tasto C) e aprire la Panoramica Guerra completa."),
            HelpEntry("Alt più Shift più B e Control più Shift più W", "Bollettino rapido guerre al volo (B) e ciclo livello telecronaca guerra: Principali, Estesi, Dettagliati, Spento (W)."),
            HelpEntry("Escape oppure Alt più Shift più T oppure NVDA più Shift più T", "Chiude il Centro Comando Guerre e torna al gioco."),
        ]
        return "Aiuto Centro Comando Guerre", tuple(entries)

    if map_radar_mode:
        entries = [
            HelpEntry("Frecce Su e Giù oppure Pagina Su / Giù, Home e Fine", "Scorre pin militari, punti di interesse e province visibili nello schermo."),
            HelpEntry("Shift più A..Z", "Salta ciclicamente alla voce successiva nella zona attiva che inizia con la lettera premuta (disattivato nei campi di testo)."),
            HelpEntry("Alt più Shift più 1, 2 e 3", "Esegue azione primaria (1), secondaria (2) oppure legge le azioni dirette della riga selezionata (3)."),
            HelpEntry("Alt più Freccia Destra oppure Sinistra", "Alterna tra segnali militari, punti di interesse commerciali/DLC e province visibili."),
            HelpEntry("Invio oppure Invio sul tastierino", "Seleziona con clic sinistro l'elemento sulla mappa."),
            HelpEntry("Shift più Invio oppure Shift più Invio sul tastierino", "Invia comando di marcia (clic destro) verso la posizione del pin."),
            HelpEntry("NVDA più Tab oppure 5 sul tastierino (anche senza Bloc Num, Clear)", "Rilegge il pin o territorio selezionato nel Radar Mappa."),
            HelpEntry("NVDA più D oppure Alt più Shift più D oppure Diviso sul tastierino", "Legge eventuali dettagli aggiuntivi sul pin attivo."),
            HelpEntry("NVDA più Shift più G oppure Alt più Shift più G", "Filtra per nome i pin del Radar Mappa nel Navigatore Rapido."),
            HelpEntry("Escape oppure NVDA più Shift più R", "Chiude il Radar Mappa Tattico."),
        ]
        return "Aiuto Radar Mappa Tattico", tuple(entries)

    if feed_mode:
        entries = [
            HelpEntry("Frecce Su e Giù oppure Pagina Su / Giù, Home e Fine", "Scorre gli elementi del pannello Avvisi e Azioni Attive."),
            HelpEntry("Shift più A..Z", "Salta ciclicamente alla voce successiva nella zona attiva che inizia con la lettera premuta (disattivato nei campi di testo)."),
            HelpEntry("Alt più Shift più 1, 2 e 3", "Esegue azione primaria (1), secondaria (2) oppure legge le azioni dirette della riga selezionata (3)."),
            HelpEntry("Invio e Shift più Invio", "Invio apre un elemento attivo; Shift più Invio scarta un avviso importante o offerta diplomatica."),
            HelpEntry("NVDA più Tab oppure 5 sul tastierino (anche senza Bloc Num, Clear)", "Rilegge la sezione attiva e l'avviso o messaggio selezionato."),
            HelpEntry("NVDA più D oppure Alt più Shift più D oppure Diviso sul tastierino", "Legge i dettagli completi del tooltip sull'elemento selezionato."),
            HelpEntry("NVDA più Shift più G oppure Alt più Shift più G", "Apre il Navigatore Rapido filtrato sugli elementi del pannello Avvisi e Azioni Attive."),
            HelpEntry("Alt più Shift più F", "Cambia il profilo lettura automatica feed vocali (Standard, Essenziale, Silenzioso)."),
            HelpEntry("Control più Alt più Pagina Su, Pagina Giù, Inizio e Fine", "Scorre le ultime 100 notifiche nella cronologia rapida al volo; Shift più Pagina Su o Pagina Giù cambia filtro categoria."),
            HelpEntry("Control più Shift più F in CK3", "Scarta tutte le notifiche nel registro del gioco."),
            HelpEntry("Escape oppure NVDA più Shift più F oppure Alt più F", "Chiude il pannello Avvisi e Azioni Attive."),
        ]
        return "Aiuto Avvisi e Azioni Attive", tuple(entries)

    if map_explorer_active:
        entries = [
            HelpEntry("Frecce Su, Giù, Sinistra e Destra", "Esplora la mappa cardinalmente verso Nord, Sud, Ovest ed Est."),
            HelpEntry("Pagina Giù, Pagina Su, Home e Fine", "Scende nelle suddivisioni del titolo, risale al titolo superiore o salta agli estremi dell'elenco (in alcune viste di mappa o dettagli, Pagina Su e Giù scorrono anche la scheda attiva)."),
            HelpEntry("Alt più Freccia Destra e Alt più Freccia Sinistra", "Scorre in sequenza l'elenco dei confinanti o delle suddivisioni locali."),
            HelpEntry("NVDA più W oppure Alt più Shift più W oppure Asterisco", "Legge i 4 confinanti più vicini con direzione cardinale e distanza."),
            HelpEntry("NVDA più Tab oppure 5 sul tastierino (anche senza Bloc Num, Clear)", "Rilegge il titolo geografico attualmente selezionato."),
            HelpEntry("Invio oppure Invio sul tastierino", "Apre Trova Titolo sul territorio corrente e chiude l'esploratore rapido."),
            HelpEntry("NVDA più Shift più A oppure Alt più Shift più M", "Apre l'Esploratore Atlante Geografico completo ad Albero."),
            HelpEntry("Escape oppure Alt più M oppure NVDA più Shift più M", "Chiude l'Esploratore Geografico rapido."),
        ]
        return "Aiuto Esploratore Geografico Mappa", tuple(entries)

    if active_screen is None or hud_mode or active_screen.screen_key == "hud_panel":
        ctx_title = "Aiuto Pannello HUD Principale e Mappa" if (hud_mode or (active_screen and active_screen.screen_key == "hud_panel")) else "Aiuto Mappa Libera e Controllo Sovrano"
        entries: list[HelpEntry] = [
            HelpEntry("Alt più I", "Legge data Jomini, stato pausa o velocità, oppure il riepilogo del sovrano e dell'HUD (nella scheda personaggio Alt più I apre il Menu Interazioni; NVDA più Shift più I legge sempre il riepilogo)."),
            HelpEntry("Alt più O", "Apre o chiude il pannello completo HUD e Outliner con tutte le schede superiori e risorse."),
            HelpEntry("Alt più U", "Salta direttamente all'Outliner delle tue Armate e proprietà."),
            HelpEntry("Alt più Shift più T oppure NVDA più Shift più T", "Apre il Centro Comando Guerre con tue guerre, emergenze, armate numerate con comandante, assedi, battaglie e Altre Guerre nel Mondo."),
            HelpEntry("Alt più Shift più B oppure NVDA più Shift più B", "Legge il bollettino rapido di tutte le guerre attive, emergenze e tue armate."),
            HelpEntry("Control più Shift più W", "Cicla il livello della telecronaca e allarmi proattivi di guerra: Principali, Estesi, Dettagliati, Spento (sempre disponibile anche in pace)."),
            HelpEntry("NVDA più Shift più R", "Apre il Radar Mappa Tattico con pin militari e province inquadrate."),
            HelpEntry("Alt più Shift più C oppure NVDA più Shift più C", "Annuncia contea, proprietario, fortezza e presenza tattica sotto il centro mappa."),
            HelpEntry("Alt più M", "Attiva o chiude l'Esploratore Geografico rapido a frecce cardinali."),
            HelpEntry("NVDA più Shift più A oppure Alt più Shift più M", "Apre l'Esploratore Atlante ad Albero per cercare qualsiasi contea, ducato o impero."),
            HelpEntry("NVDA più Shift più F oppure Alt più F", "Apre il pannello Avvisi e Azioni Attive (NVDA più Shift più F funziona sempre anche nelle finestre con Alt+F nativo)."),
            HelpEntry("Alt più Shift più F", "Cambia il profilo lettura automatica feed vocali (Standard, Essenziale, Silenzioso)."),
            HelpEntry("Control più Alt più Pagina Su, Pagina Giù, Inizio e Fine", "Scorre la cronologia delle ultime 100 notifiche al volo; Shift più Pagina Su o Pagina Giù cambia filtro categoria."),
            HelpEntry("Control più Invio e Control più Shift più Invio", "Clic sinistro o destro sul terreno o sull'armata al centro attuale della mappa."),
            HelpEntry("Spazio, Più e Meno in CK3", "Mette o toglie la pausa (Spazio) e cambia la velocità di gioco."),
            HelpEntry("Control più Shift più 1..0 (HUD rapido)", "Apre al volo Stile di Vita/Educazione (1), Casata (2), Fede (3), Cultura (4), Inventario (5), Attività (6), Titolo Primario (7), Corte Reale (8), Discendenza (9), Lettore Musicale (0)."),
            HelpEntry("Control più Shift più V, Y, E, O (HUD condizionale)", "Apre al volo Pianifica Viaggio (V), Diarchia (Y), Esattorie (E), Obiettivo del Sovrano (O) se visibili."),
            HelpEntry("F1 fino a F10, Shift più F1, Shift più F2 e Alt più F1 in CK3", "Personaggio (F1), Reame (F2), Militare (F3), Consiglio (F4), Commercio (F5), Corte (F6), Intrigo (F7), Fazioni (F8), Decisioni (F9), Enciclopedia (F10), Libro Mastro (Shift+F1), Corte Reale (Shift+F2), Governo (Alt+F1)."),
            HelpEntry("Alt più R, T, D, G, S, W, A e Control più Alt più R in CK3", "Fede (Alt+R), Cultura (Alt+T), Domicilio (Alt+D), Collegio Cardinalizio (Alt+G), Capitale (Alt+S), Guerra (Alt+W), Attività in corso (Alt+A), Convinzioni Personali (Ctrl+Alt+R)."),
            HelpEntry("Q, Virgola, M, P, L, 0, V e C in CK3", "Outliner (Q), Coda Costruzioni (,), Messaggi (M), Epidemie (P), Leggende (L), Situazioni (0), Trova Titolo (V), Trova Personaggio (C)."),
        ]
        if hud_mode or (active_screen is not None and active_screen.screen_key == "hud_panel"):
            entries.insert(0, HelpEntry("Frecce Su/Giù, Home, Fine, Pagina Su/Giù e Alt più Destra/Sinistra", "Scorre le voci dell'HUD e cambia sezione tra barra alta, Outliner e azioni."))
            entries.insert(1, HelpEntry("Shift più A..Z", "Salta ciclicamente alla voce successiva nella zona attiva che inizia con la lettera premuta (disattivato nei campi di testo)."))
            entries.insert(2, HelpEntry("Invio, Shift più Invio ed Escape", "Invio attiva il controllo HUD, Shift più Invio apre opzioni secondarie, Escape chiude l'HUD virtuale."))
            entries.insert(3, HelpEntry("NVDA più Tab, NVDA più D, NVDA più W e NVDA più Shift più G", "Rilegge controllo HUD, legge tooltip o testi estesi, oppure apre il Navigatore Rapido."))
        if active_screen is not None and active_screen.active_shortcuts:
            for sc in active_screen.active_shortcuts:
                entries.append(_format_native_shortcut_desc(sc))
        return ctx_title, _dedupe_entries(entries)

    # Real active game window
    skey = active_screen.screen_key
    items = active_screen.all_items
    entries = [
        HelpEntry("Frecce Su e Giù", "Scorre i controlli e le informazioni della zona attiva con auto-scorrimento."),
        HelpEntry("Home, Fine, Pagina Su e Pagina Giù", "Salta all'inizio, alla fine o di 5 voci nella zona corrente."),
    ]
    if any(len(z.items) >= 2 for z in active_screen.zones):
        entries.append(HelpEntry("Shift più A..Z", "Salta ciclicamente alla voce successiva nella zona attiva che inizia con la lettera premuta (disattivato nei campi di testo)."))
    if len(active_screen.zones) > 1:
        entries.append(HelpEntry("Alt più Freccia Destra oppure Sinistra", f"Cambia tra le {len(active_screen.zones)} zone semantiche di questa finestra."))
    if active_screen.zones and active_screen.zones[0].key == "entity_focus":
        entries.append(HelpEntry("Control più Freccia Sinistra oppure Escape", "Chiude questa vista dettaglio entità e torna alla lista completa sulla voce originale."))
        entries.append(HelpEntry("Control più Freccia Giù oppure Control più Freccia Su", "Passa direttamente al dettaglio del personaggio o entità successiva o precedente."))
    elif any(w.group_key for w in items):
        entries.append(HelpEntry("Control più Freccia Giù oppure Control più Freccia Su", "Salta al personaggio o entità successiva o precedente nella zona."))
        entries.append(HelpEntry("Control più Freccia Destra", "Apre la vista dettaglio isolando tutte le voci del personaggio o entità corrente (Control più Sinistra o Escape per uscire)."))
    if any(w.group_key or w.kind == WidgetKind.PORTRAIT for w in items) or skey == "action_items":
        entries.append(HelpEntry("Alt più Shift più 1, 2 e 3", "Esegue azione primaria (1), secondaria (2) oppure legge le azioni dirette della riga selezionata (3)."))
    if any(w.scrollable for w in items):
        entries.append(HelpEntry("Alt più Freccia Su oppure Giù", "Scorre l'elenco visibile nella finestra e legge la percentuale raggiunta."))
    if any(w.kind == WidgetKind.SLIDER for w in items):
        entries.append(HelpEntry("Frecce Sinistra e Destra sul cursore (e Pagina Su / Giù)", "Diminuisce o aumenta il valore del cursore di uno step fine (Frecce) o di un salto ampio (Pagina Su/Giù)."))
    if any(w.prev_point is not None or w.next_point is not None for w in items if w.kind != WidgetKind.SLIDER):
        entries.append(HelpEntry("Frecce Sinistra e Destra oppure Invio e Shift più Invio sulla voce", "Cambia il valore precedente o successivo dell'opzione o regola selezionata."))
    if any(w.kind == WidgetKind.EDIT for w in items):
        entries.append(HelpEntry("Invio sul campo testo", "Attiva la digitazione diretta; Escape esce dal campo senza chiudere la finestra."))
    entries.extend(
        [
            HelpEntry("Invio oppure Invio sul tastierino", "Attiva il pulsante, la scheda o il controllo selezionato."),
            HelpEntry("Shift più Invio, Shift più Invio sul tastierino oppure Tasto Applicazioni", "Esegue clic destro sul controllo, ritratto o titolo selezionato."),
            HelpEntry("NVDA più D oppure Alt più Shift più D oppure Diviso sul tastierino", "Legge il tooltip completo o il motivo di disabilitazione del controllo corrente."),
            HelpEntry("NVDA più W oppure Alt più Shift più W oppure Asterisco sul tastierino", "Legge tutti i testi narrativi o informativi di questa finestra."),
            HelpEntry("NVDA più Shift più G oppure Alt più Shift più G", "Apre il Navigatore Rapido ricercabile filtrato su questa finestra."),
            HelpEntry("NVDA più Tab oppure 5 sul tastierino (anche senza Bloc Num, Clear)", "Rilegge il titolo della finestra, la zona e il controllo corrente."),
        ]
    )
    if multi_screen_count > 1:
        entries.append(HelpEntry("Control più Tab oppure Control più Shift più Tab", "Passa a un'altra finestra aperta contemporaneamente."))
    entries.append(HelpEntry("Alt più N oppure NVDA più Shift più N", "Legge rapidamente le scorciatoie native disponibili in questa finestra."))
    entries.append(HelpEntry("Alt più Q e Alt più Backspace", "Chiude rapidamente la finestra attiva (Alt più Q) o torna indietro / esce dal dettaglio entità (Alt più Backspace)."))
    if any(z.key == "window_actions" and z.items for z in active_screen.zones):
        entries.append(HelpEntry("Alt più Fine", "Salta direttamente alla zona Azioni Finestra (Chiudi, Indietro, Centra nella mappa)."))
    if any(
        w.name.startswith("synthetic_center_map:") or (w.name in ("button_go_to", "button_goto", "button_go_to_my_location", "pan_to_location", "go_to_location", "center_camera") and not w.scrollable)
        for w in items
    ):
        entries.append(HelpEntry("Alt più G", "Centra la mappa sul soggetto della finestra aperta."))
    entries.append(HelpEntry("Escape", "Chiude questa finestra di gioco e torna alla vista precedente."))

    tips = _WINDOW_FAMILY_TIPS.get(skey) or _resolve_family_fallback_tips(skey)
    for k, desc in tips:
        entries.append(HelpEntry(k, desc))
    if skey in NATIVE_ALT_F_SCREEN_KEYS:
        entries.append(
            HelpEntry(
                "NVDA più Shift più F (Alt più F nativo CK3)",
                "In questa finestra Alt più F appartiene al gioco (vista compatta o divisione armate); usa NVDA più Shift più F per aprire il Centro Unificato.",
            )
        )
    if skey in _COA_HERALDIC_SCREEN_KEYS:
        entries.append(
            HelpEntry(
                "NVDA più D su stemmi e personalizzazione araldica",
                "Legge la composizione araldica dello stemma (colori, motivi ed emblemi) dalla memoria di gioco.",
            )
        )
    if skey in _MODAL_EVENT_KEYS or active_screen.is_modal:
        entries.append(
            HelpEntry(
                "Finestra prioritaria o modale",
                "Scegli un'opzione con Frecce Su/Giù e Invio oppure chiudi con Escape prima di aprire overlay tattici sulla mappa.",
            )
        )
    for sc in active_screen.active_shortcuts:
        entries.append(_format_native_shortcut_desc(sc))

    deduped = _dedupe_entries(entries)
    if is_english():
        deduped = tuple(HelpEntry(keys=localize_key_combo(e.keys), description=e.description) for e in deduped)
    return t("help.context_prefix", title=active_screen.title), deduped


class HelpOverlaySession:
    """In-game line-by-line vocal help state machine supporting category catalog and context help."""

    def __init__(self) -> None:
        self._mode: str = "closed"
        self._categories: tuple[HelpCategory, ...] = ()
        self._cat_idx: int = 0
        self._item_idx: int = 0
        self._context_title: str = ""
        self._context_entries: tuple[HelpEntry, ...] = ()

    @property
    def is_open(self) -> bool:
        return self._mode != "closed"

    @property
    def mode(self) -> str:
        return self._mode

    def reset(self) -> None:
        self._mode = "closed"
        self._categories = ()
        self._cat_idx = 0
        self._item_idx = 0
        self._context_title = ""
        self._context_entries = ()

    @staticmethod
    def _format_cmd_count(count: int) -> str:
        return f"{count} {t('help.cmd_singular' if count == 1 else 'help.cmd_plural')}"

    def _format_category_line(self, idx: int) -> str:
        cat = self._categories[idx]
        total_cats = len(self._categories)
        pos_txt = t("state.position", pos=idx + 1, total=total_cats)
        return f"{pos_txt}: {cat.title}, {self._format_cmd_count(len(cat.entries))}."

    def _format_entry_line(self, entries: tuple[HelpEntry, ...], idx: int) -> str:
        ent = entries[idx]
        pos_txt = t("state.position", pos=idx + 1, total=len(entries))
        return f"{pos_txt}: {ent.format_speech()}"

    def toggle_catalog(self, categories: tuple[HelpCategory, ...] | None = None) -> tuple[bool, str]:
        """Open categorized catalog (or close it if already in catalog mode)."""
        if self._mode in ("catalog_categories", "catalog_items"):
            self.reset()
            return False, t("help.catalog_closed")
        cats = categories if categories is not None else build_global_help_categories()
        if not cats:
            self.reset()
            return False, t("help.catalog_empty")
        self._categories = cats
        self._cat_idx = 0
        self._item_idx = 0
        self._context_title = ""
        self._context_entries = ()
        self._mode = "catalog_categories"
        total_cmds = sum(len(c.entries) for c in cats)
        first_line = self._format_category_line(0)
        return True, t("help.catalog_opened", cat_count=len(cats), cmd_count=total_cmds, first_line=first_line)

    def toggle_context(self, title: str, entries: tuple[HelpEntry, ...]) -> tuple[bool, str]:
        """Open filtered contextual help for active window/mode (or close it if already open)."""
        if self._mode == "context_items":
            self.reset()
            return False, t("help.context_closed")
        if not entries:
            self.reset()
            return False, t("help.context_empty", title=title)
        self._categories = ()
        self._cat_idx = 0
        self._context_title = title
        self._context_entries = entries
        self._item_idx = 0
        self._mode = "context_items"
        first_line = self._format_entry_line(entries, 0)
        return True, t("help.context_opened", title=title, cmd_count=self._format_cmd_count(len(entries)), first_line=first_line)

    def read_current(self) -> str:
        """Repeat current category or command line."""
        if self._mode == "catalog_categories" and self._categories:
            return self._format_category_line(self._cat_idx)
        if self._mode == "catalog_items" and self._categories:
            cat = self._categories[self._cat_idx]
            return f"{cat.title}. {self._format_entry_line(cat.entries, self._item_idx)}"
        if self._mode == "context_items" and self._context_entries:
            return f"{self._context_title}. {self._format_entry_line(self._context_entries, self._item_idx)}"
        return ""

    def move(self, delta: int | None = None, *, edge: str = "") -> str:
        """Move selection cursor with clamping at boundaries (or jump via edge='first'|'last')."""
        if self._mode == "catalog_categories":
            items_len = len(self._categories)
            cur = self._cat_idx
        elif self._mode == "catalog_items":
            items_len = len(self._categories[self._cat_idx].entries)
            cur = self._item_idx
        elif self._mode == "context_items":
            items_len = len(self._context_entries)
            cur = self._item_idx
        else:
            return ""
        if items_len <= 0:
            return ""
        if edge == "first":
            nxt = 0
        elif edge == "last":
            nxt = items_len - 1
        else:
            step = int(delta or 0)
            nxt = max(0, min(items_len - 1, cur + step))
        edge_note = ""
        if nxt == cur and edge == "":
            if step < 0 and cur == 0:
                edge_note = tr("Inizio elenco. ", "Top of list. ")
            elif step > 0 and cur == items_len - 1:
                edge_note = tr("Fine elenco. ", "End of list. ")
        if self._mode == "catalog_categories":
            self._cat_idx = nxt
            return f"{edge_note}{self._format_category_line(nxt)}"
        self._item_idx = nxt
        entries = self._categories[self._cat_idx].entries if self._mode == "catalog_items" else self._context_entries
        return f"{edge_note}{self._format_entry_line(entries, nxt)}"

    def enter_category(self) -> str:
        """Open selected category (or repeat current command line if already inside items)."""
        if self._mode == "catalog_categories" and self._categories:
            cat = self._categories[self._cat_idx]
            if not cat.entries:
                return tr(
                    f"{cat.title}: nessun comando in questa categoria.",
                    f"{cat.title}: no commands in this category.",
                )
            self._mode = "catalog_items"
            self._item_idx = 0
            hint = tr(
                "Premi Backspace o Freccia Sinistra per tornare alle categorie.",
                "Press Backspace or Left Arrow to return to categories.",
            )
            return f"{cat.title}, {self._format_cmd_count(len(cat.entries))}. {self._format_entry_line(cat.entries, 0)} {hint}"
        return self.read_current()

    def exit_level(self) -> str:
        """Step back from category commands to category list preserving selected index."""
        if self._mode == "catalog_items" and self._categories:
            self._mode = "catalog_categories"
            return f"{tr('Lista categorie.', 'Category list.')} {self._format_category_line(self._cat_idx)}"
        if self._mode in ("catalog_categories", "context_items"):
            return f"{self.read_current()} {tr('Premi Escape per chiudere la guida.', 'Press Escape to close help.')}"
        return ""

    def close(self) -> str:
        """Close the active help overlay without disturbing underlying game screens."""
        was_context = self._mode == "context_items"
        self.reset()
        return t("help.context_closed" if was_context else "help.catalog_closed")
