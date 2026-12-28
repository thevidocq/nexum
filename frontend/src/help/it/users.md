# Utenti e ruoli

Chi può entrare e quali clienti vede. Cosa può fare ogni ruolo è in [Ruoli e permessi](?topic=roles).

## Invitare una persona

1. *Utenti e ruoli › Invita utente*.
2. Inserisci nome, e-mail, ruolo e organizzazioni.
3. Premi **Crea invito** e **copia il link**.
4. Invialo tu alla persona: Nexum non manda e-mail.

Il link vale 72 ore e si usa una volta. Se scade, apri l'utente e crea un **nuovo link di invito**.

## Scegliere le organizzazioni

- **Tutte le organizzazioni, anche quelle future:** per chi segue tutto il SOC.
- **Solo alcune:** l'analista non vede gli altri clienti in nessuna pagina, nemmeno nei conteggi.

*Amministratore tenant* e *Responsabile SOC* vedono sempre tutto.

## Le azioni su un utente

| Azione | Quando usarla | Effetto |
| --- | --- | --- |
| **Link per reimpostare la password** | L'ha dimenticata | Vale 60 minuti. Il codice a 6 cifre resta richiesto |
| **Azzera secondo fattore** | Ha perso o cambiato telefono | Lo riconfigura al prossimo accesso |
| **Disattiva** | Lascia il team o è assente a lungo | Non può più entrare, lo storico resta |
| **Ritira l'invito** | Invito sbagliato | Il link smette di funzionare |

> Prima di azzerare un secondo fattore, **verifica l'identità** di chi lo chiede con un altro canale. È la richiesta tipica di chi prova a rubare un account.

## Quando una persona lascia il team

1. Riassegna i suoi allarmi: cercali nella coda e usa **Assegna**.
2. Disattivala. Le sue sessioni terminano.

## Il secondo fattore

È obbligatorio. Si può esentare un singolo utente, ma basterebbe una password rubata per entrare. L'esenzione resta nell'audit log.
