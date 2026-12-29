# Attack graph

Rappresenta la ricostruzione **cronologica** dell'attacco per un allarme o un caso. Viene generato insieme al verdetto.

## Lettura del grafico

- **Le colonne corrispondono alle ore.** Gli intervalli senza eventi sono compressi: *+5 h* indica cinque ore senza eventi.
- **Ogni riquadro rappresenta un evento**, con descrizione, ora, entità interessata e tattica MITRE.
- **Le frecce** collegano un evento al precedente relativo alla stessa entità.

Le frecce sono determinate da una regola di Nexum, non dall'agente AI. Indicano una successione temporale sulla stessa entità, **non** un rapporto di causalità.

## Stato degli eventi

| Stato | Significato |
| --- | --- |
| **Confermato** | Evento documentato dai dati di un passo dell'indagine |
| **Sospetto** | Evento ritenuto probabile dall'agente, senza dati a conferma |
| **Escluso** | Ipotesi verificata e scartata, riportata separatamente |

Un evento dichiarato confermato senza dati a supporto viene riclassificato da Nexum come *Sospetto*.

Ogni evento riporta il **passo** dell'indagine di provenienza, da cui è possibile consultare le righe dei log.

## Utilizzo

- Illustrare la dinamica dell'attacco al cliente o al Responsabile SOC.
- Individuare **intervalli non documentati**, per esempio tra un accesso e la cancellazione dei log.
- Verificare la coerenza tra la sintesi del verdetto e la sequenza degli eventi.

Sui dispositivi mobili le ore sono disposte in verticale, senza frecce.

## Assenza di contenuti

La scheda ne indica sempre il motivo: indagine non eseguita, indagine in corso, verdetto assente oppure nessun evento sospetto. Quest'ultima condizione è normale per un falso positivo.
