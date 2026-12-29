# Architettura e trattamento dei dati

Descrive i componenti di Nexum e **i dati trasmessi all'esterno**, con i relativi destinatari.

```flow
lanes: Utenti, Servizi Nexum, Dati, Sistemi esterni
person 1.1! user Utente | Accesso da browser, su computer o dispositivo mobile.
web 2.2 shield Web | Unico punto esposto della piattaforma.
api 2.3 activity API | Autenticazione, permessi e funzioni applicative.
db 3.3 file Database | Allarmi, casi, verdetti e audit log.
timer 2.5 clock Scheduler | Pianificazione delle attività periodiche.
redis 3.4 layers Code | Attività in attesa: acquisizioni, indagini, invii.
worker 2.6 spark Worker | Esecuzione di acquisizioni, indagini e invii.
siem 4.7 bell SIEM del cliente | Incidenti, log e commenti.
model 4.8 spark Modello AI | Dati dell'indagine.
mentis 4.9 file Mentis | Domande e risposte documentate.
tools 4.10 plug Integrazioni | EDR, identità, ticketing, SOAR.
person > web
web > api
api > db
api > redis
timer > redis
redis > worker
worker > siem
worker > model
worker > mentis
worker > tools
```

Il diagramma riporta i flussi principali. Per leggibilità è omesso il collegamento tra worker e database.

## Dati trasmessi al modello AI

| Dato | Trasmesso |
| --- | --- |
| Titolo, descrizione, entità e tattiche dell'allarme | Sì, con i nomi effettivi di utenti, host e indirizzi |
| Righe complete dei log | **No**, con *Protezione dei log grezzi* attiva (impostazione predefinita) |
| Risultati delle query | In forma sintetica: colonne, numero di righe, valori più frequenti |
| Allarmi correlati della stessa organizzazione | Sì |
| Risposte di Mentis e delle integrazioni | Sì |
| Dati di altre organizzazioni | **Mai** |
| Credenziali di sorgenti e integrazioni | **Mai** |

L'analista può sempre consultare le righe restituite da una query, nella scheda *Indagine*.

Il modello può essere un servizio esterno (Anthropic, OpenAI, Mistral, Azure OpenAI) oppure un modello **ospitato nella rete aziendale**: in quest'ultimo caso i dati non lasciano l'infrastruttura. La configurazione è definibile per tenant o per singola organizzazione.

## Separazione dei clienti

- Ogni richiesta è limitata al tenant dell'utente; il controllo è applicato anche a livello di database.
- L'analista ha visibilità soltanto sulle organizzazioni assegnate.
- Una query interroga esclusivamente la sorgente dell'organizzazione a cui appartiene l'allarme.

## Protezione degli accessi

- Autenticazione con password e secondo fattore, obbligatorio salvo esenzioni registrate.
- Credenziali e chiavi API **cifrate** e non più visualizzabili dopo il salvataggio.
- Tracciamento di ogni operazione nell'[audit log](?topic=audit), non modificabile.
- Accesso in **sola lettura** ai sistemi del cliente. Fanno eccezione il commento e la chiusura approvati e i playbook confermati dall'analista.
