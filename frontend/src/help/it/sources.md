# Sorgenti

Una sorgente è il SIEM di un'organizzazione. Fornisce gli allarmi, viene interrogata durante le indagini e riceve i commenti approvati.

## Sorgenti supportate e permessi minimi

| Sorgente | Permessi richiesti |
| --- | --- |
| **Microsoft Sentinel** | *Microsoft Sentinel Reader* per gli incidenti, *Log Analytics Reader* per le query, *Microsoft Sentinel Responder* per i commenti |
| **Splunk Enterprise Security** | Ruolo *ess_analyst* con *edit_notable_events*, ricerca sull'indice *notable* e sugli indici di interesse |
| **Google Security Operations** | *Chronicle API Viewer*, oltre a *caseComments.update* e *cases.update* per commenti e chiusura |

Microsoft Sentinel richiede una registrazione applicazione in Entra ID con client secret, Splunk un token di autenticazione, Google una chiave JSON di un service account.

In assenza dei permessi di scrittura acquisizione e indagini restano operative, ma i commenti approvati risultano *Non inviato*.

## Aggiunta di una sorgente

Selezionare *Organizzazione › Sorgenti › Aggiungi sorgente* e compilare i campi seguenti.

| Campo | Indicazioni |
| --- | --- |
| **Nome** | Breve e identificativo, per esempio *BO-SENTINEL*: è riportato nella coda |
| **Intervallo di lettura** | Da 30 secondi a 15 minuti. Valore consigliato: 60 secondi |
| **Severità minima** | Soglia sotto la quale gli incidenti non vengono acquisiti |
| **Primo import: ore indietro** | Fino a 720. Con l'analisi automatica attiva, un periodo esteso avvia un numero elevato di indagini |
| **Importa anche gli incidenti già chiusi** | Da attivare soltanto per il recupero dello storico |
| **Mappatura severità** | Corrispondenza tra i valori del SIEM e le severità di Nexum |

**Verifica connessione** verifica credenziali e permessi e indica quelli mancanti.

## Schede

- **Configurazione:** parametri e credenziali.
- **Esecuzioni:** acquisizioni effettuate, con incidenti letti, nuovi, aggiornati e filtrati.
- **Errori:** risposte di errore del SIEM.
- **Quarantena:** incidenti non validi.
- **Schema:** tabelle interrogabili dall'agente, aggiornate quotidianamente o su richiesta con *Rileggi*.

> Se una tabella esistente nel SIEM risulta assente durante un'indagine, aggiornare l'elenco con **Rileggi** nella scheda *Schema*.

## Disattivazione

Una sorgente disattivata non viene acquisita né interrogata e non riceve gli aggiornamenti approvati. Alla riattivazione, l'acquisizione riprende dall'ultimo punto registrato. Una sorgente con allarmi associati non può essere eliminata.

## Gestione delle credenziali

Le credenziali sono cifrate e non più visualizzabili. Per sostituirle, inserire il nuovo valore; un campo vuoto mantiene quello esistente. È necessario pianificare il rinnovo del **client secret** prima della scadenza, causa più frequente di interruzione dell'acquisizione.
