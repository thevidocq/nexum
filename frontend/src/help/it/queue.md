# Coda allarmi

La pagina di lavoro principale: tutti gli allarmi dei clienti che segui. Si apre come l'avevi lasciata, con vista, filtri e ordine.

## La fascia in alto

Aperti per severità, non assegnati, ricevuti e chiusi nelle ultime 24 ore. Segue i filtri che hai impostato.

## Le viste

| Vista | Cosa mostra |
| --- | --- |
| **Da approvare** | Verdetti pronti: basta la tua decisione |
| **Richiede analista** | Verdetti con un dubbio: domande aperte, affidabilità bassa o una regola del cliente |
| **Indagine non riuscita** | L'agente si è fermato: il motivo è nella pagina dell'allarme |
| **Indagine in corso** | L'agente sta lavorando o è in coda |
| **Aperti**, **Non assegnati**, **Assegnati a me** | Il lavoro da fare |
| **Fermi** | In carico ma non toccati da ore |
| **In attesa dell'organizzazione**, **In escalation** | Fermi per una risposta o coinvolti con il cliente |
| **Chiusi nelle ultime 24 ore**, **Tutti** | Lo storico |

Il numero accanto ad *Allarmi* nel menu conta i verdetti che aspettano una decisione.

> **Da dove iniziare un turno:** *Da approvare*, poi *Richiede analista*, poi *Non assegnati* ordinati per severità.

## Filtri e ricerca

- **Severità:** una o più.
- **Organizzazione:** un cliente, oppure un pool.
- **Sorgente:** un SIEM.
- **Ricerca:** titolo, numero dell'incidente, account, host, indirizzo, hash.
- **Periodo:** ultime ore, intervallo di date, o data e ora precise.
- **Azzera filtri** riporta tutto com'era.

### I pool

Un pool è un gruppo di clienti con un nome, per esempio *Banche*. Si crea nel filtro *Organizzazione* con **Nuovo pool** e lo vedi solo tu. Selezionandolo filtri tutti i suoi clienti insieme.

## Leggere una riga

| Colonna | Significato |
| --- | --- |
| **Severità** | Il bordo colorato e l'etichetta: Critica, Alta, Media, Bassa |
| **ID** | Il numero dell'incidente nel SIEM |
| **Nome allarme** | Con cliente e sorgente sotto, e il numero di occorrenze se è una serie |
| **Caso** | Il caso di cui fa parte |
| **Verdetto AI** | Esito e affidabilità, e cosa manca |
| **Stato**, **Assegnato a**, **Età** | Chi ci lavora e da quanto |

Premi un'intestazione per ordinare, una riga per aprire l'allarme.

## Azioni su più allarmi

Seleziona fino a **100** righe. Nella barra compaiono:

- **Avvia indagine**
- **Assegna**, a te o a un collega. Per un collega gli allarmi devono essere dello stesso cliente
- **Chiudi**, con un esito e una nota uguali per tutti

Quelli che non si possono modificare vengono saltati, e alla fine leggi quanti.
