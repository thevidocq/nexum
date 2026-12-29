# Dall'allarme alla chiusura

Il percorso completo di un allarme, da quando nasce nel SIEM del cliente a quando l'incidente viene chiuso. L'agente AI indaga e propone un verdetto. **La decisione resta all'analista.**

```flow
lanes: Sorgente, Nexum, Agente AI, Analista
alarm 1.1 bell Allarme generato | Nasce nel SIEM del cliente.
read 2.2 download Acquisizione | Nexum legge gli allarmi nuovi e quelli modificati.
group 2.3 layers Duplicati e casi | Riconosce i ripetuti e unisce quelli collegati.
class 3.4 funnel Classificazione | Ipotesi e domande da verificare.
search 3.5 search Ricerca nei log | Query in sola lettura sulla sorgente.
verdict 3.6 file Verdetto proposto | Esito, affidabilità, prove e commento.
check 2.7 shield Verifica del verdetto | Controlla valori e prove citate.
decide 4.8! user Decisione | Approva, modifica o rifiuta.
close 2.9 check-circle Chiusura | L'allarme si chiude con l'esito del verdetto.
update 1.10 refresh Incidente aggiornato | Commento e chiusura nella sorgente.
alarm > read
read > group
group > class
class > search
search > verdict
verdict > check
check > decide
decide > class : Rifiuta
decide > close : Approva
close > update
```

## Passo per passo

| Passo | Cosa succede | Dove si vede |
| --- | --- | --- |
| **Acquisizione** | Nexum legge la sorgente a intervalli regolari. Un allarme già letto viene aggiornato, mai copiato. | *Stato del sistema › Sorgenti* |
| **Duplicati e casi** | Un allarme ripetuto entra nella serie del primo. Allarmi con account, host o IP pubblico in comune formano un caso. | *Allarmi*, *Casi* |
| **Classificazione** | L'agente formula un'ipotesi e scrive le domande a cui i log devono rispondere, al massimo 8. | Scheda *Indagine* |
| **Ricerca nei log** | L'agente interroga la sorgente, solo in lettura ed entro i limiti dei guardrail. | Scheda *Indagine*, *Mostra analisi* |
| **Verdetto proposto** | Esito, affidabilità, prove e commento per la sorgente. | In alto nella pagina dell'allarme |
| **Verifica del verdetto** | Nexum controlla che indirizzi, account e hash citati esistano davvero nei dati. | *Dettagli del verdetto* |
| **Decisione** | L'analista approva, modifica o rifiuta. | Pulsanti sotto il verdetto |
| **Chiusura** | L'allarme si chiude in Nexum e nella sorgente, con il commento approvato. | *Cronologia* |

## Quando parte l'indagine

- **Da sola**, se *Analisi automatica* è attiva e l'allarme ha almeno la severità minima impostata. Di base è spenta.
- **A mano**, con *Avvia* nella pagina dell'allarme o *Avvia indagine* nella coda.

## Tre casi particolari

- **Rifiuti il verdetto.** Il motivo che scrivi può guidare una nuova indagine. Nulla viene inviato alla sorgente.
- **Il verdetto è *Non determinato*.** Approvarlo invia il commento, ma non chiude nulla: la chiusura resta a te.
- **L'approvazione automatica è attiva.** Può riguardare solo verdetti *Benigno* e *Falso positivo* sopra la soglia di affidabilità. Un attacco non viene mai approvato da solo.

Per approfondire: [Come lavora l'agente AI](?topic=flow-agent), [Verdetto e approvazione](?topic=verdict), [Aggiornamento della sorgente](?topic=flow-source-update).
