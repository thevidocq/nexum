# Problemi e soluzioni

## Accesso

| Problema | Soluzione |
| --- | --- |
| Il codice di 6 cifre non viene accettato | Verificare che data e ora del dispositivo siano impostate in automatico. Attendere il codice successivo: ogni codice è utilizzabile una sola volta |
| L'account è bloccato | Attendere 15 minuti o richiedere a un amministratore un link di reimpostazione della password |
| Il link di invito non è valido | Il link è scaduto o già utilizzato: richiederne uno nuovo a un amministratore |
| Un cliente non è visibile | L'organizzazione non è assegnata all'utente: richiederne l'assegnazione a un amministratore |
| Un'operazione non è disponibile | Il ruolo non la consente, oppure l'allarme è in carico a un altro analista |

## Allarmi

| Problema | Verifica |
| --- | --- |
| Non vengono acquisiti nuovi allarmi | *Stato del sistema › Sorgenti*. La causa più frequente è la scadenza del client secret |
| Un incidente presente nel SIEM non compare in Nexum | L'incidente è sotto la severità minima, risulta già chiuso nel SIEM oppure è un'**occorrenza**: ricercarne il numero |
| Un allarme non può essere chiuso | È un'occorrenza e segue il primo allarme della serie, oppure è in carico a un altro analista |
| *Qualcun altro ha modificato questo elemento* | Un altro utente ha modificato l'elemento: ricaricare la pagina e ripetere l'operazione |

## Indagini

| Messaggio | Significato | Intervento |
| --- | --- | --- |
| *In coda 3 di 7* | Altre indagini hanno la precedenza | Nessuno |
| *Raggiunto il limite orario di analisi* | Numero massimo di indagini nell'ultima ora | Attendere, o richiedere all'amministratore l'aumento di *Analisi all'ora* |
| *L'account del fornitore non ha credito* | Credito esaurito presso il fornitore del modello | Ricarica a cura dell'amministratore |
| *Il fornitore del modello ha rifiutato la chiave API* | Chiave scaduta o revocata | Aggiornamento a cura dell'amministratore, in *Analisi AI › Modello* |
| *Raggiunto il limite di richieste del fornitore* | Numero eccessivo di richieste simultanee | Riavviare l'indagine dopo alcuni minuti |
| *Il modello non esiste per questa chiave* | Modello rinominato o ritirato dal fornitore | Selezione di un altro modello a cura dell'amministratore |
| *Il modello non ha risposto in tempo* | Nessuna risposta dal modello, dopo quattro tentativi a intervalli crescenti | Riavviare l'indagine. Se si ripete, verifica del fornitore o del server del modello a cura dell'amministratore |
| *Questo è il verdetto precedente* | Il modello non ha risposto durante la revisione del verdetto: i passi indicati non sono considerati | Riavviare l'indagine prima di decidere |
| *Mentis non ha risposto entro il tempo* | L'indagine prosegue senza il contributo di Mentis | Nessuno, se occasionale |

In tutti i casi l'indagine può essere riavviata con **Avvia di nuovo**: nessun dato è stato inviato alla sorgente.

## Verdetti

| Problema | Soluzione |
| --- | --- |
| Numero elevato di verdetti *Richiede un analista* | Esaminare le domande rimaste aperte: le cause più frequenti sono l'assenza di un'integrazione e il limite di query raggiunto |
| L'agente non considera un'informazione nota sul cliente | Inserirla nelle *istruzioni di indagine* dell'organizzazione |
| Due indagini sullo stesso allarme hanno prodotto esiti diversi | Condizione possibile nei casi limite: confrontare le evidenze e rifiutare il verdetto meno supportato, indicando l'elemento decisivo |
| *Commento non inviato* | Esaminare il motivo indicato, risolvere la causa e selezionare **Invia di nuovo**. Riferimento: [Aggiornamento della sorgente](?topic=flow-source-update) |

## Richiesta di assistenza

La segnalazione deve includere:

1. Numero dell'allarme o del caso.
2. Data e **ora** del problema.
3. **Testo esatto** del messaggio, o una schermata.

Password, codici e chiavi API non devono mai essere inclusi.
