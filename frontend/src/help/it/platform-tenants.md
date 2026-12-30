# Tenant e Super amministratori

Funzioni riservate ai Super amministratori. Un tenant corrisponde a un'azienda che utilizza Nexum; i dati dei diversi tenant sono separati.

## Creazione di un tenant

1. Selezionare *Tenant › Nuovo tenant*.
2. Specificare nome, identificativo (lettere minuscole, cifre e trattini) e lingua predefinita.
3. Specificare nome ed e-mail del **primo amministratore tenant**.
4. Copiare il **link di invito** e trasmetterlo tramite un canale sicuro: Nexum non invia e-mail. Il link è valido 72 ore.

La gestione successiva del tenant è a cura del relativo amministratore.

## Amministratori aggiuntivi

La funzione **Invita amministratore**, nella pagina del tenant, consente di aggiungere amministratori e di ripristinare l'accesso quando l'unico amministratore non è disponibile.

La selezione di un amministratore nell'elenco apre la scheda con le azioni sull'account:

- **Disattiva:** l'accesso è revocato immediatamente e le sessioni aperte vengono chiuse. *Riattiva* ripristina l'account.
- **Link per reimpostare la password:** da trasmettere tramite un canale sicuro.
- **Azzera secondo fattore:** al successivo accesso viene richiesta una nuova registrazione.

## Sospensione di un tenant

- Gli utenti del tenant non possono accedere.
- Acquisizioni e indagini automatiche vengono arrestate.
- I dati sono conservati. *Riattiva tenant* ripristina l'operatività.

## Super amministratori

Il primo account viene creato sul server, i successivi da *Super amministratori › Invita utente*. Sono necessari **almeno due** Super amministratori, perché nessuno può azzerare il proprio secondo fattore.

Le stesse azioni sono disponibili per i Super amministratori, tranne che sul proprio account. L'ultimo Super amministratore attivo non può essere disattivato.

I Super amministratori non hanno visibilità sugli allarmi dei tenant. Per l'accesso alle funzioni operative è necessario un account appartenente al tenant.

## Stato della piattaforma

*Stato del sistema* riporta worker, scheduler, database, code e sorgenti di tutti i tenant. In assenza di **istanze attive** del worker, acquisizioni e indagini non vengono eseguite.
