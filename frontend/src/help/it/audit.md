# Audit log

Il registro di **chi ha fatto cosa e quando**. Non si può modificare né cancellare, nemmeno da un amministratore.

## Cosa registra

- Accessi riusciti, negati e falliti.
- Modifiche a utenti, organizzazioni, sorgenti, integrazioni, impostazioni, guardrail e prompt.
- Azioni su allarmi e casi: presa in carico, chiusura, approvazioni, rifiuti.
- Query eseguite sui dati dei clienti, da chi e su quali tabelle. Il testo e i risultati restano solo nell'indagine.
- Invii alla sorgente e avvii di playbook.

Le azioni automatiche hanno *Sistema* come autore.

## Cercare

Filtra per **autore**, **azione**, **oggetto** ed **esito**, poi premi *Applica*. Premi una riga per vedere i dettagli, con i valori prima e dopo.

| Domanda | Come cercare |
| --- | --- |
| Chi ha cambiato un limite? | Azione: modifica di un guardrail |
| Chi ha approvato questo verdetto? | Oggetto: il numero dell'allarme |
| Qualcuno prova a entrare con un account? | Esito: *Negato* o *Fallito*, autore: l'e-mail |

Per un singolo allarme è più comoda la sua scheda **Cronologia**.

## Esportare

**Esporta CSV** scarica le righe filtrate. Al massimo 50.000 righe, dalla più recente: filtra prima di esportare. È il formato da consegnare a un auditor.

## L'ID richiesta

Aprendo una riga trovi l'**ID richiesta**. Comunicalo a chi gestisce il server: con quello ritrova la stessa operazione nei log tecnici.
