# Casi

Un caso raggruppa gli allarmi correlati, per esempio quelli relativi allo stesso account compromesso o allo stesso server. L'analista valuta l'insieme e assume **un'unica decisione**.

I criteri di raggruppamento sono descritti in [Creazione di un caso](?topic=flow-case).

## Elenco dei casi

Offre le stesse funzioni della coda allarmi: viste, filtri, ricerca e selezione multipla. La vista **Da verificare** riporta i casi con allarmi raggruppati automaticamente e non ancora confermati.

Il nome del caso è composto dalle entità coinvolte, per esempio *p.bianchi, OSL-PACS01*.

## Pagina del caso

1. **Verdetto proposto:** esito, affidabilità e sintesi dell'insieme degli allarmi.
2. **Composizione del caso:** allarmi suddivisi per gruppo. L'apertura di una riga ne mostra la motivazione.
3. **Commento** destinato agli incidenti nel SIEM.
4. **Schede:** Panoramica, Indagine, Attack graph e Cronologia dell'intero caso.

## Composizione del caso

| Gruppo | Effetto dell'approvazione |
| --- | --- |
| **Correlati** | Chiusura con l'esito del verdetto |
| **Non correlati** | Rimozione dal caso, con il proprio verdetto |
| **Da valutare** | Permanenza nel caso, aperti |
| **Casi collegati** | Nessuno |

La casella accanto a ciascun allarme consente all'analista di modificarne l'inclusione. Riferimento: [Approvazione di un caso](?topic=flow-case-approval).

- **Rilevamenti:** la Panoramica elenca gli allarmi in ordine di tempo, ciascuno con l'esito della propria analisi. La riga del caso è nel punto in cui il caso è stato creato, come in *Mostra analisi*, e ne apre l'analisi; gli allarmi con eventi successivi sono sotto. Il numero e il nome aprono l'allarme; la freccia mostra ruolo, tattiche, stato e il comando *Rimuovi*. *Appartenenza: Da confermare* indica che l'inclusione dell'allarme nel caso non è ancora stata confermata; non riguarda la sua analisi.

## Casi collegati

- **Correlati:** l'indagine ha individuato in un altro caso allarmi riconducibili allo stesso attacco. L'unione è generalmente consigliata.
- **Entità in comune:** i casi condividono un account o un host. La correlazione deve essere valutata dall'analista.

**Unisci** trasferisce gli allarmi nel caso aperto e rende necessario un nuovo verdetto. **Scarta** elimina la proposta, che viene ripresentata soltanto in presenza di un nuovo allarme in comune. L'unione avviene sempre su decisione dell'analista.

## Relazioni

Nella scheda *Panoramica*, accanto a *Entità coinvolte*, il comando **Mostra relazioni** apre il grafo del caso: gli allarmi, le entità che li collegano e i casi collegati (linea tratteggiata). Il bordo di un allarme ha il colore della severità. Il grafo è costruito con i dati degli allarmi, senza richieste al modello. 

Gli allarmi sono a sinistra, in ordine di tempo, con il caso nel punto in cui è stato creato; accanto le entità, a destra i casi collegati (sul telefono, sotto gli allarmi). Le entità comuni a più allarmi sono più grandi, con il numero di allarmi. La selezione di un elemento ne evidenzia i collegamenti. Senza selezione, la scheda sotto il grafo riporta il riepilogo del caso.

Gli elementi si spostano con il trascinamento. **Ripristina vista**, accanto ai comandi di ingrandimento, riporta posizioni, ingrandimento, selezione e casi collegati alla situazione iniziale.

| Selezione | Risultato |
| --- | --- |
| **Caso collegato** | I suoi allarmi compaiono nel grafo, collegati alle entità in comune; una seconda selezione li nasconde |
| **Allarme** o **caso collegato** | Scheda sotto il grafo, con riepilogo, verdetto, data e comando di apertura |
| **Account**, **host** e altre entità | Elenco degli allarmi in cui sono presenti |
| **Indicatore** (indirizzo IP, dominio, URL, hash) | Reputazione e allarmi, sotto il grafo |

La reputazione mostrata è quella già acquisita dalle indagini. *Aggiorna* (*Verifica reputazione*, se non è mai stata richiesta) interroga i servizi di threat intelligence dell'organizzazione e consuma la relativa quota; il nuovo esito non viene salvato. Ai servizi esterni non vengono inviati nomi e indirizzi interni.

## Creazione manuale

1. Selezionare *Casi › Nuovo caso*.
2. Indicare organizzazione, responsabile e, facoltativamente, un nome.
3. Selezionare almeno **due** allarmi aperti della stessa organizzazione.
4. Verificare il riepilogo e selezionare **Crea caso**. L'indagine può essere avviata contestualmente.

Un allarme già associato a un caso deve essere prima rimosso con **Rimuovi**.

## Aggiunta di un allarme a un caso

Nella pagina di un allarme aperto che non appartiene a un caso, **Altro › Aggiungi a un caso** elenca i casi della stessa organizzazione. I primi sono quelli con elementi in comune (account, host, indicatori), anche se chiusi; gli altri casi chiusi si trovano con la ricerca per numero, nome o entità.

- **Caso aperto:** l'allarme entra nel caso e ne segue il verdetto. Il verdetto esistente non lo comprende: il caso va rianalizzato. Con l'analisi automatica attiva la nuova indagine parte da sola.
- **Caso chiuso:** il comando diventa **Riapri e aggiungi**. Il caso viene riaperto con gli allarmi chiusi con il suo esito, indicati prima della conferma.

## Responsabile, stato e chiusura

Presa in carico, assegnazione e cambio di stato si applicano a **tutti** gli allarmi aperti del caso. **Altro › Chiudi con esito** li chiude con lo stesso esito, senza verdetto; la finestra indica gli allarmi non analizzati.

## Stato di verifica

- **Da verificare:** gli allarmi sono stati raggruppati da una regola e non ancora confermati.
- **Confermato:** un verdetto è stato approvato, oppure il caso è stato composto da un analista.
