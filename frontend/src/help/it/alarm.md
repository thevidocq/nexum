# Pagina dell'allarme

Riunisce le informazioni e i comandi necessari alla valutazione di un allarme.

## Intestazione

Riporta titolo, organizzazione, sorgente e numero dell'incidente. **Il numero è un collegamento** all'incidente nel SIEM. Se l'allarme appartiene a un caso, è presente anche il collegamento al caso.

A destra si trovano il comando principale (*Prendi in carico*, *Chiudi con esito* o *Riapri*) e il menu **Altro**.

## Menu Altro

| Gruppo | Comandi |
| --- | --- |
| **Stato** | Metti in attesa dell'organizzazione, Avvia escalation, Riprendi in carico, Chiudi con esito |
| **Assegnazione** | Assegna, Rilascia |
| **Indagine AI** | Avvia di nuovo l'indagine |
| **Occorrenze** | Non fa parte della serie |

Sono mostrati soltanto i comandi consentiti dal ruolo dell'utente e dallo stato dell'allarme.

## Riquadro dell'indagine AI

Si trova sotto i dettagli dell'allarme e riporta, in base all'avanzamento:

- **Avvia**, se non è stata eseguita alcuna indagine. Se l'allarme fa parte di un caso, una finestra chiede che cosa analizzare: *Analisi allarme* avvia la sola analisi dell'allarme, *Intero caso* avvia l'analisi del caso e ne apre la pagina. Gli allarmi già analizzati non vengono analizzati di nuovo.
- **Caso in analisi**, con il collegamento al caso, se ne è in corso l'analisi.
- **Classificazione › Screening › Verdetto**, durante l'indagine, con il comando *Interrompi*.
- **In coda 2 di 5**, se l'indagine è in attesa di esecuzione.
- **Il verdetto proposto**, con i comandi di decisione descritti in [Verdetto e approvazione](?topic=verdict).
- **Il motivo dell'interruzione**, se l'indagine non è riuscita, con il comando *Avvia di nuovo*.

## Schede

| Scheda | Contenuto |
| --- | --- |
| **Panoramica** | Descrizione della rilevazione, tattiche MITRE, entità coinvolte e occorrenze |
| **Indagine** | Ipotesi, domande con risposta e ricerche eseguite dall'agente |
| **Attack graph** | Ricostruzione cronologica dell'attacco |
| **Cronologia** | Registro delle attività, con autore e ora, durata di ciascuna indagine e inserimento delle note |

Il comando **Evento originale**, in *Panoramica*, mostra i dati nel formato ricevuto dal SIEM.

## Relazioni

Nella scheda *Panoramica*, accanto a *Entità coinvolte*, il comando **Mostra relazioni** apre un grafo.

- **Allarme in un caso:** grafo del caso, con l'allarme già selezionato. Descrizione in *Casi*, sezione *Relazioni*.
- **Allarme non in un caso:** l'allarme e le sue entità. Sotto ogni entità è indicato il numero di altri allarmi della stessa organizzazione che la contengono, negli ultimi 30 giorni. Senza selezione, la scheda sotto il grafo riporta il riepilogo dell'allarme.

La selezione di un'entità mostra i suoi allarmi nel grafo e nell'elenco sottostante; una seconda selezione li nasconde. Sono mostrati al massimo 20 allarmi per entità, prima quelli aperti e più severi; **Apri elenco** li apre tutti nella coda. Per un indicatore è presente anche la reputazione.

## Allarmi ripetuti

Un allarme ne ripete un altro quando ha la stessa regola e tutte le entità uguali: account, host, indirizzi, file. Lo stesso allarme su un altro host è un allarme distinto, con la propria analisi. Per un allarme ripetuto la coda riporta una sola riga. La sezione **Occorrenze**, in *Panoramica*, elenca le ripetizioni, che seguono l'indagine del primo allarme e vengono chiuse insieme ad esso.

Se un'occorrenza riguarda un evento distinto, l'analista può separarla con **Altro › Non fa parte della serie**. Nexum la separa automaticamente quando la sorgente le aggiunge un'entità che il primo allarme non ha.

## Chiusura manuale

**Chiudi con esito** richiede un esito e una nota. Si utilizza in assenza di un verdetto o quando la conclusione dell'analista è diversa da quella proposta. La chiusura manuale ha effetto **soltanto in Nexum**: l'incidente nel SIEM viene aggiornato esclusivamente dall'approvazione di un verdetto.

L'esito *Duplicato* richiede l'indicazione dell'allarme originale.
