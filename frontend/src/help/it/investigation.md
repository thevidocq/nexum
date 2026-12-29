# Indagine AI

Dove leggi **come** l'agente è arrivato al verdetto. Ogni affermazione deve poter essere verificata qui.

## Avviare un'indagine

- **Dalla pagina:** *Avvia*, oppure *Altro › Avvia di nuovo l'indagine*.
- **Dalla coda:** seleziona gli allarmi e premi *Avvia indagine*.
- **Da sola:** se l'analisi automatica è attiva per quel cliente.

Di solito dura da 3 a 7 minuti. Puoi cambiare pagina: continua da sola.

## La scheda Indagine

### Classificazione

L'ipotesi, la motivazione e le **domande**. Accanto a ogni domanda c'è la risposta:

| Risposta | Significato |
| --- | --- |
| **Confermato** | I log dicono di sì |
| **Escluso** | I log dicono di no |
| **Non concludente** | Ha cercato, ma i dati non bastano |
| **Non verificato** | Non ha potuto cercare |

*5 di 7 con risposta* conta solo le prime due.

### Screening

Una riga per ogni ricerca, con la tabella letta, lo scopo e il risultato. La colonna **Nel verdetto** dice dove è stata usata: *Q1* è la prima domanda, *E2* la seconda evidenza.

Premi una riga per vedere il testo della query, il periodo e **le righe trovate**. *Apri in…* lancia la stessa query nel SIEM.

> *0 righe* non vuol dire errore: spesso è la prova che qualcosa **non** è successo.

Le righe *Da approvare* aspettano te: vedi [Query oltre i limiti](?topic=flow-queries).

## Chiedi all'agente

In fondo alla scheda. Scrivi una richiesta in parole normali e l'agente riparte da quello che sa già.

Funziona bene se sei preciso:

- «Controlla se d.riva ha fatto accessi da altri host dopo l'01:00.»
- «L'indirizzo 102.26.16.112 è l'uscita VPN del cliente. Rivaluta.»

La risposta può cambiare il verdetto. In quel caso leggi *Aggiornato dopo la richiesta di…* con il verdetto precedente. Se la richiesta fallisce, il verdetto di prima resta valido.

## Mostra analisi

Una pagina dedicata a cosa è successo dietro le quinte:

- **Mappa:** l'agente al centro e, intorno, chi ha interrogato.
- **Linea del tempo:** quanto è durato ogni scambio. In rosso quelli non riusciti.
- **Registro:** l'elenco completo, con durata e token.

Mentre l'indagine gira, la pagina la segue in diretta.

## Se si ferma

In alto leggi il motivo. I più comuni sono in [Problemi comuni](?topic=trouble). *Interrompi* la ferma a mano: quello che ha già trovato resta leggibile.

## Più indagini sullo stesso allarme

Con *Avvia di nuovo* parte un'indagine nuova, che non vede la precedente. Il selettore *Indagine 2 di 3* permette di rileggerle tutte.
