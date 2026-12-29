# Impostazioni e dati

Le *Impostazioni* si applicano all'intero tenant e sono suddivise in quattro schede.

| Scheda | Contenuto |
| --- | --- |
| **Generali** | Lingua e tema predefiniti, gestione degli allarmi fermi |
| **Analisi AI** | Modelli e comportamento dell'agente. Riferimento: [Analisi AI](?topic=ai) |
| **Guardrail** | Limiti e controlli. Riferimento: [Guardrail](?topic=guardrails) |
| **Dati** | Eliminazione di allarmi e casi |

## Generali

### Predefiniti per gli utenti

Lingua e tema applicati agli utenti senza preferenze personali. La lingua determina anche quella delle indagini automatiche e dei commenti inviati al SIEM: deve quindi corrispondere a quella utilizzata dai clienti.

### Titolarità ferma

Gestione degli allarmi in carico privi di attività.

- **Segnala come fermo dopo (ore):** inserimento nella vista *Fermi*. Valore predefinito: 4 ore. Il valore 0 disattiva la funzione.
- **Rilascia automaticamente dopo (ore):** rimozione del responsabile. Valore predefinito e consigliato: 0, disattivato. Il rilascio automatico può interrompere la gestione di un allarme ancora seguito da un analista.

## Dati

**Elimina allarmi e casi** è prevista al termine di una fase di prova o su richiesta del cliente.

1. Specificare l'**ambito**: intero tenant o singole organizzazioni.
2. Specificare gli **elementi**: allarmi con le relative indagini, oppure soltanto i casi.
3. Verificare il numero di elementi interessati.
4. Digitare il testo di conferma richiesto.

| Elementi eliminati | Elementi conservati |
| --- | --- |
| Allarmi, indagini, verdetti, cronologia, casi | Impostazioni, organizzazioni, utenti, sorgenti, integrazioni, audit log |

- L'eliminazione degli **allarmi** comporta quella dei casi associati.
- L'eliminazione dei soli **casi** mantiene gli allarmi come singoli.
- Gli incidenti nel SIEM **non vengono modificati**.
- L'agente non dispone più dei falsi positivi precedenti come riferimento.

> **L'operazione è irreversibile.** Se è necessaria una copia dei dati, richiedere preventivamente un backup all'amministratore del server.

Nexum non elimina automaticamente gli allarmi: la conservazione prosegue fino all'eliminazione manuale.
