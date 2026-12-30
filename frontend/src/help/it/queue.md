# Coda allarmi

È la pagina operativa principale e riporta tutti gli allarmi delle organizzazioni assegnate all'utente. Vista, filtri e ordinamento vengono conservati tra una sessione e l'altra.

## Indicatori

La fascia superiore riporta gli allarmi aperti per severità, quelli non assegnati e quelli ricevuti e chiusi nelle ultime 24 ore. I valori seguono il filtro *Organizzazione*; gli altri filtri agiscono soltanto sull'elenco.

## Viste

| Vista | Contenuto |
| --- | --- |
| **Da approvare** | Verdetti completi, in attesa della decisione dell'analista |
| **Richiede un analista** | Verdetti con elementi da approfondire: domande aperte, affidabilità ridotta o regola dell'organizzazione |
| **Indagine non riuscita** | Indagini interrotte: il motivo è riportato nella pagina dell'allarme |
| **Indagine in corso** | Indagini in esecuzione o in coda |
| **Aperti**, **Non assegnati**, **Assegnati a me** | Allarmi da gestire |
| **Fermi** | Allarmi in carico senza attività da alcune ore |
| **In attesa dell'organizzazione**, **In escalation** | Allarmi in attesa di risposta o gestiti con il cliente |
| **Chiusi nelle ultime 24 ore**, **Tutti** | Storico |

Il contatore accanto alla voce *Allarmi* del menu indica i verdetti in attesa di decisione.

> **Priorità consigliata a inizio turno:** *Da approvare*, *Richiede un analista*, quindi *Non assegnati* in ordine di severità.

## Filtri e ricerca

- **Severità:** uno o più livelli.
- **Organizzazione:** una singola organizzazione o un pool.
- **Sorgente:** un singolo SIEM.
- **Ricerca:** titolo, numero dell'incidente, account, host, indirizzo, hash.
- **Periodo:** ultime ore, intervallo di date, oppure data e ora esatte.
- **Azzera filtri:** ripristina la visualizzazione completa.

### Pool

Un pool è un raggruppamento di organizzazioni, per esempio *Banche*, utilizzabile come filtro unico. Si crea dal filtro *Organizzazione* con **Nuovo pool** ed è visibile soltanto all'utente che lo ha creato.

## Colonne

| Colonna | Contenuto |
| --- | --- |
| **Severità** | Bordo colorato ed etichetta: Critica, Alta, Media, Bassa |
| **ID** | Numero dell'incidente nel SIEM |
| **Nome allarme** | Titolo, organizzazione, sorgente e numero di occorrenze della serie |
| **Caso** | Caso di appartenenza |
| **Verdetto AI** | Esito, affidabilità ed eventuali elementi mancanti |
| **Stato**, **Assegnato a**, **Età** | Avanzamento, responsabile e tempo trascorso |

La selezione di un'intestazione ordina l'elenco; la selezione di una riga apre l'allarme.

## Operazioni multiple

È possibile selezionare fino a **100** allarmi ed eseguire una delle seguenti operazioni:

- **Avvia indagine**
- **Assegna**, all'utente corrente o a un altro analista. Per l'assegnazione a un altro analista gli allarmi devono appartenere alla stessa organizzazione
- **Chiudi**, con esito e nota comuni

Gli allarmi non modificabili vengono esclusi; al termine è indicato il loro numero.
