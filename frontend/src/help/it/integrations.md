# Integrazioni e Mentis

I log dicono cosa è successo. Le integrazioni dicono **chi, su quale dispositivo e se è normale**. L'agente le consulta da solo durante l'indagine.

## Cosa si può collegare

| Tipo | Prodotti | Cosa legge l'agente |
| --- | --- | --- |
| **Ticketing** | ServiceNow, Jira | Ticket aperti, change e manutenzioni |
| **EDR** | CrowdStrike, Microsoft Defender, Trend Vision One | Dispositivi e alert |
| **Identità** | Microsoft Entra ID | Utente, MFA, rischio, ultimi accessi |
| **Threat intelligence** | VirusTotal, OpenCTI | Reputazione di indirizzi, domini e hash |
| **SOAR** | Playbook di Sentinel, Splunk SOAR, Cortex XSOAR, Google SecOps SOAR, webhook | L'elenco dei playbook da avviare |

Tranne i SOAR, sono tutte in **sola lettura**: Nexum non modifica nulla in quei sistemi. Un playbook parte solo se una persona lo conferma.

## Aggiungere un'integrazione

1. *Organizzazione › Integrazioni › Aggiungi integrazione* e scegli il tipo.
2. Inserisci indirizzo e credenziali. Usa un account **con soli permessi di lettura**.
3. Premi **Verifica**.
4. Usa **Prova una ricerca** con un dato reale, per esempio un host del cliente: così controlli anche i permessi.

Se il tipo che cerchi non compare, lo deve abilitare un Super amministratore.

## Quale collegare per prima

- **Entra ID**, se arrivano molti allarmi di accesso: dice se l'utente ha l'MFA e da dove entra di solito.
- **Threat intelligence**, se molte indagini restano aperte su «questo indirizzo è malevolo?».
- **Ticketing**, se molti allarmi sono attività autorizzate: l'agente può trovare il change.

All'esterno l'agente chiede solo la reputazione di indicatori pubblici, mai di nomi o indirizzi interni.

## Mentis

Mentis è la knowledge base: procedure, asset e documenti del cliente. L'agente gli fa domande come «di chi è questo server?» e cita i documenti usati.

**Collegarlo**

1. In *Impostazioni › Analisi AI › Conoscenza* inserisci indirizzo e chiave API di Mentis. La chiave deve avere il permesso *Fare domande*.
2. In *Organizzazione › Analisi AI › Conoscenza* scegli il **Cliente Mentis** corrispondente.

**Scollegarlo** per un solo cliente: imposta *Cliente Mentis* su *Nessuno*. Le indagini proseguono con il solo modello.

| Impostazione | Significato | Valore iniziale |
| --- | --- | --- |
| **Consultazioni durante lo screening** | Quante domande può fare per ogni indagine, oltre a quella finale | 5 |
| **Attesa della risposta** | Quanti minuti aspettare prima di proseguire | 10 |

Se Mentis non risponde, l'indagine continua e la classificazione lo segnala.
