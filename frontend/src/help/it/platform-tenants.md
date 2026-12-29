# Tenant e Super amministratori

Pagine riservate ai Super amministratori. Un tenant è un'azienda che usa Nexum: i suoi dati sono separati da quelli di ogni altro tenant.

## Creare un tenant

1. *Tenant › Nuovo tenant*.
2. Nome, identificativo (lettere minuscole, cifre e trattini) e lingua predefinita.
3. Nome ed e-mail del **primo tenant admin**.
4. Copia il **link di invito** e invialo tu: Nexum non manda e-mail. Vale 72 ore.

Da quel momento il tenant admin gestisce tutto da solo.

## Altri amministratori di un tenant

Apri il tenant e usa **Invita admin**. Serve anche quando l'unico amministratore ha perso l'accesso.

## Sospendere un tenant

- I suoi utenti non possono più accedere.
- Importazioni e indagini automatiche si fermano.
- I dati restano. *Riattiva tenant* riporta tutto com'era.

## Super amministratori

Il primo si crea sul server, gli altri da *Super admin › Invita utente*. Tienine **almeno due**: nessuno può azzerare il proprio secondo fattore.

Un Super amministratore non vede gli allarmi dei tenant. Per provare le pagine operative serve un utente dentro un tenant.

## Stato della piattaforma

*Stato del sistema* mostra worker, scheduler, database e code, e le sorgenti di ogni tenant. Se **nessuna istanza** del worker risponde, non girano né importazioni né indagini.
