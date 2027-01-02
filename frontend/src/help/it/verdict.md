# Verdetto e approvazione

Il verdetto è una **proposta** dell'agente AI. Diventa effettivo soltanto con l'approvazione dell'analista, salvo l'approvazione automatica dei verdetti benigni, se configurata nei guardrail.

## Contenuto del verdetto

| Elemento | Descrizione |
| --- | --- |
| **Esito** | Malevolo, attività autorizzata, benigno, falso positivo o *Non determinato*. Riferimento: [Stati ed esiti](?topic=outcomes) |
| **Affidabilità** | Grado di certezza dell'agente. Sotto il 50% è sempre richiesta la valutazione di un analista |
| **n di m con risposta** | Numero di domande a cui i log hanno fornito risposta |
| **Categoria** | Tipologia di minaccia |
| **Severità** | Severità proposta, per esempio *Media → Alta · aumentata*. La severità dell'allarme **non** viene modificata |
| **Sintesi** | Ricostruzione dell'evento e motivazione dell'esito |
| **Commento** | Testo destinato all'incidente nel SIEM |
| **Modello** | Modello che ha scritto l'analisi |
| **Dettagli del verdetto** | Motivazione di categoria e severità, verifica e relativo modello, prompt personalizzati |

## *Da approvare* e *Richiede un analista*

- **Da approvare:** tutte le domande hanno ricevuto risposta. Il verdetto è pronto per la decisione.
- **Richiede un analista:** sono presenti domande aperte, affidabilità ridotta, un esito non determinato oppure una regola dell'organizzazione che riserva la decisione all'analista.

## Verifiche prima dell'approvazione

1. La sintesi si riferisce all'**allarme in esame**.
2. L'evidenza decisiva, consultabile in *Indagine*, supporta l'esito.
3. Le domande *Non concludenti* non sono tali da modificare l'esito.
4. Non risultano informazioni assenti dai log, come una manutenzione in corso.
5. Il commento è adeguato alla pubblicazione nel SIEM del cliente.

## Decisioni disponibili

| Comando | Effetto |
| --- | --- |
| **Approva e chiudi** | Invio del commento e chiusura dell'allarme con l'esito proposto, anche nella sorgente |
| **Modifica** | Modifica del **commento** prima dell'approvazione. L'esito resta invariato |
| **Rifiuta** | Rifiuto con motivazione obbligatoria. Nessun invio alla sorgente |
| **Altro › Chiudi con esito** | Chiusura manuale con un esito diverso, senza utilizzare il verdetto |

La nota sotto i comandi elenca **gli incidenti** che verranno aggiornati e chiusi.

L'approvazione è consentita a ogni analista, anche per un allarme in carico a un altro: la cronologia e il registro di audit riportano chi ha approvato.

> **Se l'esito non è corretto**, il verdetto deve essere rifiutato o l'allarme chiuso manualmente. La sola modifica del commento non cambia l'esito.

## Rifiuto di un verdetto

La finestra di rifiuto richiede la motivazione e propone l'opzione *Avvia una nuova indagine che consideri questo motivo*, selezionata all'apertura. **La scelta spetta all'analista:**

- **Opzione selezionata:** inizia una nuova indagine, dalla classificazione. Ogni punto della motivazione diventa una domanda da verificare.
- **Opzione non selezionata:** il verdetto resta rifiutato, l'allarme resta aperto e viene gestito manualmente.

La motivazione deve riportare elementi verificabili:

- Efficace: «10.20.0.5 è lo scanner delle vulnerabilità, attivo ogni lunedì alle 02:00.»
- Non efficace: «Verdetto errato, ricontrollare.»

## Verifica del verdetto

Prima della presentazione all'analista, il verdetto è sottoposto a controlli su valori inesistenti, evidenze non documentate e affermazioni non supportate. La verifica comprende tutto ciò che è mostrato all'analista: verdetto, commento, evidenze, raccomandazioni, risposte alle domande e classificazione. Segnala inoltre le domande rimaste aperte benché i dati contengano la risposta e le parole in un'altra lingua. Chiede inoltre che cosa non è stato cercato: se una traccia che potrebbe cambiare il verdetto è rimasta senza ricerca, l'indagine riprende una volta prima della presentazione del verdetto. Un verdetto che si dichiara ancora in lavorazione viene richiesto di nuovo; se resta incompiuto, è mantenuto il precedente e decide l'analista. Le tracce ancora aperte sono elencate tra le imprecisioni minori. Le criticità residue sono riportate come *Verifica del verdetto: 1 segnalazione*, con l'indicazione del passaggio interessato, e devono essere esaminate prima dell'approvazione.

Se il modello di verifica non risponde, il verdetto riporta un **avviso giallo**: sono state applicate soltanto le regole fisse e il contenuto deve essere controllato dall'analista.

## Playbook SOAR

Se l'organizzazione dispone di un SOAR integrato, sotto il verdetto è disponibile la sezione **Playbook SOAR**. L'analista seleziona il playbook, sceglie *Avvia* e conferma. Lo stato passa da *In avvio* ad *Avviato*, con il collegamento all'esecuzione.

Un avvio non riuscito **non viene ripetuto automaticamente**, perché la richiesta potrebbe essere stata comunque ricevuta. È necessario verificare nel SOAR prima di selezionare *Avvia di nuovo*.

## Dopo l'approvazione

L'invio alla sorgente è immediato. Il relativo stato è descritto in [Aggiornamento della sorgente](?topic=flow-source-update). L'approvazione non è annullabile: il Responsabile SOC può riaprire l'allarme in Nexum, ma il commento resta nel SIEM.
