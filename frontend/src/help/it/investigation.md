# Indagine AI

La scheda documenta il percorso che ha condotto al verdetto. Ogni affermazione dell'agente è riconducibile a un passo verificabile.

## Avvio di un'indagine

- **Dalla pagina dell'allarme:** *Avvia* oppure *Altro › Avvia di nuovo l'indagine*. Se l'allarme fa parte di un caso, viene chiesto se analizzare il solo allarme (*Analisi allarme*) o l'*Intero caso*.
- **Dalla coda:** selezione degli allarmi e comando *Avvia indagine*.
- **Automatico:** se l'analisi automatica è attiva per l'organizzazione.

La durata dipende dal modello, dalle query e da Mentis: in genere alcuni minuti, di più per un caso o con Mentis su un server senza GPU. Per un caso comprende le analisi dei suoi allarmi. L'indagine prosegue anche dopo l'uscita dalla pagina.

## Scheda Indagine

### Classificazione

Riporta ipotesi, motivazione e **domande** da verificare, ciascuna con la relativa risposta:

| Risposta | Significato |
| --- | --- |
| **Confermato** | I log confermano l'elemento |
| **Escluso** | I log escludono l'elemento |
| **Non concludente** | Ricerca eseguita, dati insufficienti |
| **Non verificato** | Ricerca non eseguibile |

La classificazione è redatta prima delle ricerche. Se i risultati ne smentiscono un'affermazione, ad esempio un numero di connessioni, il testo viene corretto insieme al verdetto.

L'indicazione *5 di 7 con risposta* considera soltanto le risposte *Confermato* ed *Escluso*.

### Screening

Riporta una riga per ogni ricerca, con tabella interrogata, obiettivo e risultato. La colonna **Nel verdetto** indica dove il risultato è stato utilizzato: *Q1* corrisponde alla prima domanda, *E2* alla seconda evidenza.

L'apertura di una riga mostra testo della query, periodo e **righe restituite**. Il comando *Apri in…* esegue la stessa query nel SIEM.

> Il risultato *0 righe* non indica un errore: può documentare l'assenza di un'attività.

Le righe *Da approvare* richiedono l'intervento dell'analista. Riferimento: [Query oltre i limiti](?topic=flow-queries).

## Chiedi all'agente

Il campo in fondo alla scheda consente di richiedere un approfondimento in linguaggio naturale. L'agente prosegue dagli elementi già raccolti.

Le richieste devono essere specifiche, per esempio:

- «Verificare se d.riva ha effettuato accessi da altri host dopo l'01:00.»
- «L'indirizzo 102.26.16.112 è l'uscita VPN del cliente. Rivalutare l'esito.»

L'approfondimento può modificare il verdetto. In questo caso è riportata l'indicazione *Aggiornato dopo la richiesta di…*, con il verdetto precedente. Se l'approfondimento non riesce, il verdetto precedente resta valido.

## Mostra analisi

Pagina di dettaglio sull'esecuzione dell'indagine:

- **Mappa:** l'agente e i sistemi interrogati.
- **Cronologia:** durata di ogni scambio, con evidenza di quelli non riusciti.
- **Registro:** elenco completo, con durata e token.

Per un caso, in alto è presente la cronologia dei suoi allarmi (icona campanella, severità e nome) con lo stato di ciascuna analisi (*In corso*, *In coda* con la posizione, oppure l'esito) e, nel punto in cui è stato creato, il caso, riconoscibile dalla sua icona. Ogni allarme del caso ha la propria riga: per quello valutato insieme a un altro è indicato *Valutato con #…* e la riga apre l'analisi in comune. Se tutti gli allarmi sono identici, sono valutati direttamente dall'indagine del caso: è indicato *Incluso nell'analisi del caso* e la riga apre l'analisi del caso. Selezionando una riga viene mostrata la relativa analisi; la riga selezionata ha il titolo in grassetto.

Durante l'indagine la pagina si aggiorna in tempo reale.

## Interruzioni

In caso di interruzione il motivo è riportato in alto. Le cause più frequenti sono descritte in [Problemi e soluzioni](?topic=trouble). Il comando *Interrompi* arresta l'indagine; i risultati già acquisiti restano consultabili.

## Indagini successive

*Avvia di nuovo* esegue una nuova indagine, indipendente dalla precedente. Le indagini sono numerate dalla prima (*Indagine #1*, *Indagine #2*) e il selettore consente di consultarle tutte.
