# Dall'allarme alla chiusura

Descrive il processo completo di gestione di un allarme, dalla generazione nel SIEM alla chiusura dell'incidente. L'agente AI conduce l'indagine e propone un verdetto. **La decisione spetta all'analista.**

```flow
lanes: Sorgente, Nexum, Agente AI, Analista
alarm 1.1 bell Allarme generato | Generato dal SIEM del cliente.
read 2.2 download Acquisizione | Lettura degli allarmi nuovi e modificati.
group 2.3 layers Duplicati e casi | Riconoscimento dei ripetuti e raggruppamento dei correlati.
class 3.4 funnel Classificazione | Ipotesi e domande da verificare.
search 3.5 search Ricerca nei log | Query in sola lettura sulla sorgente.
verdict 3.6 file Verdetto proposto | Esito, affidabilità, evidenze e commento.
check 2.7 shield Verifica del verdetto | Controllo dei valori e delle evidenze citate.
decide 4.8! user Decisione | Approvazione, modifica o rifiuto del verdetto.
again 4.4! user Nuova indagine? | Scelta dell'analista, nella finestra di rifiuto.
open 4.2 clock Gestione manuale | L'allarme resta aperto, gestito dall'analista.
close 2.9 check-circle Chiusura | Con l'esito del verdetto approvato.
update 1.10 refresh Incidente aggiornato | Commento e chiusura nella sorgente.
alarm > read
read > group
group > class : Avvio
class > search
search > verdict
verdict > check
check > decide
decide > close : Approva
decide > again : Rifiuta
again > class : Sì
again > open : No
close > update
```

## Fasi del processo

| Fase | Descrizione | Riferimento nell'interfaccia |
| --- | --- | --- |
| **Acquisizione** | Lettura periodica della sorgente. Un allarme già acquisito viene aggiornato, non duplicato | *Stato del sistema › Sorgenti* |
| **Duplicati e casi** | Un allarme ripetuto entra nella serie del primo. Allarmi con account, host o IP pubblico in comune formano un caso | *Allarmi*, *Casi* |
| **Classificazione** | Formulazione dell'ipotesi e delle domande da verificare nei log, fino a 8 | Scheda *Indagine* |
| **Ricerca nei log** | Interrogazione della sorgente in sola lettura, entro i limiti dei guardrail | Scheda *Indagine*, *Mostra analisi* |
| **Verdetto proposto** | Esito, affidabilità, evidenze e commento per la sorgente | Riquadro del verdetto |
| **Verifica del verdetto** | Controllo che indirizzi, account e hash citati siano presenti nei dati | *Dettagli del verdetto* |
| **Decisione** | Approvazione, modifica o rifiuto da parte dell'analista | Comandi sotto il verdetto |
| **Chiusura** | Chiusura dell'allarme in Nexum e nella sorgente, con il commento approvato | *Cronologia* |

## Avvio dell'indagine

- **Automatico**, se *Analisi automatica* è attiva e l'allarme raggiunge la severità minima impostata. L'opzione è disattivata per impostazione predefinita.
- **Manuale**, a cura dell'analista, con *Avvia* nella pagina dell'allarme o *Avvia indagine* nella coda.

## Casi particolari

- **Verdetto rifiutato.** Nessun dato viene inviato alla sorgente. **La nuova indagine non è automatica:** inizia soltanto se l'analista mantiene selezionata l'opzione *Avvia una nuova indagine che consideri questo motivo*. In caso contrario l'allarme resta aperto e viene gestito manualmente.
- **Esito *Non determinato*.** L'approvazione invia il commento ma non chiude l'allarme: la chiusura è a cura dell'analista.
- **Approvazione automatica.** Se configurata, riguarda esclusivamente i verdetti *Benigno* e *Falso positivo* con affidabilità superiore alla soglia. L'approvazione automatica ha gli stessi effetti di quella dell'analista: l'allarme viene chiuso, anche nella sorgente se previsto dal guardrail *Chiusura all'approvazione*. I verdetti malevoli richiedono sempre l'approvazione dell'analista. Un caso con allarmi non analizzati, o con un esito diverso nella propria analisi, attende sempre l'analista.

Approfondimenti: [Metodo di indagine dell'agente AI](?topic=flow-agent), [Verdetto e approvazione](?topic=verdict), [Aggiornamento della sorgente](?topic=flow-source-update).
