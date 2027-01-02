# Guardrail

I guardrail comprendono **tutti** i limiti e i controlli applicati all'agente AI e alle azioni automatiche. Sono regole deterministiche applicate dal sistema: l'agente non può eluderle.

La configurazione è disponibile in *Impostazioni › Guardrail*, per l'intero tenant, e in *Organizzazione › Guardrail*, per il singolo cliente.

## Modifica di un valore

1. Selezionare la riga del guardrail per aprirne la configurazione.
2. Modificare il valore e selezionare **Salva**.
3. Verificare le organizzazioni con valori diversi e lo storico delle modifiche, riportati sotto il campo.

*Ripristina predefinito* reimposta il valore predefinito. I guardrail contrassegnati come **Fisso** tutelano i dati o le decisioni dell'analista e non sono modificabili.

Nella pagina dell'organizzazione, la colonna **Interventi, 30 giorni** riporta il numero di attivazioni di ogni guardrail. Un numero elevato segnala l'opportunità di una revisione.

## Verdetto

| Guardrail | Funzione | Predefinito |
| --- | --- | --- |
| **Valori inventati** | Segnala indirizzi, account o hash citati ma assenti dai dati | Attivo |
| **Allarme principale non valutato** | Segnala un verdetto non riferito all'allarme | Attivo |
| **Evidenza senza prova** | Segnala un'evidenza non associata a un passo riuscito | Attivo |
| **Verdetto incompiuto** | Richiede di nuovo un verdetto ancora in lavorazione o mantiene il precedente. Necessita del modello di verifica | Attivo |
| **Affidabilità minima** | Sotto la soglia è richiesta la valutazione dell'analista | 50% |
| **Domande senza risposta** | In presenza di domande aperte è richiesta la valutazione dell'analista | Attivo |
| **Eventi senza dati** | Riclassifica come *Sospetto* un evento non documentato | Fisso |
| **Passi falliti come prova** | Esclude i passi non riusciti dalle evidenze | Fisso |
| **Severità dell'allarme** | L'agente propone la severità, senza modificarla | Fisso |

## Query e dati

| Guardrail | Funzione | Predefinito |
| --- | --- | --- |
| **Sola lettura** | Rifiuta le query di scrittura, cancellazione o invio | Fisso |
| **Dati della sola organizzazione** | Limita le query alla sorgente dell'organizzazione | Fisso |
| **Solo indicatori pubblici** | La threat intelligence esterna non riceve mai indirizzi privati o nomi interni. La query di un URL viene rimossa | Fisso |
| **Periodo riferito all'allarme** | Rifiuta i periodi relativi al momento corrente | Fisso |
| **Query per indagine** | Oltre il limite, la query attende l'analista | 10 |
| **Query per approfondimento** | Limite per ogni richiesta con *Chiedi all'agente* | 10 |
| **Query per la verifica** | Riservate alle ricerche mancanti segnalate dalla verifica del verdetto, in aggiunta al limite dell'indagine. Con 0 la ricerca mancante è solo segnalata | 10 |
| **Intervallo di una query** | Periodo massimo interrogabile | 168 ore |
| **Tabelle consentite** | Le query su altre tabelle attendono l'analista | Tutte |
| **Approvazione di ogni query** | Ogni query attende l'analista | Disattivato |
| **Righe per query** | Numero massimo di righe lette | 5000 |
| **Protezione dei log grezzi** | Trasmette al modello i valori più frequenti, non le righe | Attivo |
| **Esclusione dal modello linguistico** | Esclude gli allarmi dell'organizzazione dall'analisi AI: nessuna indagine viene avviata e nessun dato va al modello. Disponibile solo a livello di organizzazione | Disattivato |
| **Righe inviate al modello** | Applicato quando i log grezzi sono condivisi | 50 |
| **Turni dell'agente** | Oltre il limite l'agente deve formulare il verdetto. Si applica il valore minore tra questo e le *Query per indagine* più 6 | 40 |
| **Ricerca di allarmi correlati** | Periodo considerato | 30 giorni |
| **Falsi positivi già noti** | Periodo considerato per la stessa regola | 90 giorni |

## Azioni

