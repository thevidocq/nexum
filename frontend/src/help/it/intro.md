# Cos'è Nexum

Nexum raccoglie gli allarmi dai SIEM dei clienti, li fa analizzare da un agente AI e porta all'analista **un verdetto già motivato**, da approvare o correggere.

## Il problema che risolve

Un SOC che segue molti clienti riceve più allarmi di quanti riesca a indagare a fondo. Per ognuno servono le stesse operazioni: capire di cosa si tratta, interrogare i log, cercare allarmi simili, scrivere un commento. Nexum fa questo lavoro e lascia alla persona la parte che conta: **decidere**.

## Come funziona, in breve

1. Nexum legge gli allarmi dalle sorgenti di ogni cliente.
2. Riconosce i ripetuti e unisce in un **caso** quelli collegati.
3. L'**agente AI** formula un'ipotesi, interroga i log in sola lettura e propone un **verdetto** con le prove.
4. L'**analista** approva, modifica o rifiuta.
5. Nexum scrive il commento sull'incidente del cliente e lo chiude.

Il percorso completo, con il disegno, è in [Dall'allarme alla chiusura](?topic=flow-alarm).

## Le parole da conoscere

| Termine | Significato |
| --- | --- |
| **Tenant** | L'azienda che usa Nexum, per esempio un MSSP |
| **Organizzazione** | Un cliente seguito dal tenant |
| **Sorgente** | Il SIEM di un'organizzazione da cui arrivano gli allarmi |
| **Allarme** | Un incidente letto da una sorgente |
| **Caso** | Due o più allarmi che sembrano la stessa storia |
| **Indagine** | Il lavoro dell'agente AI su un allarme o un caso |
| **Verdetto** | La conclusione proposta: esito, affidabilità, prove, commento |

Le altre sono nel [Glossario](?topic=glossary).

## Da dove cominciare

- **Sei un analista?** Leggi [Coda allarmi](?topic=queue), poi [Verdetto e approvazione](?topic=verdict).
- **Amministri il tenant?** Parti da [Nuovo cliente da zero](?topic=flow-new-organization) e [Guardrail](?topic=guardrails).
- **Qualcosa non va?** Vai a [Problemi comuni](?topic=trouble).

Questa guida mostra solo gli argomenti che riguardano il tuo ruolo.
