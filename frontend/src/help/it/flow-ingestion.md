# Acquisizione dalle sorgenti

Descrive la trasformazione di un incidente del SIEM in un allarme di Nexum. Vengono acquisiti gli incidenti, **non i log**, che restano nella sorgente e sono interrogati soltanto durante un'indagine.

```flow
lanes: Sorgente, Nexum, Risultato
time 2.1 clock Pianificazione | Intervallo predefinito: 60 secondi.
read 1.2 download Lettura incidenti | Nuovi e modificati dall'ultima acquisizione.
valid 2.3 check Dati validi? | Controllo eseguito su ogni incidente.
bad 3.3 alert-triangle Quarantena | Incidente conservato e consultabile.
level 2.5 funnel Severità ammessa? | Dopo la mappatura della severità.
low 3.5 x Escluso | Sotto la severità minima della sorgente.
save 2.7 file Registrazione | Nuovo allarme o aggiornamento di uno esistente.
group 2.8 layers Duplicati e casi | Regole di raggruppamento.
queue 3.9 bell Coda allarmi | Disponibile agli analisti dell'organizzazione.
time > read
read > valid
valid > bad : No
valid > level : Sì
level > low : No
level > save : Sì
save > group
group > queue
```

## Garanzie di affidabilità

- **Assenza di duplicazioni.** Un incidente acquisito più volte aggiorna l'allarme esistente.
- **Ripresa dopo un'interruzione.** L'acquisizione riprende dall'ultimo punto registrato.
- **Gestione dei ritardi.** Ogni lettura comprende i minuti precedenti, per includere gli incidenti registrati in ritardo dal SIEM.
- **Isolamento degli errori.** Un incidente non valido viene posto in quarantena senza interrompere l'acquisizione.
- **Indipendenza delle sorgenti.** L'indisponibilità di una sorgente non influisce sulle altre.

## Severità

La **mappatura** della sorgente associa ogni valore del SIEM a una severità di Nexum (Critica, Alta, Media, Bassa). Microsoft Sentinel, per esempio, non prevede il livello *Critica*: la corrispondenza di *High* è definita dall'amministratore.

Gli incidenti sotto la **severità minima** non vengono acquisiti. Le regole dell'organizzazione che aumentano la severità sono applicate prima di questo controllo.

## Punti di controllo

| Verifica | Riferimento |
| --- | --- |
| Acquisizione attiva | *Stato del sistema › Sorgenti*, colonna *Ultima lettura* |
| Numero di incidenti acquisiti | Sorgente › *Esecuzioni*: letti, nuovi, aggiornati, filtrati |
| Incidente assente | *Esecuzioni* (escluso per severità) e *Quarantena* (non valido) |
| Errori di acquisizione | Sorgente › *Errori* |
