# Sorgenti

Una sorgente è il SIEM di un cliente. Da qui arrivano gli allarmi, qui l'agente interroga i log, qui torna il commento approvato.

## Sorgenti supportate e permessi minimi

| Sorgente | Permessi da chiedere |
| --- | --- |
| **Microsoft Sentinel** | *Microsoft Sentinel Reader* per gli incidenti, *Log Analytics Reader* per le query, *Microsoft Sentinel Responder* per i commenti |
| **Splunk Enterprise Security** | Ruolo *ess_analyst* con *edit_notable_events*, ricerca sull'indice *notable* e sugli indici da indagare |
| **Google Security Operations** | *Chronicle API Viewer*, più *caseComments.update* e *cases.update* per commenti e chiusura |

Per Sentinel serve una registrazione app in Entra ID con client secret. Per Splunk un token di autenticazione. Per Google una chiave JSON di un service account.

Senza i permessi di scrittura Nexum funziona lo stesso: l'approvazione registra il verdetto, ma il commento risulterà *Non inviato*.

## Aggiungere una sorgente

*Organizzazione › Sorgenti › Aggiungi sorgente*.

| Campo | Consiglio |
| --- | --- |
| **Nome** | Breve e riconoscibile, per esempio *BO-SENTINEL*: compare nella coda |
| **Intervallo di lettura** | Da 30 secondi a 15 minuti. 60 secondi va bene quasi sempre |
| **Severità minima** | Sotto questa soglia gli incidenti non vengono importati |
| **Primo import: ore indietro** | Fino a 720. Attenzione: con l'analisi automatica attiva, un import lungo avvia molte indagini |
| **Importa anche gli incidenti già chiusi** | Utile per lo storico, di solito no |
| **Mappatura severità** | Per ogni valore del SIEM, la severità in Nexum |

Premi **Test connessione**: controlla credenziali e permessi e dice cosa manca.

## Le schede di una sorgente

- **Configurazione**
- **Esecuzioni:** ogni lettura, con incidenti letti, nuovi, aggiornati e filtrati.
- **Errori:** cosa ha risposto il SIEM.
- **Quarantena:** incidenti che non è stato possibile leggere.
- **Schema:** le tabelle che l'agente può interrogare, aggiornate una volta al giorno. *Rileggi* le aggiorna subito.

> Se l'agente dice che una tabella non esiste ma tu sai che c'è, premi **Rileggi** in *Schema*.

## Spegnere una sorgente

Da spenta non viene letta né interrogata, e gli aggiornamenti approvati non partono. Alla riaccensione riprende da dove si era fermata. Una sorgente con allarmi non si può eliminare.

## Le credenziali

Sono cifrate e non vengono più mostrate. Per cambiarle scrivi il nuovo valore; lasciando il campo vuoto resta quello salvato. Segnati la **scadenza del client secret**: è la causa più comune di una sorgente che smette di funzionare.
