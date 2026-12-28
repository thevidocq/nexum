# Architettura e dati

Di cosa è fatto Nexum e, soprattutto, **quali dati escono** e verso chi.

```flow
lanes: Persone, Servizi Nexum, Dati, Sistemi esterni
person 1.1! user Analista | Dal browser, su computer o telefono.
web 2.2 shield Web | L'unico punto esposto: tutto passa da qui.
api 2.3 activity API | Controlla accessi e permessi, serve le pagine.
db 3.3 file Database | Allarmi, casi, verdetti e registro.
redis 3.4 layers Code | I lavori in attesa: letture, indagini, invii.
timer 2.5 clock Scheduler | Fa partire i lavori all'ora giusta.
worker 2.6 spark Worker | Esegue letture, indagini e invii.
siem 4.7 bell SIEM del cliente | Incidenti, log e commenti.
model 4.8 spark Modello AI | Riceve i dati dell'indagine.
mentis 4.9 file Mentis | Riceve domande, risponde con i documenti.
tools 4.10 plug Integrazioni | EDR, identità, ticket, SOAR.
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

Le frecce mostrano il percorso principale. Anche il worker legge e scrive nel database: la freccia manca solo per chiarezza.

## Cosa arriva al modello AI

| Dato | Arriva? |
| --- | --- |
| Allarme: titolo, descrizione, entità, tattiche | Sì, con i nomi reali di utenti, host e indirizzi |
| Righe complete dei log | **No**, finché è attiva *Protezione dei log grezzi* (lo è di base) |
| Risultati delle query | In sintesi: nomi delle colonne, numero di righe, valori più frequenti |
| Allarmi correlati dello stesso cliente | Sì |
| Risposte di Mentis e delle integrazioni | Sì |
| Dati di altri clienti | **Mai** |
| Credenziali di sorgenti e integrazioni | **Mai** |

L'analista vede sempre le righe lette da una query, nella scheda *Indagine*.

Il modello può essere un servizio esterno (Anthropic, OpenAI, Mistral, Azure OpenAI) oppure uno **ospitato nella propria rete**: in quel caso i dati non escono. La scelta si fa per tenant o per singolo cliente.

## Come sono separati i clienti

- Ogni richiesta è limitata al tenant dell'utente, e il database stesso rifiuta le righe degli altri.
- Un analista vede solo le organizzazioni assegnate.
- Una query legge solo la sorgente del cliente dell'allarme.

## Come sono protetti gli accessi

- Password e secondo fattore, obbligatorio salvo esenzioni registrate.
- Credenziali e chiavi salvate **cifrate** e mai più mostrate.
- Ogni azione è nel [registro](?topic=audit), che non si può modificare.
- Verso i sistemi del cliente Nexum **legge**. Scrive solo il commento e la chiusura approvati, e avvia i playbook confermati da una persona.
