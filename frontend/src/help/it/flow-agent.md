# Come lavora l'agente AI

L'agente segue sempre lo stesso metodo: ipotesi, domande, ricerca, verdetto. Ogni passo resta scritto e si può rileggere.

```flow
lanes: Agente AI, Nexum, Fonti, Mentis
read 1.1 bell Legge l'allarme | Titolo, entità, tattiche e allarmi del caso.
context 4.2 file Contesto del cliente | Procedure e asset, se il cliente ha una knowledge base.
class 1.3 funnel Classificazione | Categoria, ipotesi e domande da verificare.
query 1.4 search Sceglie la ricerca | Una query, un'integrazione o gli allarmi correlati.
limits 2.5 shield Controllo dei limiti | Sola lettura, periodo, tabelle e numero di query.
logs 3.6 activity Log e integrazioni | La sorgente del cliente, EDR, identità, ticket.
result 1.7 spark Valuta i risultati | Risponde alle domande o cerca ancora.
verdict 1.8 file Scrive il verdetto | Esito, affidabilità, prove e commento.
check 2.9 shield Verifica del verdetto | Regole fisse e modello di verifica.
ready 2.10 check-circle Pronto per l'analista | Nella coda, da approvare o da valutare.
read > context
context > class
class > query
query > limits
limits > logs
logs > result
result > query : Altra ricerca
result > verdict
verdict > check
check > verdict : Da correggere
check > ready
```

Senza Mentis l'agente passa direttamente dalla lettura alla classificazione.

## Le tre fasi

### 1. Classificazione

L'agente legge l'allarme e scrive categoria, ipotesi, motivazione e domande. Non fa ancora query. Le domande riguardano solo ciò che i log possono dire.

### 2. Screening

Per rispondere alle domande l'agente può usare:

| Strumento | A cosa serve |
| --- | --- |
| **Query** | Cerca nei log della sorgente del cliente, sempre in sola lettura |
| **Correlazione** | Cerca altri allarmi con lo stesso account, host o indirizzo, ultimi 30 giorni |
| **Lookup** | Legge ticket, dispositivi, utenti e reputazione dalle integrazioni |
| **Consultazione** | Chiede a Mentis procedure e asset del cliente |
| **Guida** | Legge cosa verificare per un'altra minaccia, se ne trova i segni |

### 3. Verdetto

L'agente sceglie **la spiegazione più probabile** e mette il dubbio nell'affidabilità. Usa *Non determinato* solo se mancano i log dell'attività o se due spiegazioni si equivalgono.

## Cosa non può fare

- Chiudere, approvare o inviare qualcosa alla sorgente.
- Scrivere o cancellare dati con una query.
- Leggere i dati di un altro cliente.
- Avviare un playbook: può solo proporlo.
- Cambiare la severità dell'allarme: ne propone una.

## Più indagini insieme

Le indagini girano a gruppi, di base 2 alla volta su tutta la piattaforma. Le altre attendono in ordine di richiesta: *In coda 1 di 5* è la prossima a partire.

L'elenco completo dei limiti è in [Guardrail](?topic=guardrails).
