# Organizzazioni

Un'organizzazione è un cliente. Ha le sue sorgenti, le sue integrazioni, i suoi limiti e i suoi analisti. I dati di due organizzazioni non si mescolano mai.

## Creare un'organizzazione

*Organizzazioni › Nuova organizzazione*. Servono:

- **Nome**, come vuoi vederlo nella coda.
- **Codice**, breve e maiuscolo, per esempio *BO*.
- **Descrizione**, facoltativa.

La sequenza completa è in [Nuovo cliente da zero](?topic=flow-new-organization).

## Le schede

| Scheda | A cosa serve |
| --- | --- |
| **Panoramica** | Dati del cliente e stato delle sorgenti |
| **Sorgenti** | I SIEM da cui arrivano gli allarmi. Vedi [Sorgenti](?topic=sources) |
| **Integrazioni** | EDR, identità, ticket, reputazione, SOAR. Vedi [Integrazioni e Mentis](?topic=integrations) |
| **Analisi AI** | Modello, knowledge base, istruzioni e raggruppamento per questo cliente |
| **Guardrail** | Limiti e regole di questo cliente |

## Cosa eredita dal tenant

Finché non cambi qualcosa, l'organizzazione segue il tenant. Accanto a ogni sezione leggi *Ereditato dal tenant* o *Personalizzato*.

- In **Analisi AI** premi *Personalizza* per una sezione. *Ripristina valori del tenant* torna indietro.
- In **Guardrail** ogni valore si cambia da solo; gli altri continuano a seguire il tenant.

## Disattivare o eliminare

| | Disattivare | Eliminare |
| --- | --- | --- |
| **Quando** | Il cliente è sospeso o in uscita | È stata creata per errore |
| **Effetto** | Niente importazioni né indagini automatiche. Gli allarmi restano e si possono gestire | Sparisce, anche per gli utenti assegnati |
| **Si torna indietro?** | Sì, in ogni momento | No |

Un'organizzazione con sorgenti o allarmi **non si può eliminare**: disattivala.
