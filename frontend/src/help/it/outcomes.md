# Stati ed esiti

## Esiti di chiusura

| Esito | Criterio | Esempio |
| --- | --- | --- |
| **Vero positivo – malevolo** | Attacco o compromissione effettivi | Accesso con credenziali sottratte, seguito da una regola di inoltro della posta |
| **Vero positivo – attività autorizzata** | Attività rilevata correttamente, pianificata o con una causa legittima | Scansione eseguita dallo scanner aziendale |
| **Benigno** | Attività ordinaria dell'account o dell'host, rilevazione corretta | Accesso da un indirizzo usato ogni giorno dall'utente |
| **Falso positivo** | Rilevazione errata: l'evento segnalato non si è verificato | La regola interpreta in modo errato un campo |
| **Duplicato** | Stesso evento di un altro allarme | Richiede l'indicazione dell'allarme originale |

**Non determinato** non è un esito di chiusura. L'agente lo propone quando i dati sono insufficienti: l'esito finale è stabilito dall'analista.

### Criteri di scelta

- **Attività autorizzata o benigno:** conta se l'attività segnalata è abituale per l'account o l'host. Se è fuori dal solito ma ha una causa legittima, oppure è un lavoro organizzato (attività pianificata, strumento aziendale, change), l'esito è *attività autorizzata*. Se è l'attività ordinaria, già presente nei giorni precedenti in misura simile, l'esito è *benigno*. Un indirizzo noto, un dispositivo registrato o l'MFA indicano chi ha agito, non che l'attività sia abituale.
- **Benigno o falso positivo:** se l'evento si è verificato l'esito è *benigno*. Se la regola ha segnalato un evento mai avvenuto l'esito è *falso positivo*.
- **Attacco non riuscito:** l'esito è *malevolo*. La nota di chiusura deve specificare che l'attacco è stato bloccato.

La correttezza dell'esito influisce sulle indagini successive: l'agente considera i falsi positivi già chiusi nella valutazione dei nuovi allarmi della stessa regola.

## Stati dell'allarme

*Nuovo*, *In serie*, *In carico*, *In attesa dell'organizzazione*, *Escalation*, *Chiuso*. Definizioni e transizioni sono in [Ciclo di vita di un allarme](?topic=flow-states).

## Livelli di severità

| Severità | Indicazione |
| --- | --- |
| **Critica** | Danno in corso o imminente: ransomware, controllo di un dominio |
| **Alta** | Compromissione probabile: gestione immediata |
| **Media** | Attività sospetta: verifica entro il turno |
| **Bassa** | Probabilità o impatto limitati |

La severità proviene dal SIEM ed è convertita secondo la mappatura della sorgente. Una regola dell'organizzazione può aumentarla. L'agente può soltanto **proporre** un valore diverso.

## Stati del verdetto

| Stato | Significato |
| --- | --- |
| **Da approvare** | Completo, in attesa della decisione dell'analista |
| **Richiede un analista** | Presenta elementi da approfondire |
| **Nel caso** | La decisione avviene con il verdetto del caso |
| **Approvato**, **Rifiutato** | Decisione registrata, con autore e ora |
| **Superato** | L'allarme di riferimento non appartiene più al caso: è necessaria una nuova analisi |
