# Introduzione a Nexum

Nexum è una piattaforma per centri operativi di sicurezza (SOC) che gestiscono più clienti. Acquisisce gli allarmi dai SIEM, li sottopone a un'indagine condotta da un agente AI e presenta all'analista **un verdetto motivato**, da approvare o correggere.

## Obiettivo

Ogni allarme richiede attività ricorrenti: classificazione, interrogazione dei log, ricerca di allarmi correlati, redazione del commento. Nexum le esegue in modo uniforme e tracciato. **La valutazione finale e la decisione restano all'analista.**

## Ciclo operativo

1. Nexum acquisisce gli allarmi dalle sorgenti di ciascun cliente.
2. Riconosce gli allarmi ripetuti e raggruppa in un **caso** quelli correlati.
3. L'**agente AI** formula un'ipotesi, interroga i log in sola lettura e propone un **verdetto** supportato da evidenze.
4. L'**analista** approva, modifica o rifiuta il verdetto.
5. All'approvazione, Nexum riporta il commento sull'incidente del cliente e lo chiude.

Il processo completo è illustrato in [Dall'allarme alla chiusura](?topic=flow-alarm).

## Terminologia essenziale

| Termine | Definizione |
| --- | --- |
| **Tenant** | L'azienda che utilizza Nexum, per esempio un MSSP |
| **Organizzazione** | Un cliente gestito dal tenant |
| **Sorgente** | Il SIEM di un'organizzazione, da cui provengono gli allarmi |
| **Allarme** | Un incidente acquisito da una sorgente |
| **Caso** | Due o più allarmi correlati, gestiti insieme |
| **Indagine** | L'attività dell'agente AI su un allarme o su un caso |
| **Verdetto** | La conclusione proposta: esito, affidabilità, evidenze e commento |

L'elenco completo è nel [Glossario](?topic=glossary).

## Percorsi di lettura

- **Analista:** [Coda allarmi](?topic=queue), quindi [Verdetto e approvazione](?topic=verdict).
- **Amministratore tenant:** [Attivazione di un nuovo cliente](?topic=flow-new-organization), quindi [Guardrail](?topic=guardrails).
- **Risoluzione dei problemi:** [Problemi e soluzioni](?topic=trouble).

La guida mostra a ciascun utente gli argomenti relativi al proprio ruolo.
