# Query oltre i limiti

Ogni query dell'agente passa da due controlli prima di arrivare alla sorgente. Il primo la può **rifiutare**, il secondo la può **mettere in attesa** di un analista.

```flow
lanes: Agente AI, Nexum, Sorgente, Analista
ask 1.1 search Prepara la query | Con lo scopo e il periodo da leggere.
safe 2.2 lock È sicura? | Sola lettura, tabelle esistenti, date precise.
refused 1.4 x Rifiutata | L'agente legge il motivo e la corregge.
limit 2.5 sliders Entro i limiti? | Numero, periodo e tabelle consentite.
wait 4.6! user Da approvare | L'analista la esegue, la modifica o la annulla.
run 3.7 activity Eseguita | La sorgente risponde.
result 1.8 spark Risultato all'agente | Diventa un passo dell'indagine.
ask > safe
safe > refused : No
safe > limit : Sì
limit > wait : No
limit > run : Sì
wait > run : Esegui
run > result
```

## Quando viene rifiutata

- Prova a scrivere, cancellare o inviare dati.
- Usa una tabella che non esiste in quella sorgente.
- Conta il tempo *da adesso*, per esempio «ultime 4 ore». Su un allarme di ieri leggerebbe le ore sbagliate.

Una query rifiutata non arriva mai alla sorgente e **non consuma** il limite.

## Quando attende l'analista

| Motivo mostrato | Guardrail da guardare |
| --- | --- |
| Le query consentite per l'indagine sono esaurite | *Query per indagine* (10) |
| L'intervallo di tempo supera quello consentito | *Intervallo di una query* (168 ore) |
| La tabella non è tra quelle consentite | *Tabelle consentite* (tutte) |
| La policy richiede l'approvazione di ogni query | *Approvazione di ogni query* (spento) |

## Cosa fare con una query *Da approvare*

1. Apri la scheda **Indagine**: le righe *Da approvare* mostrano il testo della query e il motivo.
2. **Esegui** la lancia, **Modifica** permette di correggerla prima, **Annulla** la scarta.
3. Se vuoi che l'agente ne tenga conto nel verdetto, scrivi in **Chiedi all'agente** cosa deve rivalutare.

Contano solo le query riuscite: quelle in errore non consumano il limite. Una richiesta con *Chiedi all'agente* ha un limite tutto suo.

> Se vedi spesso *le query consentite sono esaurite*, chiedi a un amministratore di alzare **Query per indagine**. Più query danno più risposte, ma consumano più token.
