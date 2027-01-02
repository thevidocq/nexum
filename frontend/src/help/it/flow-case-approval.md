# Approvazione di un caso

L'approvazione del verdetto si applica contemporaneamente a tutti gli allarmi del caso. L'effetto su ciascuno dipende dal gruppo assegnato nella *Composizione del caso*.

```flow
lanes: Analista, Gruppo, Effetto, Fase successiva
approve 1.1! user Approvazione | Decisione unica per l'intero caso.
same 2.2 layers Correlati | Allarmi riconducibili alla minaccia del verdetto.
other 2.4 file Non correlati | Allarmi valutati e riferiti ad altro.
later 2.6 clock Da valutare | Allarmi successivi all'analisi o con legame non provato.
closed 3.2 check-circle Chiusura | Con l'esito del verdetto.
leave 3.4 external Uscita dal caso | Con la propria analisi.
stay 3.6 layers Permanenza nel caso | Aperti, senza decisione.
source 4.2 refresh Incidenti aggiornati | Commento e chiusura nella sorgente.
own 4.4! user Decisione separata | Sul verdetto proprio o in un nuovo caso.
redo 4.6 spark Nuovo verdetto | Automatico se configurato, altrimenti avviato dall'analista.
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

## Verifiche prima dell'approvazione

1. **Esito e sintesi:** devono essere coerenti con *tutti* gli allarmi del gruppo *Correlati*.
2. **Composizione del caso:** accanto a ogni gruppo è indicato l'effetto dell'approvazione: *Chiusura con il verdetto*, *Rimozione dal caso*, *Restano nel caso*.
3. **Prova del legame:** aprendo la riga di un allarme correlato si leggono il motivo e i passi dell'indagine che lo dimostrano, ciascuno consultabile. *Legame non provato* indica un allarme collegato dall'agente senza un passo che lo dimostri: non è selezionato e resta aperto. Un indirizzo usato da molte persone dell'organizzazione, come quello di una sede o di una VPN, da solo non è un legame.
4. **Inclusione degli allarmi:** la casella accanto a ciascun allarme ne determina l'inclusione nel verdetto.
5. **Incidenti interessati:** la nota sotto i comandi elenca gli incidenti che riceveranno il commento.
6. **Conferma:** selezionare **Approva e chiudi**. Se nel caso sono presenti allarmi *Da valutare*, il comando è **Approva**; una finestra elenca quelli successivi all'analisi: *Rianalizza il caso* li include in un nuovo verdetto, *Approva* applica quello attuale e lascia aperto il caso. Prima della chiusura una finestra indica gli allarmi **non analizzati** (collegati dall'agente, oltre il limite di analisi per caso o con analisi non riuscita) e quelli che nella propria analisi hanno un **esito diverso**. *Rianalizza il caso* esegue le analisi mancanti; *Approva e chiudi* conferma la chiusura.

## Effetti dell'approvazione

- ***Correlati*:** gli allarmi e i relativi duplicati vengono chiusi in Nexum e nella sorgente.
- ***Non correlati*:** gli allarmi escono dal caso. Più attacchi correlati tra loro formano un nuovo caso; un allarme singolo torna in coda con il proprio verdetto da approvare.
- ***Da valutare*:** gli allarmi restano aperti, così come il caso.
- **Chiusura del caso:** avviene con la chiusura dell'ultimo allarme aperto. Il caso approvato resta consultabile con il proprio verdetto, anche se contiene un solo allarme.

## Eccezioni

- **Esito *Non determinato*:** il commento viene inviato, ma nessun allarme viene chiuso. Accanto agli allarmi è riportato *Restano aperti*.
- **Verifica con segnalazioni in modalità *Blocca*:** l'analista deve confermare di averle esaminate.
- **Casi collegati:** non vengono modificati. Se riconducibili allo stesso attacco, l'unione deve precedere l'approvazione.

Il comportamento è configurabile con i guardrail *Chiusura all'approvazione*, *Allarmi esclusi dal verdetto* e *Collegamenti provati*.
