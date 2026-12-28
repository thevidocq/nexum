# Ruoli e permessi

Il ruolo decide **cosa puoi fare**. Le organizzazioni assegnate decidono **quali clienti vedi**.

| Ruolo | A chi serve | Clienti visibili |
| --- | --- | --- |
| **Super amministratore** | Chi gestisce la piattaforma. Non lavora gli allarmi | Nessuno: gestisce i tenant |
| **Amministratore tenant** | Chi configura clienti, sorgenti, utenti e AI | Tutti |
| **Responsabile SOC** | Chi coordina il turno | Tutti |
| **Analista** | Chi lavora gli allarmi | Quelli assegnati |
| **Sola lettura** | Referenti del cliente e auditor | Quelli assegnati |

## Chi può fare cosa

| Azione | Analista | Responsabile SOC | Amministratore tenant | Sola lettura |
| --- | --- | --- | --- | --- |
| Vedere allarmi e casi | Sì | Sì | Sì | Sì |
| Vedere indagini e verdetti AI | Sì | Sì | Sì | No |
| Prendere in carico, scrivere note | Sì | Sì | Sì | No |
| Avviare indagini, approvare o rifiutare un verdetto | Sì | Sì | Sì | No |
| Eseguire una query *Da approvare* | Sì | Sì | Sì | No |
| Avviare un playbook SOAR | Sì | Sì | Sì | No |
| Chiudere i propri allarmi, o quelli senza responsabile | Sì | Sì | Sì | No |
| Assegnare ad altri | No | Sì | Sì | No |
| Chiudere allarmi di altri | No | Sì | Sì | No |
| Riaprire un allarme chiuso | No | Sì | Sì | No |
| Vedere sorgenti e *Stato del sistema* | Sì | Sì | Sì | No |
| Vedere l'elenco degli utenti | No | Sì | Sì | No |
| Gestire organizzazioni, sorgenti, integrazioni | No | No | Sì | No |
| Gestire utenti, impostazioni, guardrail | No | No | Sì | No |
| Leggere l'audit log | No | No | Sì | No |

Il **Super amministratore** gestisce tenant, modelli condivisi, regole imposte e stato della piattaforma. Non vede gli allarmi dei tenant.

## Regole che valgono per tutti

- Non puoi cambiare il tuo ruolo, i tuoi clienti o il tuo secondo fattore: lo fa un altro amministratore.
- Se ti cambiano ruolo o clienti, le tue sessioni si chiudono e devi accedere di nuovo.
- *Tutte le organizzazioni, anche quelle future* evita di riassegnare l'analista a ogni nuovo cliente.
