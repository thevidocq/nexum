# Nuovo cliente da zero

I passi per portare un cliente in Nexum, nell'ordine giusto. Li fa l'Amministratore tenant.

```flow
lanes: Amministratore, Nexum
org 1.1! building Crea l'organizzazione | Nome e codice breve.
source 1.2! plug Aggiunge la sorgente | SIEM, credenziali e severità.
test 2.3 check-circle Test connessione | Credenziali e permessi.
import 2.4 download Primo import | Le ultime ore, quante ne scegli.
tools 1.5! layers Integrazioni | EDR, identità, ticket, reputazione.
mentis 1.6! file Cliente Mentis | Procedure e asset, se usi Mentis.
users 1.7! users Assegna gli analisti | Chi vede questo cliente.
guard 1.8! shield Guardrail e regole | Limiti e regole del cliente.
auto 1.9! spark Analisi automatica | Da quale severità parte da sola.
check 1.10! activity Controllo finale | In Stato del sistema.
org > source
source > test
test > source : Da correggere
test > import
import > tools
tools > mentis
mentis > users
users > guard
guard > auto
auto > check
```

## 1. Crea l'organizzazione

*Organizzazioni › Nuova organizzazione*. Il codice è breve e maiuscolo, per esempio *BO* o *ACME*.

## 2. Aggiungi la sorgente

Nella scheda **Sorgenti** premi *Aggiungi sorgente*, scegli il tipo e inserisci le credenziali. Sotto il modulo trovi i **permessi minimi** da chiedere al cliente. Poi:

- **Severità minima:** sotto questa soglia gli incidenti non vengono importati.
- **Primo import, ore indietro:** quanto recuperare alla prima lettura, fino a 720 ore.
- **Mappatura severità:** controllala subito, cambia come leggerai tutta la coda.

Premi **Test connessione** prima di attivarla.

## 3. Collega gli altri sistemi

Nella scheda **Integrazioni** aggiungi EDR, identità, ticketing e threat intelligence. Non sono obbligatori, ma ogni fonte in più risponde a domande che i soli log lasciano aperte. Usa **Prova una ricerca** per verificarli.

Se usi Mentis, scegli il **Cliente Mentis** in *Analisi AI › Conoscenza*.

## 4. Dai accesso alle persone

In *Utenti e ruoli* assegna l'organizzazione agli analisti. Chi ha *Tutte le organizzazioni* la vede già.

## 5. Imposta limiti e istruzioni

- *Analisi AI › Indagine:* scrivi cosa è normale per questo cliente, per esempio «gli accessi dalla Svizzera sono la filiale di Lugano».
- *Guardrail › Nuova regola:* per i sistemi delicati, per esempio *Domain Controller coinvolto → decide sempre l'analista*.

## 6. Attiva l'analisi automatica

Fallo **per ultimo**, dopo aver guardato qualche verdetto avviato a mano. Parti da *Alta* e scendi quando i risultati ti convincono.

## 7. Controlla

In *Stato del sistema* la sorgente deve essere *Operativa* e il modello AI *Operativo*.