| Guardrail | Funzione | Predefinito |
| --- | --- | --- |
| **Aggiornamento della sorgente** | Autorizzazione all'invio | Dopo l'approvazione |
| **Soglia dell'approvazione automatica** | Affidabilità minima per l'invio automatico | 90% |
| **Dati letti dai log** | Esclude l'approvazione automatica in assenza di log consultati | Attivo |
| **Verifica eseguita** | Esclude l'approvazione automatica se la verifica non è riuscita | Attivo |
| **Allarmi del caso analizzati** | Esclude l'approvazione automatica se un allarme del caso non è stato analizzato o ha un esito diverso nella propria analisi | Attivo |
| **Ambito dell'approvazione automatica** | Solo verdetti benigni e falsi positivi | Fisso |
| **Chiusura all'approvazione** | In Nexum e nella sorgente, solo in Nexum, oppure nessuna | Entrambi |
| **Chiusura dei duplicati** | Stesse opzioni, per gli allarmi ripetuti | Entrambi |
| **Verdetto in attesa** | Un'analisi automatica non sostituisce un verdetto in attesa di decisione | Fisso |
| **Avvio dei playbook** | L'agente propone, l'analista avvia | Fisso |

## Casi

| Guardrail | Funzione | Predefinito |
| --- | --- | --- |
| **Valori troppo comuni** | Esclude dal raggruppamento i valori presenti negli allarmi di un numero superiore di regole diverse | 15 |
| **Allarmi per caso** | Oltre il limite viene creato un caso collegato | 30 |
| **Analisi per caso** | Indagini individuali prima del verdetto | 8 |
| **Collegamenti provati** | Un allarme è correlato solo se un passo riuscito dell'indagine ne dimostra il legame; altrimenti resta *Da valutare* | Attivo |
| **Minaccia principale del caso** | Riferisce il verdetto alla minaccia più grave | Attivo |
| **Allarmi esclusi dal verdetto** | Uscita dal caso all'approvazione | Attivo |
| **Duplicati da un altro indirizzo** | Un IP pubblico diverso genera un allarme distinto | Attivo |
| **Valore ricorrente nel tuning** | Quota minima di falsi positivi con lo stesso valore | 60% |
| **Indirizzi IP privati** | Esclusi dal raggruppamento | Fisso |
| **Unione di casi** | Solo su conferma dell'analista | Fisso |

## Consumi

| Guardrail | Funzione | Predefinito |
| --- | --- | --- |
| **Lunghezza della risposta** | Interrompe una risposta del modello che raggiunge il limite impostato nella scheda del modello | Automatica, fino a 64.000 token |
| **Analisi all'ora** | Oltre il limite la richiesta di un analista è rifiutata; le indagini automatiche attendono in coda, fino a 24 ore | 30 |
| **Token al giorno** | Oltre il limite la richiesta di un analista è rifiutata; le indagini automatiche attendono in coda, fino a 24 ore | Nessun limite |

## Regole dell'organizzazione

Si definiscono in *Organizzazione › Guardrail › Nuova regola*. Ogni regola associa una o più **condizioni** a un **effetto**.

| Condizioni (tutte richieste) | Effetti disponibili |
| --- | --- |
| Host, account, indirizzo o rete, regola di rilevazione, severità, esito del verdetto | Decide sempre l'analista · Severità almeno… · Non avviare l'indagine in automatico · Non trattare come duplicato |

Prima della creazione è indicato **il numero di allarmi interessati** negli ultimi 30 giorni. Le regole possono soltanto rendere il comportamento più restrittivo: nessuna può approvare, chiudere o inviare.

**Esempi**

- *Host inizia con DC-* → severità almeno Alta, decide sempre l'analista.
- *Account è uno di ceo, cfo* → decide sempre l'analista.
- *Regola di rilevazione contiene Test* → non avviare l'indagine in automatico.

## Interventi consigliati

| Condizione | Guardrail da valutare |
| --- | --- |
| Numerose query *Da approvare* | *Query per indagine* |
| Approvazione sistematica dei falsi positivi | *Aggiornamento della sorgente*, in modalità automatica con soglia elevata |
| Aumento dei costi | *Analisi all'ora*, *Analisi per caso*, *Token al giorno* |
| Raggruppamento di allarmi non correlati | *Valori troppo comuni* |
