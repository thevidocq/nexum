# Stati ed esiti

## Gli esiti

| Esito | Quando si usa | Esempio |
| --- | --- | --- |
| **Vero positivo – malevolo** | Attacco o compromissione reale | Accesso con password rubata, poi regola di inoltro della posta |
| **Vero positivo – attività autorizzata** | È successo davvero, ed era approvato | Scansione dello scanner aziendale |
| **Benigno** | Comportamento atteso, la regola ha funzionato | Accesso dall'estero di un dipendente in trasferta |
| **Falso positivo** | La regola ha sbagliato: ciò che segnala non è accaduto | La regola interpreta male un campo |
| **Duplicato** | Stesso caso di un altro allarme | Va indicato l'originale |

**Non determinato** non è un esito di chiusura: l'agente lo propone quando i dati non bastano, e la scelta resta a te.

### I dubbi più comuni

- **Autorizzata o benigna?** Se c'è un'autorizzazione (un ticket, un change, un responsabile che conferma) è *autorizzata*. Se è semplicemente normale, è *benigna*.
- **Benigno o falso positivo?** Se il fatto è avvenuto è *benigno*. Se la regola ha segnalato qualcosa che non è avvenuto è *falso positivo*.
- **Un attacco non riuscito?** È *malevolo*: l'intenzione c'era. Scrivi nella nota che è stato bloccato.

Scegliere bene conta: l'agente usa i falsi positivi già chiusi per valutare i prossimi allarmi della stessa regola.

## Gli stati

*Nuovo*, *In serie*, *In carico*, *In attesa dell'organizzazione*, *Escalation*, *Chiuso*. Significato e passaggi sono in [Vita di un allarme](?topic=flow-states).

## Le severità

| Severità | Indicazione |
| --- | --- |
| **Critica** | Danno in corso o imminente: ransomware, controllo di un dominio |
| **Alta** | Compromissione probabile: da guardare subito |
| **Media** | Sospetto da verificare nel turno |
| **Bassa** | Poco probabile o di impatto limitato |

La severità arriva dal SIEM, tradotta con la mappatura della sorgente. Una regola del cliente può alzarla. L'agente può solo **proporne** un'altra.

## Lo stato di un verdetto

| Stato | Significato |
| --- | --- |
| **Da approvare** | Pronto, attende la tua decisione |
| **Richiede un analista** | C'è un dubbio da sciogliere |
| **Nel caso** | Si decide con il verdetto del caso |
| **Approvato**, **Rifiutato** | Già deciso, con nome e ora |
| **Superato** | L'allarme di cui parlava non è più nel caso: va rifatto |
