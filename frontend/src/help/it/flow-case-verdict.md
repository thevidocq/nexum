# Verdetto di un caso

Ogni caso dispone di **un unico verdetto**, elaborato dopo l'analisi individuale degli allarmi che lo compongono.

```flow
lanes: Nexum, Agente AI, Analista
start 1.1 layers Caso da analizzare | Due o più allarmi correlati.
alike 1.2 copy Allarmi identici | Un'unica indagine.
each 2.3 search Indagini degli allarmi | Una per allarme, con domande, query e verdetto propri.
rank 1.4 activity Minaccia principale | Priorità agli attacchi, poi agli esiti non determinati, poi alla severità.
links 2.5 plug Analisi del caso | Classificazione e screening sul caso intero.
verdict 2.6 file Verdetto unico | Riferito alla minaccia principale, con la valutazione di ogni allarme.
check 1.7 shield Verifica del verdetto | Controllo dei valori e delle evidenze citate.
decide 3.8! user Decisione | Approvazione, modifica o rifiuto del verdetto.
again 3.5! user Nuova indagine? | Scelta dell'analista, nella finestra di rifiuto.
open 3.3 clock Gestione manuale | Il caso resta aperto, gestito dall'analista.
start > alike
alike > each
each > rank
rank > links
links > verdict
verdict > check
check > decide
decide > again : Rifiuta
again > links : Sì
again > open : No
```

## Regole di elaborazione

- **Precedenza alle analisi individuali.** Il riquadro *Indagine AI* riporta le fasi del caso: *Classificazione* (quadro complessivo e domande aperte), *Screening* (ricerche nei log sui soli elementi mancanti) e *Verdetto* unico. Finché sono in corso analisi di singoli allarmi, il caso resta in *Classificazione*, che ne utilizza gli esiti. Gli allarmi in analisi sono indicati con *In corso* nella sezione *Allarmi*; le fasi di ciascuno sono riportate nella relativa pagina.
- **Screening del caso.** Non ripete le ricerche già svolte sui singoli allarmi: verifica se appartengono allo stesso attacco, che cosa è avvenuto tra l'uno e l'altro, se sono coinvolti altri host o account e le domande rimaste aperte. Se gli esiti sono già sufficienti, può non eseguire alcuna ricerca.
- **Esiti acquisiti.** Un allarme già analizzato non viene analizzato di nuovo: il suo esito è acquisito e l'analisi del caso parte da quello, anche quando tutti gli allarmi riguardano la stessa minaccia. Per ripetere anche le analisi individuali è disponibile *Rianalizza il caso e tutti gli allarmi*.
- **Stato degli allarmi.** Durante l'indagine del caso la sezione *Allarmi* della Panoramica riporta lo stato di ciascuno: *In corso*, *In coda* con la posizione, l'esito se già analizzato, *Incluso nell'analisi del caso* oppure *Valutato con* il numero dell'allarme identico.
- **Allarmi identici.** Soltanto gli allarmi generati dalla stessa regola con le stesse entità condividono una sola indagine. Ogni altro allarme ha la propria; le indagini sono eseguite in parallelo, entro il limite della piattaforma. Se questa stabilisce che un allarme riguarda un'attività diversa, l'allarme viene separato: vale il suo verdetto, se è già stato analizzato; altrimenti è analizzato singolarmente prima del verdetto del caso.
- **Riutilizzo delle analisi.** Un allarme già analizzato non viene rianalizzato, salvo rifiuto del relativo verdetto.
- **Numero massimo.** Sono previste fino a 8 indagini per caso, oltre a quella dell'allarme principale, in ordine di severità. Gli altri allarmi sono valutati nel verdetto del caso.
- **Minaccia principale.** Se un altro allarme risulta più grave, il verdetto si riferisce a quest'ultimo e la variazione è registrata nella cronologia.

## Rifiuto del verdetto

**La nuova indagine non è automatica.** Nella finestra di rifiuto l'analista stabilisce se avviarla, con l'opzione *Avvia una nuova indagine che consideri questo motivo*:

- **Se selezionata**, l'analisi del caso riparte dalla classificazione, sulla base della motivazione. Le analisi individuali valide vengono riutilizzate.
- **Se non selezionata**, il verdetto resta rifiutato e il caso resta aperto, in gestione manuale. Con l'analisi automatica attiva, soltanto un allarme aggiunto al caso in seguito avvia una nuova indagine.

## Composizione del caso

Il verdetto assegna ogni allarme a uno dei seguenti gruppi:

| Gruppo | Definizione |
| --- | --- |
| **Correlati** | Allarmi riconducibili alla minaccia o all'attività del verdetto |
| **Non correlati** | Allarmi valutati e riferiti ad altro, con verdetto proprio |
| **Da valutare** | Allarmi successivi all'analisi, non ancora considerati o con legame non provato |
| **Casi collegati** | Altri casi correlati o con entità in comune |

## Nuovi allarmi nel caso

Con l'analisi automatica attiva, il verdetto viene aggiornato all'arrivo di nuovi allarmi. Un verdetto in attesa di decisione non viene mai sostituito: i nuovi allarmi sono valutati dopo la decisione dell'analista, oppure su richiesta con **Valuta ora**. Lo stesso vale per gli allarmi provenienti da un caso unito: restano *Da valutare* e l'approvazione del verdetto precedente non li chiude.

## Ripetizione dell'analisi

Il menu *Altro* offre due opzioni:

- **Rianalizza il caso:** esegue una nuova indagine del caso, con nuove query, e riutilizza le analisi dei singoli allarmi.
- **Rianalizza il caso e tutti gli allarmi:** ripete anche le analisi dei singoli allarmi, con tempi e consumi maggiori.

Il nuovo verdetto riporta la sezione **Rispetto all'analisi precedente**: allarmi aggiunti e tolti con il motivo, minaccia principale, esito e severità modificati.

Gli effetti dell'approvazione sono descritti in [Approvazione di un caso](?topic=flow-case-approval).
