# Il verdetto di un caso

Un caso ha **un solo verdetto**. Prima, però, ogni allarme viene analizzato come se fosse da solo.

```flow
lanes: Nexum, Agente AI, Analista
start 1.1 layers Caso da analizzare | Due o più allarmi collegati.
alike 1.2 copy Unisce i simili | Allarmi uguali fanno una sola indagine.
each 2.3 search Un'indagine per allarme | Completa: domande, query e verdetto proprio.
rank 1.4 activity Sceglie il più grave | Prima gli attacchi, poi i non determinati, poi la severità.
links 2.5 plug Cerca i legami | Quali allarmi sono lo stesso attacco.
verdict 2.6 file Verdetto unico | Sulla minaccia più grave, con tutti gli allarmi valutati.
check 1.7 shield Verifica del verdetto | Controlla valori e prove citate.
decide 3.8! user Decisione | Approva, modifica o rifiuta.
start > alike
alike > each
each > rank
rank > links
links > verdict
verdict > check
check > decide
decide > links : Rifiuta
```

## Cosa significa in pratica

- **Le analisi degli allarmi vengono prima.** Finché girano vedi *Allarmi del caso 3/7*, con lo stato di ognuna. Il verdetto del caso parte quando finiscono tutte.
- **Allarmi simili contano una volta.** Stessa regola sullo stesso account o host: una sola indagine vale per tutti.
- **Un allarme già analizzato non si rifà**, se il suo verdetto non è stato rifiutato.
- **C'è un limite:** 8 indagini per caso, oltre a quella dell'allarme principale. Si parte dai più gravi; gli altri si valutano solo nel verdetto.
- **La minaccia principale può cambiare.** Se un altro allarme si rivela più grave, il verdetto riguarda quello e la cronologia lo registra.

## Come si legge il risultato

Nella **Composizione del caso** ogni allarme sta in una di queste parti:

| Parte | Significato |
| --- | --- |
| **Stesso attacco** | Fa parte della minaccia del verdetto |
| **Non correlati** | Valutato: è un'altra cosa, con il suo verdetto |
| **Da valutare** | Arrivato dopo, o non ancora considerato |
| **Casi collegati** | Altri casi con lo stesso attacco o con entità in comune |

*Stesso attacco* diventa *Stessa attività* se il verdetto non è malevolo.

## Se arrivano altri allarmi

Se l'analisi automatica è attiva, il verdetto si aggiorna da solo. Un verdetto che attende la tua decisione, però, non viene mai sostituito: i nuovi allarmi si valutano dopo che hai deciso. Per farlo subito usa **Valuta ora**.

## Rifare l'analisi

In *Altro*:

- **Rifai il verdetto del caso:** gli allarmi tengono le loro analisi. Veloce.
- **Rifai tutti gli allarmi e il verdetto:** si riparte da zero. Più lento e più costoso.

Cosa succede quando approvi: [Approvazione di un caso](?topic=flow-case-approval).
