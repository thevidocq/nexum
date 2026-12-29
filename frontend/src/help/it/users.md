# Utenti e ruoli

La pagina gestisce gli accessi alla piattaforma e la visibilità sulle organizzazioni. I permessi di ogni ruolo sono descritti in [Ruoli e permessi](?topic=roles).

## Invito di un utente

1. Selezionare *Utenti e ruoli › Invita utente*.
2. Specificare nome, e-mail, ruolo e organizzazioni.
3. Selezionare **Crea invito** e copiare il link generato.
4. Trasmettere il link all'utente tramite un canale sicuro: Nexum non invia e-mail.

Il link è valido 72 ore e utilizzabile una sola volta. Dopo la scadenza è possibile generare un **nuovo link di invito** dalla scheda dell'utente.

## Assegnazione delle organizzazioni

- **Tutte le organizzazioni, anche quelle future:** visibilità sull'intero tenant.
- **Selezione di organizzazioni:** le altre non sono visibili in alcuna pagina, compresi i conteggi.

*Amministratore tenant* e *Responsabile SOC* hanno sempre visibilità completa.

## Operazioni sull'utente

| Operazione | Utilizzo | Effetto |
| --- | --- | --- |
| **Link per reimpostare la password** | Password dimenticata | Link valido 60 minuti. Il secondo fattore resta richiesto |
| **Azzera secondo fattore** | Dispositivo smarrito o sostituito | Nuova configurazione al primo accesso |
| **Disattiva** | Cessazione o assenza prolungata | Accesso revocato, storico conservato |
| **Ritira l'invito** | Invito errato | Link non più valido |

> L'identità del richiedente deve essere **verificata tramite un canale indipendente** prima di azzerare il secondo fattore: è una tecnica frequente di compromissione degli account.

## Cessazione di un utente

1. Individuare nella coda gli allarmi in carico all'utente e riassegnarli con **Assegna**.
2. Disattivare l'utente. Le sessioni attive vengono terminate.

## Secondo fattore

L'autenticazione a due fattori è obbligatoria. È possibile esentare singoli utenti, con una riduzione del livello di protezione. L'esenzione è registrata nell'audit log.
