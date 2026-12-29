# Verdetto di un caso

Ogni caso dispone di **un unico verdetto**, elaborato dopo l'analisi individuale degli allarmi che lo compongono.

```flow
lanes: Nexum, Agente AI, Analista
start 1.1 layers Caso da analizzare | Due o più allarmi correlati.
alike 1.2 copy Allarmi equivalenti | Raggruppati in un'unica indagine.
each 2.3 search Indagini degli allarmi | Una per allarme, con domande, query e verdetto propri.
rank 1.4 activity Minaccia principale | Priorità agli attacchi, poi agli esiti non determinati, poi alla severità.
links 2.5 plug Indagine del caso | Classificazione e ricerca dei legami tra gli allarmi.
verdict 2.6 file Verdetto unico | Riferito alla minaccia principale, con la valutazione di ogni allarme.
check 1.7 shield Verifica del verdetto | Controllo dei valori e delle evidenze citate.
decide 3.8! user Decisione | Approvazione, modifica o rifiuto del verdetto.
again 3.5! user Nuova indagine? | Scelta dell'analista, nella finestra di rifiuto.
open 3.3 clock Gestione manuale | Il caso resta aperto, in carico all'analista.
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

- **Precedenza alle analisi individuali.** L'avanzamento è indicato da *Allarmi del caso 3/7*. Il verdetto del caso viene elaborato al termine di tutte le analisi.
- **Elenco degli allarmi.** Durante l'indagine del caso sono elencati tutti gli allarmi, ciascuno con il proprio stato: *In corso*, *In coda*, *Già analizzato* (con l'esito) oppure *Valutato in questa indagine*. *Vale anche per* indica gli allarmi equivalenti.
- **Rifacimento del verdetto.** *Rifai il verdetto del caso* esegue di nuovo l'indagine del caso, con nuove query, e riutilizza le analisi dei singoli allarmi. *Rifai tutti gli allarmi e il verdetto* ripete anche queste ultime.
- **Allarmi equivalenti.** Gli allarmi generati dalla stessa regola sullo stesso account o host condividono una sola indagine.
- **Riutilizzo delle analisi.** Un allarme già analizzato non viene rianalizzato, salvo rifiuto del relativo verdetto.
- **Numero massimo.** Sono previste fino a 8 indagini per caso, oltre a quella dell'allarme principale, in ordine di severità. Gli altri allarmi sono valutati nel verdetto del caso.
- **Minaccia principale.** Se un altro allarme risulta più grave, il verdetto si riferisce a quest'ultimo e la variazione è registrata nella cronologia.

## Rifiuto del verdetto

**La nuova indagine non è automatica.** Nella finestra di rifiuto l'analista stabilisce se avviarla, con l'opzione *Avvia una nuova indagine considerando questa motivazione*:

- **Se selezionata**, l'indagine del caso riparte dalla classificazione, sulla base della motivazione. Le analisi individuali valide vengono riutilizzate.
- **Se non selezionata**, il verdetto resta rifiutato e il caso resta aperto, in gestione manuale.

## Composizione del caso

Il verdetto assegna ogni allarme a uno dei seguenti gruppi:

| Gruppo | Definizione |
| --- | --- |
| **Stesso attacco** | Allarmi riconducibili alla minaccia del verdetto |
| **Non correlati** | Allarmi valutati e riferiti ad altro, con verdetto proprio |
| **Da valutare** | Allarmi successivi all'analisi o non ancora considerati |
| **Casi collegati** | Altri casi con lo stesso attacco o con entità in comune |

Se il verdetto non è malevolo, il primo gruppo è denominato *Stessa attività*.

## Nuovi allarmi nel caso

Con l'analisi automatica attiva, il verdetto viene aggiornato all'arrivo di nuovi allarmi. Un verdetto in attesa di decisione non viene mai sostituito: i nuovi allarmi sono valutati dopo la decisione dell'analista, oppure su richiesta con **Valuta ora**.

## Ripetizione dell'analisi

Il menu *Altro* offre due opzioni:

- **Rifai il verdetto del caso:** conserva le analisi individuali e rielabora il solo verdetto.
- **Rifai tutti gli allarmi e il verdetto:** ripete l'intera analisi, con tempi e consumi maggiori.

Gli effetti dell'approvazione sono descritti in [Approvazione di un caso](?topic=flow-case-approval).
