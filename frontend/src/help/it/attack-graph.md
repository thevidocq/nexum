# Attack graph

La ricostruzione dell'attacco **ora per ora**, dalla scheda *Attack graph* di un allarme o di un caso. Nasce insieme al verdetto.

## Come si legge

- **Le colonne sono le ore.** Le ore vuote sono compresse: *+5 h* significa cinque ore senza eventi.
- **Ogni riquadro è un evento:** cosa è successo, quando, su chi, con la tattica MITRE.
- **Le frecce** collegano un evento al precedente che riguarda la stessa entità.

Le frecce le disegna Nexum con una regola, non l'AI. Significano «stessa entità, prima e dopo», **non** «ha causato».

## Lo stato di un evento

| Stato | Significato |
| --- | --- |
| **Confermato** | Un passo dell'indagine contiene i dati che lo mostrano |
| **Sospetto** | L'agente lo ritiene probabile, ma nessun dato lo prova |
| **Escluso** | Un'ipotesi controllata e scartata, elencata a parte |

Un evento che l'agente dichiara confermato senza dati a supporto viene portato a *Sospetto* da Nexum.

Ogni evento riporta il **passo** dell'indagine da cui viene. Aprilo per vedere le righe dei log.

## A cosa serve

- Spiegare in un minuto l'attacco a un collega o al cliente.
- Vedere i **buchi**: tra l'accesso e la cancellazione dei log manca qualcosa?
- Controllare che il riassunto del verdetto rispetti l'ordine degli eventi.

Sul telefono le ore sono una sotto l'altra, senza frecce.

## Se è vuoto

La scheda dice sempre perché: nessuna indagine, indagine in corso, nessun verdetto, oppure nessun evento sospetto. L'ultimo caso è normale per un falso positivo.
