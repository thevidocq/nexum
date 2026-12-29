# Approvazione di un caso

Approvare il verdetto di un caso decide per tutti i suoi allarmi in una volta. Cosa succede a ognuno dipende da dove si trova nella *Composizione del caso*.

```flow
lanes: Analista, Parte del caso, All'approvazione, Dopo
approve 1.1! user Approva il verdetto | Un clic decide per tutto il caso.
same 2.2 layers Stesso attacco | Gli allarmi legati alla minaccia del verdetto.
other 2.4 file Non correlati | Valutati: sono un'altra cosa.
later 2.6 clock Da valutare | Arrivati dopo l'analisi.
closed 3.2 check-circle Si chiudono | Con l'esito del verdetto.
leave 3.4 external Escono dal caso | Ognuno con la sua analisi.
stay 3.6 layers Restano nel caso | Aperti, non decisi.
source 4.2 refresh Incidenti aggiornati | Commento e chiusura nella sorgente.
own 4.4! user Si decidono a parte | Con il proprio verdetto, o in un nuovo caso.
redo 4.6 spark Nuovo verdetto | Con Rifai il verdetto del caso.
approve > same
approve > other
approve > later
same > closed
other > leave
later > stay
closed > source
leave > own
stay > redo
```

## Cosa controllare prima di approvare

1. **Leggi l'esito e il riassunto.** Devono spiegare *tutti* gli allarmi in *Stesso attacco*.
2. **Apri la Composizione del caso.** Accanto a ogni parte è scritto cosa succede: *Si chiudono con il verdetto*, *Escono dal caso*, *Restano nel caso*.
3. **Correggi con le spunte.** Metti la spunta a un allarme per tenerlo nel verdetto, toglila per lasciarlo fuori.
4. **Leggi la nota sotto i pulsanti.** Elenca gli incidenti che riceveranno il commento.
5. Premi **Approva e chiudi**.

## Cosa succede dopo

- **Gli allarmi di *Stesso attacco*** si chiudono in Nexum e nella sorgente, con i loro duplicati.
- **I *Non correlati*** escono dal caso. Se tra loro ci sono più attacchi collegati, formano un nuovo caso; un allarme solo torna nella coda con il suo verdetto da approvare.
- **I *Da valutare*** restano aperti. Il caso resta aperto con loro.
- **Il caso si chiude** quando si chiude il suo ultimo allarme aperto.

## Eccezioni

- **Verdetto *Non determinato*:** invia il commento ma non chiude niente. Accanto agli allarmi leggi *Restano aperti*.
- **Verifica con segnalazioni**, in modalità *Blocca*: devi confermare di averle esaminate.
- **Casi collegati:** non vengono toccati. Se sono lo stesso attacco, valuta *Unisci* **prima** di approvare.

I guardrail *Chiusura all'approvazione* e *Allarmi esclusi dal verdetto* permettono di cambiare questo comportamento.
