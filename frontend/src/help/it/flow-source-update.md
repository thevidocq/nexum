# Aggiornamento della sorgente

All'approvazione di un verdetto, Nexum riporta il commento sull'incidente del cliente e, se previsto, lo chiude. L'invio è gestito da una coda persistente, che garantisce la consegna anche in caso di indisponibilità temporanea della sorgente.

```flow
lanes: Analista, Nexum, Sorgente
approve 1.1! user Approvazione | Con il commento definitivo.
queue 2.2 file Inserimento in coda | Contestuale all'approvazione.
send 2.3 refresh Invio | Fino a 10 tentativi automatici, a intervalli crescenti.
done 3.4 check-circle Incidente aggiornato | Commento registrato e incidente chiuso.
failed 2.6 alert-triangle Non inviato | Motivo riportato nella pagina e in Cronologia.
again 1.7! user Invia di nuovo | Comando dell'analista, dopo la risoluzione della causa.
approve > queue
queue > send
send > done : Riuscito
send > failed : Non riuscito
failed > again
again > send
```

## Dati inviati

| Sorgente | Commento | Chiusura |
| --- | --- | --- |
| **Microsoft Sentinel** | Sull'incidente, con formattazione | Stato *Closed* con classificazione |
| **Splunk Enterprise Security** | Sul notable, in testo semplice | Stato di chiusura |
| **Google Security Operations** | Sul caso, in testo semplice | Chiusura del caso |

La severità non viene mai inviata. Il commento riporta il testo approvato. Per un caso è preceduto da una riga con il caso e gli incidenti che lo ricevono, visibile prima dell'approvazione. Splunk e Google SecOps non conservano la formattazione e aggiungono il riferimento di Nexum.

## Stato dell'invio

Lo stato è riportato sotto il commento:

- **Nessuna modifica inviata:** verdetto non ancora approvato.
- **Invio in corso:** aggiornamento in coda, di norma per pochi secondi.
- **Tentativo n non riuscito, nuovo tentativo:** ripetizione automatica prevista.
- **Inviato:** operazione completata, con data e ora.
- **Non inviato:** è richiesto un intervento. Dopo la risoluzione della causa, selezionare **Invia di nuovo**.

## Cause di mancato invio

| Causa | Soluzione |
| --- | --- |
| Permessi insufficienti | Assegnare all'account della sorgente i permessi di scrittura indicati in [Sorgenti](?topic=sources) |
| Sorgente disattivata in Nexum | Riattivare la sorgente, quindi selezionare *Invia di nuovo* |
| Incidente non trovato | L'incidente è stato eliminato o unito nel SIEM: nessun ulteriore invio è necessario |

## Autorizzazione all'invio

Il guardrail **Aggiornamento della sorgente** prevede tre modalità:

- **Dopo l'approvazione dell'analista** (predefinita).
- **Automatico per benigni e falsi positivi**, oltre la soglia di affidabilità.
- **Mai:** l'approvazione registra il verdetto e l'aggiornamento del SIEM è a cura dell'analista.
