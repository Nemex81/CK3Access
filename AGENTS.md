# CK3Access — istruzioni operative ASTRALIS 3

Questo checkout è l’unica sede operativa di sviluppo di CK3 Next Gen. Il remoto privato è `Nemex81/CK3Access`. Prima di lavorare verifica la radice Git, il ramo, HEAD e le modifiche locali. Coordina Antigravity e Codex senza scritture concorrenti.

Il CK3 Access Manager è `$env:OneDrive\progetti dei frati\accessible games\ck3 access manager`. Contiene governance ASTRALIS 3, conoscenza, piani, report e acquisizioni. All’inizio del lavoro consulta le sue direttive `GEMINI.md` e `AGENTS.md` e il report pertinente. Esegui le modifiche documentali del manager nella sua sede.

La cartella del manager `ck3_nextgen` è un archivio storico obsoleto che contiene vecchi sorgenti, backup e pacchetti. Conservala per consultazione e recupero autorizzato. Non usarla per sviluppo, test, build o deploy. Alcuni file cloud dell’archivio hanno restituito timeout, pertanto la loro integrità non è verificata.

Il checkout `CK3Access-repository` nel manager è temporaneo e non canonico. `archivi\ck3_nextgen` nel manager contiene copie parziali e uno ZIP incompleto non verificati, e ospita i backup futuri del deploy per impostazione predefinita. Non usare queste copie come sorgente corrente.

Nei piani precedenti alla migrazione, interpreta i riferimenti ai sorgenti sotto `ck3_nextgen` come riferimenti ai corrispondenti file di questo checkout. I riferimenti ai vecchi backup e pacchetti rimandano all’archivio storico nel manager. Verifica i comandi storici prima di eseguirli. Distingui sempre test automatici, deploy e collaudo con NVDA.