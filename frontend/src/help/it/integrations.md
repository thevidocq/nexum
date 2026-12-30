# Integrazioni e Mentis

Le integrazioni completano i log con informazioni su **utenti, dispositivi, autorizzazioni e reputazione**. L'agente le consulta durante l'indagine.

## Integrazioni disponibili

| Tipo | Prodotti | Informazioni consultate |
| --- | --- | --- |
| **Ticketing** | ServiceNow, Jira | Ticket aperti, change e manutenzioni |
| **EDR** | CrowdStrike, Microsoft Defender, Trend Vision One | Dispositivi e alert |
| **Identità** | Microsoft Entra ID | Utente, MFA, rischio, ultimi accessi |
| **Threat intelligence** | VirusTotal, OpenCTI | Reputazione di indirizzi, domini e hash |
| **SOAR** | Playbook di Sentinel, Splunk SOAR, Cortex XSOAR, Google SecOps SOAR, webhook | Elenco dei playbook disponibili |

Ad eccezione dei SOAR, tutte le integrazioni operano in **sola lettura**. L'avvio di un playbook richiede sempre la conferma dell'analista. Lo stato **Esito sconosciuto** indica che la richiesta è stata inviata al SOAR senza ricevere una risposta leggibile: verificare nel SOAR se il playbook è partito prima di avviarlo di nuovo.

## Configurazione

1. Selezionare *Organizzazione › Integrazioni › Aggiungi integrazione* e specificare il tipo.
2. Inserire indirizzo e credenziali di un account **con permessi di sola lettura**.
3. Eseguire **Verifica**.
4. Eseguire **Prova una ricerca** con un dato reale, per esempio un host del cliente, per verificare anche i permessi.

I tipi non presenti nell'elenco devono essere abilitati dal Super amministratore.

## Criteri di priorità

- **Entra ID**, in presenza di numerosi allarmi di accesso: fornisce stato dell'MFA e accessi abituali dell'utente.
- **Threat intelligence**, se le domande sulla reputazione degli indirizzi restano frequentemente aperte.
- **Ticketing**, se una parte rilevante degli allarmi riguarda attività autorizzate: consente di individuare il change corrispondente.

Verso i servizi di threat intelligence esterni sono trasmessi esclusivamente indicatori pubblici: gli indirizzi privati e i nomi interni sono bloccati e la query di un URL viene rimossa. Il nome di un server sotto un dominio pubblico, per esempio `server01.azienda.it`, non viene riconosciuto come interno.

## Mentis

Mentis è la knowledge base con procedure, asset e documenti dei clienti. L'agente la consulta, per esempio, per identificare il proprietario di un server, e riporta i documenti utilizzati.

**Attivazione**

1. In *Impostazioni › Analisi AI › Conoscenza* inserire indirizzo e chiave API di Mentis. La chiave richiede il permesso *Fare domande*.
2. In *Organizzazione › Analisi AI › Conoscenza* selezionare il **Cliente Mentis** corrispondente.

**Disattivazione** per una singola organizzazione: impostare *Cliente Mentis* su *Nessuno*. Le indagini proseguono con il solo modello.

**Rimozione della chiave:** *Rimuovi la chiave*, accanto al campo, elimina la chiave memorizzata al salvataggio.

| Impostazione | Descrizione | Valore predefinito |
| --- | --- | --- |
| **Consultazioni durante lo screening** | Numero massimo di consultazioni per indagine, oltre a quella finale | 5 |
| **Attesa della risposta** | Minuti di attesa prima di proseguire | 10 |

Se Mentis non è raggiungibile, l'indagine prosegue e la condizione è segnalata nella classificazione.
