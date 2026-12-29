# Acquisizione dalle sorgenti

Come un incidente del SIEM diventa un allarme di Nexum. Nexum legge gli incidenti, **non copia i log**: quelli restano nella sorgente e vengono interrogati solo durante un'indagine.

```flow
lanes: Sorgente, Nexum, Risultato
read 1.2 download Legge gli incidenti | Nuovi e modificati dall'ultima lettura.
time 2.1 clock Intervallo scaduto | Di base ogni 60 secondi.
valid 2.3 check Dati leggibili? | Ogni incidente viene controllato da solo.
bad 3.3 alert-triangle Quarantena | Conservato e visibile, non scartato.
level 2.5 funnel Severità sufficiente? | Dopo la mappatura della severità.
low 3.5 x Filtrato | Sotto la severità minima della sorgente.
save 2.7 file Salva l'allarme | Nuovo, oppure aggiornato se già presente.
group 2.8 layers Duplicati e casi | Regole di raggruppamento.
queue 3.9 bell Coda allarmi | Visibile agli analisti del cliente.
time > read
read > valid
valid > bad : No
valid > level : Sì
level > low : No
level > save : Sì
save > group
group > queue
```

## Le garanzie

- **Nessun doppione.** Un incidente riletto aggiorna il suo allarme, non ne crea un altro.
- **Nessuna perdita dopo un'interruzione.** Nexum riparte dall'ultimo punto salvato.
- **I ritardatari non si perdono.** Ogni lettura riguarda anche i minuti precedenti, perché i SIEM registrano in ritardo.
- **Un incidente illeggibile non blocca gli altri.** Va in quarantena e la lettura prosegue.
- **Una sorgente ferma non rallenta le altre.**

## La severità

Ogni sorgente ha una **mappatura**: per ogni valore del SIEM scegli la severità di Nexum (Critica, Alta, Media, Bassa). Sentinel, per esempio, non ha *Critica*: puoi decidere tu come trattare *High*.

Sotto la **severità minima** l'incidente non viene importato. Una regola del cliente che alza la severità si applica prima di questo controllo.

## Dove controllare

| Domanda | Dove |
| --- | --- |
| La sorgente viene letta? | *Stato del sistema › Sorgenti*, colonna *Ultima lettura* |
| Quanti incidenti ha letto? | Sorgente › *Esecuzioni*: letti, nuovi, aggiornati, filtrati |
| Perché manca un incidente? | *Esecuzioni* (filtrato?) e *Quarantena* (illeggibile?) |
| Che errore ha dato? | Sorgente › *Errori* |
