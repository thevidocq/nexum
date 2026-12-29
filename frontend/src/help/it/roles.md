# Ruoli e permessi

Il ruolo determina **le operazioni consentite**. Le organizzazioni assegnate determinano **i clienti visibili**.

| Ruolo | Responsabilità | Clienti visibili |
| --- | --- | --- |
| **Super amministratore** | Gestione della piattaforma. Non gestisce allarmi | Nessuno: amministra i tenant |
| **Amministratore tenant** | Configurazione di clienti, sorgenti, utenti e AI | Tutti |
| **Responsabile SOC** | Coordinamento del turno | Tutti |
| **Analista** | Gestione degli allarmi | Quelli assegnati |
| **Sola lettura** | Consultazione, per referenti del cliente e auditor | Quelli assegnati |

## Matrice dei permessi

| Operazione | Analista | Responsabile SOC | Amministratore tenant | Sola lettura |
| --- | --- | --- | --- | --- |
| Consultare allarmi e casi | Sì | Sì | Sì | Sì |
| Consultare indagini e verdetti AI | Sì | Sì | Sì | No |
| Prendere in carico allarmi, inserire note | Sì | Sì | Sì | No |
| Avviare indagini, approvare o rifiutare un verdetto | Sì | Sì | Sì | No |
| Eseguire una query *Da approvare* | Sì | Sì | Sì | No |
| Avviare un playbook SOAR | Sì | Sì | Sì | No |
| Chiudere gli allarmi propri o senza responsabile | Sì | Sì | Sì | No |
| Assegnare allarmi ad altri analisti | No | Sì | Sì | No |
| Chiudere allarmi in carico ad altri analisti | No | Sì | Sì | No |
| Riaprire un allarme chiuso | No | Sì | Sì | No |
| Consultare sorgenti e *Stato del sistema* | Sì | Sì | Sì | No |
| Consultare l'elenco degli utenti | No | Sì | Sì | No |
| Gestire organizzazioni, sorgenti e integrazioni | No | No | Sì | No |
| Gestire utenti, impostazioni e guardrail | No | No | Sì | No |
| Consultare l'audit log | No | No | Sì | No |

Il **Super amministratore** gestisce tenant, modelli condivisi, regole imposte e stato della piattaforma. Non ha visibilità sugli allarmi dei tenant.

## Regole generali

- Nessun utente può modificare il proprio ruolo, le proprie organizzazioni o il proprio secondo fattore: interviene un altro amministratore.
- La modifica del ruolo o delle organizzazioni termina le sessioni dell'utente, che deve accedere di nuovo.
- L'opzione *Tutte le organizzazioni, anche quelle future* estende automaticamente la visibilità ai nuovi clienti.
