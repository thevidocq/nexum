# Stato del sistema

Dice se Nexum sta funzionando per i tuoi clienti. Si aggiorna ogni 30 secondi. È la prima pagina da aprire quando **non arrivano allarmi** o **le indagini non partono**.

## Il riepilogo

| Casella | Se non è a posto |
| --- | --- |
| **Stato generale** | Cerca più in basso la riga che non è *Operativo* |
| **Sorgenti operative** | Un SIEM non risponde o rifiuta le credenziali |
| **Servizi AI operativi** | Il modello o Mentis danno errore |
| **Integrazioni operative** | Un'integrazione non risponde |
| **Analisi in coda** | Un numero alto è normale dopo un'importazione grande, se la coda si muove |
| **Invii falliti 24 h** | Un commento approvato non è arrivato nel SIEM |

## Gli stati

| Stato | Significato |
| --- | --- |
| **Operativo** | Funziona |
| **Errori** | Risponde, ma nell'ultima ora ha dato errori |
| **Degradato** | Funziona con problemi, o ci sono stati fallimenti nelle 24 ore |
| **In errore**, **Non raggiungibile** | Non funziona: serve un intervento |
| **Nessuna richiesta 24 h** | Nessuno l'ha usato: non è un problema |
| **Non configurato** | Manca il modello, ma le indagini automatiche lo richiedono |
| **Non in uso** | Spento o non necessario |

## Le sezioni

### Piattaforma Nexum

I servizi interni. Se uno non è *Operativo* avvisa chi gestisce il server.

### Sorgenti

Una riga per SIEM, divise per cliente. Guarda **Ultima lettura**: se è molto più vecchia dell'intervallo impostato, c'è un problema. Premi la riga per i dettagli.

### Servizi di intelligenza artificiale

Ogni modello in uso e Mentis, con ultima risposta, errori, velocità e **token di oggi**. *Latenza p95* è il tempo entro cui arrivano 95 risposte su 100.

### Integrazioni

Ultima azione, invii e fallimenti.

### Elaborazione

| Attività | Cosa significa un fallimento |
| --- | --- |
| **Indagini AI** | Un'indagine si è fermata: vedi la vista *Indagine non riuscita* |
| **Raggruppamento in casi** | Un allarme è rimasto fuori dal suo caso |
| **Aggiornamenti verso le sorgenti** | Un commento non è arrivato: apri l'allarme e usa *Invia di nuovo* |
| **Playbook SOAR** | Un avvio non è riuscito |
| **Record in quarantena** | Un incidente non è stato letto: vedi la scheda *Quarantena* della sorgente |

## Un controllo al giorno

1. *Stato generale* è *Operativo*?
2. *Invii falliti* è 0?
3. I token di oggi sono in linea con i giorni scorsi?
