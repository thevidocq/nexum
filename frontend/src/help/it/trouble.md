# Problemi comuni

## Accesso

| Problema | Cosa fare |
| --- | --- |
| Il codice a 6 cifre viene rifiutato | Controlla che **l'ora del telefono** sia automatica. Aspetta il codice successivo: ognuno vale una volta sola |
| Account bloccato | Attendi 15 minuti, oppure chiedi un link per reimpostare la password |
| Il link di invito non funziona | È scaduto o già usato: chiedine uno nuovo |
| Non vedo un cliente | Non è tra le tue organizzazioni: chiedi a un amministratore |
| Non vedo un pulsante | Il tuo ruolo non lo permette, o qualcun altro ha l'allarme in carico |

## Allarmi

| Problema | Cosa controllare |
| --- | --- |
| Non arrivano allarmi | *Stato del sistema › Sorgenti*. Spesso è un client secret scaduto |
| Manca un incidente che vedo nel SIEM | È sotto la severità minima, è già chiuso nel SIEM, oppure è un'**occorrenza**: cerca il suo numero |
| Un allarme non si può chiudere | È un'occorrenza e segue il primo della serie, oppure è in carico a un altro |
| *Qualcun altro ha modificato questo elemento* | Ricarica la pagina e ripeti: un collega è arrivato prima |

## Indagini

| Messaggio | Cosa significa | Chi interviene |
| --- | --- | --- |
| *In coda 3 di 7* | Altre indagini sono prima. Aspetta | Nessuno |
| *Raggiunto il limite orario di analisi* | Troppe indagini nell'ultima ora | Attendi, o un amministratore alza *Analisi all'ora* |
| *L'account del fornitore non ha credito* | Va ricaricato presso il fornitore del modello | Chi paga il modello |
| *Il fornitore del modello ha rifiutato la chiave API* | Chiave scaduta o revocata | Un amministratore, in *Analisi AI › Modello* |
| *Raggiunto il limite di richieste del fornitore* | Troppe richieste insieme | Riprova dopo qualche minuto |
| *Il modello non esiste per questa chiave* | Il nome del modello è cambiato o ritirato | Un amministratore ne sceglie un altro |
| *Mentis non ha risposto entro il tempo* | L'indagine continua lo stesso | Nessuno, se capita di rado |

In ogni caso puoi premere **Avvia di nuovo**: nulla è stato inviato alla sorgente.

## Verdetti

| Problema | Cosa fare |
| --- | --- |
| Troppi verdetti *Richiede un analista* | Leggi quali domande restano aperte: spesso manca un'integrazione, oppure le query sono finite |
| L'agente non sa una cosa ovvia sul cliente | Scrivila nelle *istruzioni di indagine* del cliente |
| Lo stesso allarme ha avuto due esiti diversi | Succede nei casi al limite: conta chi ha le prove più solide. Rifiuta indicando il fatto decisivo |
| *Commento non inviato* | Leggi il motivo, risolvilo, poi **Invia di nuovo**. Vedi [Aggiornamento della sorgente](?topic=flow-source-update) |

## Chiedere aiuto

Comunica sempre:

1. Il numero dell'allarme o del caso.
2. L'**ora** del problema.
3. Il **testo esatto** del messaggio, o una schermata.

Non inviare mai password, codici o chiavi API.
