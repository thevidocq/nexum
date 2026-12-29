# Pagina dell'allarme

Tutto quello che serve per decidere su un allarme, dall'alto in basso.

## Intestazione

Titolo, cliente, sorgente e numero dell'incidente. **Il numero è un link:** apre l'incidente nel SIEM. Se l'allarme è in un caso, c'è anche il link al caso.

A destra trovi il pulsante principale (*Prendi in carico*, *Chiudi con esito* o *Riapri*) e il menu **Altro**.

## Il menu Altro

| Gruppo | Voci |
| --- | --- |
| **Stato** | Metti in attesa dell'organizzazione, Avvia escalation, Riprendi in carico, Chiudi con esito |
| **Assegnazione** | Assegna, Rilascia |
| **Indagine AI** | Avvia di nuovo l'indagine |
| **Occorrenze** | Non fa parte della serie |

Vedi solo le voci permesse dal tuo ruolo e dallo stato dell'allarme.

## La fascia dell'AI

Sotto i dettagli. Mostra, a seconda del momento:

- **Avvia**, se nessuno ha ancora indagato.
- **Classificazione › Screening › Verdetto**, mentre l'agente lavora, con *Interrompi*.
- **In coda 2 di 5**, se aspetta il suo turno.
- **Il verdetto proposto**, con i pulsanti per decidere. Vedi [Verdetto e approvazione](?topic=verdict).
- **Il motivo**, se l'indagine non è riuscita, con *Avvia di nuovo*.

## Le schede

| Scheda | Contenuto |
| --- | --- |
| **Panoramica** | Descrizione della rilevazione, tattiche MITRE, entità coinvolte, occorrenze, allarmi correlati |
| **Indagine** | Ipotesi, domande con risposta, ogni ricerca fatta dall'agente |
| **Attack graph** | La ricostruzione dell'attacco ora per ora |
| **Cronologia** | Tutto quello che è successo, con autore e ora. Qui aggiungi le note |

**Evento originale**, in *Panoramica*, mostra i dati come li ha mandati il SIEM.

## Le serie

Se lo stesso allarme si ripete, Nexum tiene una sola riga in coda. In *Panoramica* la sezione **Occorrenze** elenca le ripetizioni. Seguono l'indagine del primo e si chiudono con lui.

Se una ripetizione è in realtà un'altra cosa, aprila e scegli **Altro › Non fa parte della serie**: diventa un allarme a sé.

## Chiudere a mano

**Chiudi con esito** chiede un esito e una nota. Usalo quando non c'è un verdetto o quando la tua conclusione è diversa. La chiusura a mano vale **in Nexum**: l'incidente nel SIEM lo aggiorna solo l'approvazione di un verdetto.

Per *Duplicato* devi indicare l'allarme originale.
