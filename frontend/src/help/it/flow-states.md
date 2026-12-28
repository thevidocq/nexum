# Vita di un allarme

Gli stati di un allarme e chi può cambiarli. Lo stato dice chi ci sta lavorando; l'esito dice com'è finita.

```flow
lanes: Lavorazione, Altri stati
new 1.1 bell Nuovo | Importato, nessuno se ne occupa.
series 2.1 copy In serie | Ripete un allarme aperto e segue il primo della serie.
ack 1.3! user In carico | Un analista ne è responsabile e ci lavora.
waiting 2.4 clock In attesa | Serve una risposta del cliente.
escalated 2.6 alert-triangle Escalation | Il cliente è coinvolto, contenimento in corso.
closed 1.8 check-circle Chiuso | Chiuso con un esito e una nota.
new > series : Si ripete
new > ack : Prendi in carico
ack > waiting : Attesa
ack > escalated : Escalation
ack > closed : Chiudi con esito
closed > ack : Riapri
```

| Stato | Significato | Chi lo cambia |
| --- | --- | --- |
| **Nuovo** | Importato, senza un responsabile | Nexum |
| **In serie** | Stesso allarme di uno già aperto. Non si lavora da solo: si chiude con il primo | Nexum; un analista può separarlo |
| **In carico** | Un analista ne è responsabile | Chi lo prende in carico, o chi lo assegna |
| **In attesa dell'organizzazione** | Si aspetta una risposta del cliente | Il responsabile dell'allarme |
| **Escalation** | Il cliente è coinvolto, contenimento in corso | Il responsabile dell'allarme |
| **Chiuso** | Chiuso con esito e nota | Il responsabile, o un'approvazione |

## Chi può fare cosa

- **Prendi in carico:** ogni analista, su un allarme senza responsabile. Se due persone premono insieme, vince la prima e l'altra vede il nome del collega.
- **Assegna:** Responsabile SOC e Amministratore tenant, a chiunque possa lavorare quell'organizzazione.
- **Cambia stato, Rilascia:** il responsabile dell'allarme, il Responsabile SOC o l'Amministratore tenant.
- **Chiudi con esito:** gli stessi, e ogni analista se l'allarme non ha un responsabile. Esito e nota sono obbligatori.
- **Riapri:** Responsabile SOC e Amministratore tenant. L'allarme torna in carico al suo responsabile, o *Nuovo* se non ne ha.

## Passaggi utili da sapere

- Da *In attesa* e da *Escalation* si torna con **Riprendi in carico**, si passa dall'uno all'altro, e si può chiudere.
- **Rilascia** riporta un allarme *In carico* a *Nuovo*, senza responsabile.
- Gli allarmi aperti di un caso hanno sempre lo stesso stato e lo stesso responsabile: chi ne cambia uno li cambia tutti.
- Un allarme in carico ma non toccato da ore compare nella vista **Fermi** (4 ore, modificabile in *Impostazioni*).

Gli esiti possibili sono in [Stati ed esiti](?topic=outcomes).
