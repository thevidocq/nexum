# Ciclo di vita di un allarme

Descrive gli stati di un allarme, le transizioni consentite e i ruoli autorizzati. Lo stato indica l'avanzamento della gestione; l'esito ne indica la conclusione.

```flow
lanes: Gestione, Altri stati
new 1.1 bell Nuovo | Acquisito, senza responsabile.
series 2.1 copy In serie | Ripetizione di un allarme aperto, di cui segue la gestione.
ack 1.3! user In carico | Assegnato a un analista responsabile.
waiting 2.4 clock In attesa | In attesa di una risposta del cliente.
escalated 2.6 alert-triangle Escalation | Cliente coinvolto, contenimento in corso.
closed 1.8 check-circle Chiuso | Concluso con esito e nota.
new > series : Ripetizione
new > ack : Presa in carico
ack > waiting : Attesa
ack > escalated : Escalation
ack > closed : Chiusura con esito
closed ^> ack : Riapertura
```

| Stato | Definizione | Transizione a cura di |
| --- | --- | --- |
| **Nuovo** | Allarme acquisito, senza responsabile | Nexum |
| **In serie** | Ripetizione di un allarme aperto. Viene chiuso insieme al primo della serie | Nexum; l'analista può separarlo |
| **In carico** | Allarme assegnato a un analista | Analista, Responsabile SOC, Amministratore tenant |
| **In attesa dell'organizzazione** | È attesa una risposta del cliente | Responsabile dell'allarme |
| **Escalation** | Cliente coinvolto, contenimento in corso | Responsabile dell'allarme |
| **Chiuso** | Allarme concluso con esito e nota | Responsabile dell'allarme, o approvazione del verdetto |

## Operazioni e ruoli autorizzati

- **Prendi in carico:** qualsiasi analista, su un allarme senza responsabile. In caso di richieste simultanee prevale la prima registrata; al secondo analista è indicato il nome del responsabile.
- **Assegna:** Responsabile SOC e Amministratore tenant, verso gli utenti abilitati all'organizzazione.
- **Cambio di stato e Rilascia:** responsabile dell'allarme, Responsabile SOC e Amministratore tenant.
- **Chiudi con esito:** gli stessi ruoli e, per gli allarmi senza responsabile, qualsiasi analista. Esito e nota sono obbligatori.
- **Riapri:** Responsabile SOC e Amministratore tenant. L'allarme torna al responsabile precedente o, in sua assenza, allo stato *Nuovo*. Dalla pagina di un caso chiuso si riaprono insieme tutti gli allarmi chiusi con l'esito del caso; quelli chiusi con un esito diverso restano chiusi e sono elencati nella finestra di conferma.

## Regole di transizione

- Dagli stati *In attesa* ed *Escalation* è possibile tornare a *In carico* con **Riprendi in carico**, passare dall'uno all'altro o procedere alla chiusura.
- **Rilascia** riporta un allarme *In carico* allo stato *Nuovo*, senza responsabile.
- Gli allarmi aperti di un caso condividono stato e responsabile: ogni modifica si applica a tutti.
- Un allarme in carico senza attività per il periodo configurato compare nella vista **Fermi** (4 ore, valore modificabile in *Impostazioni*).

Gli esiti disponibili sono descritti in [Stati ed esiti](?topic=outcomes).
