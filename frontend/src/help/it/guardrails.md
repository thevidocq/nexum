# Guardrail

I guardrail sono **tutti** i limiti e i controlli applicati all'agente AI e alle azioni automatiche. Sono regole fisse del programma, non richieste al modello: l'agente non può aggirarle.

Si trovano in *Impostazioni › Guardrail* (valori per tutti i clienti) e in *Organizzazione › Guardrail* (valori per un cliente).

## Cambiare un valore

1. Premi la riga: si apre sul posto.
2. Cambia il valore e premi **Salva**.
3. Sotto vedi chi ha un valore diverso e lo storico delle modifiche.

*Ripristina default* torna al valore iniziale. Un guardrail **Fisso** protegge i dati o le decisioni dell'analista e non si può spegnere.

Nella pagina di un cliente la colonna **Interventi, 30 giorni** mostra quante volte ogni guardrail è scattato. Se uno scatta di continuo, vale la pena guardarlo.

## Verdetto

| Guardrail | Cosa fa | Iniziale |
| --- | --- | --- |
| **Valori inventati** | Segnala un indirizzo, account o hash citato ma assente dai dati | Attivo |
| **Allarme principale non valutato** | Segnala un verdetto che non parla dell'allarme | Attivo |
| **Evidenza senza prova** | Segnala una prova che non cita un passo riuscito | Attivo |
| **Affidabilità minima** | Sotto la soglia serve l'analista | 50% |
| **Domande senza risposta** | Con una domanda aperta serve l'analista | Attivo |
| **Eventi senza dati** | Un evento senza dati diventa *Sospetto* | Fisso |
| **Passi falliti come prova** | Un passo fallito non si può citare | Fisso |
| **Severità dell'allarme** | L'agente la propone, non la cambia | Fisso |

## Query e dati

| Guardrail | Cosa fa | Iniziale |
| --- | --- | --- |
| **Sola lettura** | Rifiuta query che scrivono, cancellano o inviano | Fisso |
| **Dati della sola organizzazione** | Una query legge solo la sorgente del cliente | Fisso |
| **Periodo riferito all'allarme** | Rifiuta periodi contati da adesso | Fisso |
| **Query per indagine** | Oltre il numero la query attende l'analista | 10 |
| **Query per approfondimento** | Lo stesso, per ogni *Chiedi all'agente* | 10 |
| **Intervallo di una query** | Periodo massimo che una query può leggere | 168 ore |
| **Tabelle consentite** | Le altre attendono l'analista | Tutte |
| **Approvazione di ogni query** | Ogni query attende l'analista | Spento |
| **Righe per query** | Righe lette al massimo | 5000 |
| **Protezione dei log grezzi** | Al modello arrivano i valori più frequenti, non le righe | Attivo |
| **Esclusione dal modello linguistico** | Gli allarmi del cliente non vanno al modello. Solo nella pagina del cliente | Spento |
| **Righe inviate al modello** | Se i log grezzi sono condivisi | 50 |
| **Turni dell'agente** | Oltre, deve concludere con un verdetto | 40 |
| **Ricerca di allarmi correlati** | Quanto indietro cerca | 30 giorni |
| **Falsi positivi già noti** | Quanto indietro riceve quelli della stessa regola | 90 giorni |

## Azioni

| Guardrail | Cosa fa | Iniziale |
| --- | --- | --- |
| **Aggiornamento della sorgente** | Chi autorizza l'invio | Dopo l'approvazione |
| **Soglia dell'approvazione automatica** | Affidabilità minima, se l'invio è automatico | 90% |
| **Dati letti dai log** | Niente approvazione automatica senza aver letto log | Attivo |
| **Verifica eseguita** | Niente approvazione automatica se la verifica non è riuscita | Attivo |
| **Ambito dell'approvazione automatica** | Solo benigni e falsi positivi | Fisso |
| **Chiusura all'approvazione** | In Nexum e sulla sorgente, solo in Nexum, o no | Entrambi |
| **Chiusura dei duplicati** | Lo stesso, per gli allarmi ripetuti | Entrambi |
| **Verdetto in attesa** | Un'analisi automatica non sostituisce un verdetto che attende te | Fisso |
| **Avvio dei playbook** | L'agente li propone, li avvia una persona | Fisso |

## Casi

| Guardrail | Cosa fa | Iniziale |
| --- | --- | --- |
| **Valori troppo comuni** | Un valore in più allarmi di così non unisce | 15 |
| **Allarmi per caso** | Oltre, si apre un caso collegato | 30 |
| **Analisi per caso** | Indagini degli allarmi prima del verdetto | 8 |
| **Minaccia principale del caso** | Il verdetto riguarda la più grave | Attivo |
| **Allarmi esclusi dal verdetto** | All'approvazione escono dal caso | Attivo |
| **Duplicati da un altro indirizzo** | Un altro IP pubblico è un allarme a sé | Attivo |
| **Valore ricorrente nel tuning** | Quota di falsi positivi con lo stesso valore | 60% |
| **Indirizzi IP privati** | Non uniscono allarmi | Fisso |
| **Unione di casi** | Solo su conferma dell'analista | Fisso |

## Consumi

| Guardrail | Cosa fa | Iniziale |
| --- | --- | --- |
| **Analisi all'ora** | Oltre, l'indagine non parte | 30 |
| **Token al giorno** | Oltre, l'indagine non parte | Nessun limite |

## Le regole di un cliente

In *Organizzazione › Guardrail › Nuova regola*. Una regola dice: **quando** succede questo, **allora** fai così.

| Quando (tutte le condizioni) | Allora |
| --- | --- |
| Host, account, indirizzo o rete, regola di rilevazione, severità, esito del verdetto | Decide sempre l'analista · Severità almeno… · Non avviare l'indagine in automatico · Non trattare come duplicato |

Prima di crearla leggi **quanti allarmi avrebbe toccato** negli ultimi 30 giorni. Una regola rende Nexum più prudente, mai meno: nessuna può approvare, chiudere o inviare.

**Esempi utili**

- *Host inizia con DC-* → severità almeno Alta, decide sempre l'analista.
- *Account è uno di ceo, cfo* → decide sempre l'analista.
- *Regola di rilevazione contiene Test* → non avviare l'indagine in automatico.

## Quale valore cambiare

| Se noti che… | Guarda |
| --- | --- |
| Molte query restano *Da approvare* | *Query per indagine* |
| Gli analisti approvano quasi sempre i falsi positivi | *Aggiornamento della sorgente*, automatico con soglia alta |
| I costi crescono | *Analisi all'ora*, *Analisi per caso*, *Token al giorno* |
| Si uniscono allarmi che non c'entrano | *Valori troppo comuni* |
