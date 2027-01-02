# Metodo di indagine dell'agente AI

L'agente applica un metodo costante: ipotesi, domande, ricerca, verdetto. Ogni passo è registrato e consultabile.

```flow
lanes: Agente AI, Nexum, Fonti, Mentis
read 1.1 bell Lettura allarme | Titolo, entità, tattiche e allarmi del caso.
context 4.2 file Contesto del cliente | Procedure e asset, se è disponibile una knowledge base.
class 1.3 funnel Classificazione | Categoria, ipotesi e domande da verificare.
query 1.4 search Scelta della ricerca | Query, integrazione o allarmi correlati.
limits 2.5 shield Controllo dei limiti | Sola lettura, periodo, tabelle e numero di query.
logs 3.6 activity Log e integrazioni | Sorgente del cliente, EDR, identità, ticketing.
result 1.7 spark Analisi dei risultati | Risposta alle domande o nuova ricerca.
verdict 1.8 file Stesura del verdetto | Esito, affidabilità, evidenze e commento.
check 2.9 shield Verifica del verdetto | Regole deterministiche e modello di verifica.
ready 2.10 check-circle Verdetto disponibile | In coda, per la decisione dell'analista.
read > context
context > class
class > query
query > limits
limits > logs
logs > result
result ^> query : Nuova ricerca
result > verdict
verdict > check
check > verdict : Correzione
check > ready
```

In assenza di Mentis, la classificazione segue direttamente la lettura dell'allarme.

## Fasi dell'indagine

### 1. Classificazione

L'agente analizza l'allarme e definisce categoria, ipotesi, motivazione e domande. In questa fase non esegue query. Le domande riguardano esclusivamente elementi verificabili nei log.

### 2. Screening

Per rispondere alle domande l'agente dispone dei seguenti strumenti:

| Strumento | Funzione |
| --- | --- |
| **Query** | Interrogazione dei log della sorgente, in sola lettura |
| **Correlazione** | Ricerca di allarmi con lo stesso account, host o indirizzo negli ultimi 30 giorni |
| **Lookup** | Lettura di ticket, dispositivi, utenti e reputazione dalle integrazioni |
| **Consultazione** | Richiesta a Mentis di procedure e asset del cliente |
| **Linee guida** | Consultazione delle linee guida per un'ulteriore categoria di minaccia |

Prima di proporre un esito malevolo, l'agente cerca una causa legittima: verifica sia le azioni compiute dagli account, dagli host e dalle risorse coinvolti, sia quelle subite, e cerca una modifica di poco precedente che spieghi l'attività. Un attacco è definito *confermato* solo quando i log non lasciano altre spiegazioni ragionevoli, altrimenti *probabile*.

Quando le evidenze mostrano un attacco, l'agente ne cerca l'inizio: ripete le query decisive sui periodi precedenti finché trova tracce. Si ferma a un periodo senza tracce, oppure al termine dei dati della sorgente o delle query disponibili, e riporta nel verdetto l'inizio dell'attacco e il periodo esaminato. Il limite *Intervallo di una query* riguarda la singola query: un periodo più lungo richiede più query.

### 3. Verdetto

L'agente seleziona **la spiegazione più probabile** ed esprime l'incertezza residua nell'affidabilità. L'esito *Non determinato* è previsto soltanto in assenza dei log dell'attività o in presenza di due spiegazioni equivalenti.

Prima della presentazione, il modello di verifica controlla il verdetto e chiede che cosa non è stato cercato, a partire dall'inizio dell'attacco e da una possibile causa legittima. Se manca una ricerca decisiva, l'agente riprende lo screening una volta, con query riservate (*Query per la verifica*, 10 per impostazione predefinita), e sceglie come procedere.

## Operazioni non consentite

- Chiusura di allarmi, approvazione di verdetti e invii alla sorgente.
- Scrittura o cancellazione di dati tramite query.
- Accesso ai dati di altri clienti.
- Avvio di playbook: l'agente può soltanto proporli.
- Modifica della severità dell'allarme: l'agente può soltanto proporla.

## Indagini simultanee

Il numero di indagini in esecuzione contemporanea è definito a livello di piattaforma (valore predefinito: 2). Le successive attendono in ordine di richiesta: *In coda 1 di 5* indica la prossima indagine da eseguire.

L'elenco completo dei limiti è in [Guardrail](?topic=guardrails).
