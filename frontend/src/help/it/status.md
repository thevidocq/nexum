# Stato del sistema

Riporta lo stato operativo di Nexum per le organizzazioni dell'utente, con aggiornamento ogni 30 secondi. È il primo riferimento in caso di **mancata acquisizione degli allarmi** o **mancato avvio delle indagini**.

## Riepilogo

| Indicatore | Significato di un'anomalia |
| --- | --- |
| **Stato generale** | Almeno un componente non è *Operativo* |
| **Sorgenti operative** | Un SIEM non risponde o rifiuta le credenziali |
| **Servizi AI operativi** | Errori del modello o di Mentis |
| **Integrazioni operative** | Un'integrazione non risponde |
| **Analisi in coda** | Un valore elevato è normale dopo un'acquisizione estesa, se la coda avanza |
| **Invii falliti 24 h** | Un commento approvato non è stato consegnato al SIEM |

## Stati

| Stato | Significato |
| --- | --- |
| **Operativo** | Funzionamento regolare |
| **Errori** | Componente attivo, con errori nell'ultima ora |
| **Degradato** | Funzionamento parziale o errori nelle ultime 24 ore |
| **In errore**, **Non raggiungibile** | Componente non funzionante: è richiesto un intervento |
| **Nessuna richiesta 24 h** | Componente non utilizzato nel periodo. Non è un'anomalia |
| **Non configurato** | Modello assente, ma richiesto dalle indagini automatiche |
| **Non in uso** | Componente disattivato o non necessario |

## Sezioni

### Piattaforma Nexum

Stato dei servizi interni. Le anomalie devono essere segnalate all'amministratore del server.

### Sorgenti

Elenco dei SIEM per organizzazione. Un valore di **Ultima lettura** molto superiore all'intervallo configurato indica un'anomalia. L'apertura della riga ne mostra i dettagli.

### Servizi di intelligenza artificiale

Modelli in uso e Mentis, con ultima risposta, errori, tempi di risposta e **token del giorno**. *Latenza p95* indica il tempo entro cui è fornito il 95% delle risposte.

### Integrazioni

Ultima operazione, invii e invii non riusciti.

### Elaborazione

| Attività | Significato di un errore |
| --- | --- |
| **Indagini AI** | Indagine interrotta: consultare la vista *Indagine non riuscita* |
| **Raggruppamento in casi** | Un allarme non è stato valutato per il raggruppamento |
| **Aggiornamenti verso le sorgenti** | Commento non consegnato: utilizzare *Invia di nuovo* nella pagina dell'allarme |
| **Playbook SOAR** | Avvio non riuscito |
| **Record in quarantena** | Incidente non valido: consultare la scheda *Quarantena* della sorgente |

## Controllo giornaliero consigliato

1. *Stato generale* risulta *Operativo*.
2. *Invii falliti* è pari a 0.
3. Il consumo di token è coerente con quello dei giorni precedenti.
