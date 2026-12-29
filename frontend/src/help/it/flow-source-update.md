# Aggiornamento della sorgente

Quando approvi un verdetto, Nexum scrive il commento sull'incidente del cliente e, se previsto, lo chiude. L'invio passa da una coda, così nulla si perde se la sorgente è irraggiungibile.

```flow
lanes: Analista, Nexum, Sorgente
approve 1.1! user Approva | Con il commento, anche modificato.
queue 2.2 file Mette in coda | Insieme all'approvazione, nello stesso momento.
send 2.3 refresh Invia | Fino a 10 tentativi, sempre più distanziati.
done 3.4 check-circle Incidente aggiornato | Commento scritto e incidente chiuso.
failed 2.6 alert-triangle Non inviato | Con il motivo, nella pagina e in Cronologia.
again 1.7! user Invia di nuovo | Dopo aver risolto la causa.
approve > queue
queue > send
send > done : Riuscito
send > failed : Non riuscito
failed > again
again > send
```

## Cosa viene inviato

| Sorgente | Commento | Chiusura |
| --- | --- | --- |
| **Microsoft Sentinel** | Sull'incidente, formattato | Stato *Closed* con la classificazione |
| **Splunk Enterprise Security** | Sul notable, testo semplice | Stato di chiusura |
| **Google Security Operations** | Sul caso, testo semplice | Chiusura del caso |

La severità non viene mai inviata. Il commento è esattamente quello che vedi prima di approvare.

## Lo stato dell'invio

Sotto il commento leggi sempre a che punto è:

- **Nessuna modifica inviata:** il verdetto non è ancora stato approvato.
- **Invio in corso:** è in coda, di solito per pochi secondi.
- **Tentativo n non riuscito, nuovo tentativo:** Nexum riprova da solo.
- **Inviato:** con data e ora.
- **Non inviato:** serve un intervento. Leggi il motivo, risolvilo e premi **Invia di nuovo**.

## Motivi frequenti di *Non inviato*

| Motivo | Cosa fare |
| --- | --- |
| Permessi mancanti | L'account usato dalla sorgente non può scrivere. Vedi i permessi in [Sorgenti](?topic=sources) |
| La sorgente è spenta in Nexum | Riattivala, poi *Invia di nuovo* |
| Incidente non trovato | È stato eliminato o unito nel SIEM: non c'è altro da inviare |

## Chi decide se inviare

Il guardrail **Aggiornamento della sorgente** ha tre valori:

- **Dopo l'approvazione dell'analista** (iniziale).
- **Automatico per benigni e falsi positivi**, sopra una soglia di affidabilità.
- **Mai:** l'approvazione registra il verdetto e l'analista aggiorna il SIEM a mano.
