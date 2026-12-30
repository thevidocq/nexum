# Audit log

Registra **autore, operazione e data** di ogni attività rilevante. Le registrazioni non possono essere modificate né eliminate, nemmeno dagli amministratori.

## Eventi registrati

- Accessi riusciti, negati e falliti.
- Modifiche a utenti, organizzazioni, sorgenti, integrazioni, impostazioni, guardrail e prompt.
- Operazioni su allarmi e casi: presa in carico, chiusura, approvazione, rifiuto.
- Query eseguite sui dati dei clienti, con autore e tabelle interrogate. Testo e risultati sono conservati soltanto nell'indagine.
- Aggiornamenti delle sorgenti e avvii di playbook.

Le operazioni automatiche riportano *Sistema* come autore.

## Ricerca

I filtri disponibili sono **autore**, **azione**, **oggetto** ed **esito**, da confermare con *Applica*. L'apertura di una riga mostra i dettagli e i valori precedenti e successivi alla modifica.

| Verifica | Filtro |
| --- | --- |
| Modifica di un limite | Azione: modifica di un guardrail |
| Approvazione di un verdetto | Oggetto: numero dell'allarme |
| Tentativi di accesso a un account | Esito: *Negato* o *Non riuscito*. Autore: e-mail dell'account |

Per la storia di un singolo allarme è disponibile la relativa scheda **Cronologia**.

## Esportazione

**Esporta CSV** genera un file con le righe filtrate, fino a 50.000, a partire dalla più recente. Il formato è adatto alla consegna in sede di audit.

## ID richiesta

Il dettaglio di ogni registrazione riporta un **ID richiesta**, che consente all'amministratore del server di individuare la stessa operazione nei log tecnici.
