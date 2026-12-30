# Attivazione di un nuovo cliente

Descrive le attività necessarie all'attivazione di un cliente, nell'ordine consigliato. La procedura è a cura dell'Amministratore tenant.

```flow
lanes: Amministratore, Nexum
org 1.1! building Organizzazione | Nome e codice identificativo.
source 1.2! plug Sorgente | SIEM, credenziali e severità.
test 2.3 check-circle Verifica connessione | Credenziali e permessi.
import 2.4 download Prima acquisizione | Per il numero di ore configurato.
tools 1.5! layers Integrazioni | EDR, identità, ticketing, threat intelligence.
mentis 1.6! file Cliente Mentis | Procedure e asset, se Mentis è in uso.
users 1.7! users Assegnazione analisti | Utenti abilitati all'organizzazione.
guard 1.8! shield Guardrail e regole | Limiti e regole dell'organizzazione.
auto 1.9! spark Analisi automatica | Con la severità minima scelta.
check 1.10! activity Controllo finale | In Stato del sistema.
org > source
source > test
test > source : Correzione
test > import
import > tools
tools > mentis
mentis > users
users > guard
guard > auto
auto > check
```

## 1. Creazione dell'organizzazione

Selezionare *Organizzazioni › Nuova organizzazione*. Il codice deve essere breve e in maiuscolo, per esempio *BO* o *ACME*.

## 2. Configurazione della sorgente

Nella scheda **Sorgenti** selezionare *Aggiungi sorgente*, specificare il tipo e inserire le credenziali. I **permessi minimi** da richiedere al cliente sono elencati sotto il modulo. Parametri principali:

- **Severità minima:** soglia sotto la quale gli incidenti non vengono acquisiti.
- **Primo import, ore indietro:** periodo da recuperare alla prima acquisizione, fino a 720 ore.
- **Mappatura severità:** da verificare prima dell'attivazione, perché determina la severità di tutti gli allarmi.

Eseguire **Verifica connessione** prima di attivare la sorgente.

## 3. Integrazioni

Nella scheda **Integrazioni** configurare EDR, identità, ticketing e threat intelligence. Le integrazioni sono facoltative, ma forniscono elementi non presenti nei log. La funzione **Prova una ricerca** ne verifica il funzionamento.

Se Mentis è in uso, selezionare il **Cliente Mentis** in *Analisi AI › Conoscenza*.

## 4. Assegnazione degli analisti

In *Utenti e ruoli* associare l'organizzazione agli analisti. Gli utenti con *Tutte le organizzazioni* sono già abilitati.

## 5. Istruzioni e regole

- *Analisi AI › Indagine:* descrivere i comportamenti ordinari del cliente, per esempio «gli accessi dalla Svizzera provengono dalla filiale di Lugano».
- *Guardrail › Nuova regola:* definire le regole per i sistemi critici, per esempio *Domain Controller coinvolto → decide sempre l'analista*.

## 6. Attivazione dell'analisi automatica

È consigliabile attivarla **per ultima**, dopo aver esaminato i verdetti di alcune indagini avviate manualmente. Iniziare dalla severità *Alta* ed estendere gradualmente ai livelli inferiori.

## 7. Controllo finale

In *Stato del sistema* la sorgente deve risultare *Operativa* e il modello AI *Operativo*.
