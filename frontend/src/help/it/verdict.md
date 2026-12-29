# Verdetto e approvazione

Il verdetto è una **proposta**. Diventa effettivo solo quando lo approvi.

## Cosa c'è nel verdetto

| Elemento | Come leggerlo |
| --- | --- |
| **Esito** | Malevolo, attività autorizzata, benigno, falso positivo o *Non determinato*. Vedi [Stati ed esiti](?topic=outcomes) |
| **Affidabilità** | Quanto l'agente è sicuro. Sotto il 50% richiede sempre un analista |
| **n di m con risposta** | A quante domande i log hanno risposto |
| **Categoria** | Il tipo di minaccia |
| **Severità** | Quella che l'agente darebbe: *Media → Alta · aumentata*. **Non** cambia la severità dell'allarme |
| **Riassunto** | Cosa è successo e perché questo esito |
| **Commento** | Il testo che verrà scritto sull'incidente |
| **Dettagli del verdetto** | Motivi di categoria e severità, verifica, modello usato |

## *Da approvare* o *Richiede un analista*

- **Da approvare:** l'agente ha risposto a tutto. Controlla e decidi.
- **Richiede un analista:** c'è un dubbio. Una domanda è rimasta aperta, l'affidabilità è bassa, l'esito non è determinato, oppure una regola del cliente lascia sempre a te la decisione.

## Controlli prima di approvare

1. Il riassunto parla **di questo allarme**?
2. Le prove reggono? Apri in *Indagine* almeno quella decisiva.
3. Le domande *Non concludenti* cambierebbero l'esito?
4. Sai qualcosa che i log non dicono, come una manutenzione in corso?
5. Il commento è corretto per chi lo leggerà nel SIEM?

## Le quattro azioni

| Azione | Effetto |
| --- | --- |
| **Approva e chiudi** | Invia il commento e chiude l'allarme con quell'esito, anche nella sorgente |
| **Modifica** | Cambia il **commento**, poi approvi. L'esito resta quello |
| **Rifiuta** | Non invia nulla. Con *Avvia una nuova indagine considerando questa motivazione* l'agente riparte da ciò che scrivi |
| **Altro › Chiudi con esito** | Chiudi tu con un altro esito, senza il verdetto |

La nota sotto i pulsanti dice sempre **quali incidenti** verranno aggiornati e cosa si chiude.

> **L'esito è sbagliato?** Non approvare modificando il commento: rifiuta e spiega perché, oppure chiudi a mano con l'esito giusto.

## Scrivere un buon motivo di rifiuto

L'agente trasforma ogni punto in una domanda. Scrivi fatti, non giudizi:

- Bene: «10.20.0.5 è lo scanner delle vulnerabilità, gira ogni lunedì alle 2.»
- Poco utile: «Verdetto sbagliato, ricontrolla.»

## La verifica del verdetto

Prima di arrivarti, il verdetto viene controllato: valori inventati, prove inesistenti, affermazioni che nessun passo sostiene. Se restano dubbi leggi *Verifica del verdetto: 1 segnalazione*. Aprila prima di approvare: indica la frase precisa.

## I playbook SOAR

Se il cliente ha un SOAR collegato, sotto il verdetto compare **Playbook SOAR**. Scegli il playbook, premi *Avvia* e conferma. Lo stato passa da *In avvio* ad *Avviato*, con il link.

Un avvio non riuscito **non viene ripetuto da solo**: la richiesta potrebbe essere arrivata comunque. Controlla nel SOAR prima di premere *Avvia di nuovo*.

## Dopo l'approvazione

L'invio parte subito. Come seguirlo è in [Aggiornamento della sorgente](?topic=flow-source-update). Un'approvazione non si annulla: il Responsabile SOC può riaprire l'allarme in Nexum, ma il commento nel SIEM resta.
