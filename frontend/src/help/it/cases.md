# Casi

Un caso riunisce gli allarmi che sembrano la stessa storia: lo stesso account rubato, lo stesso server attaccato. Lavori e decidi **una volta** invece di dieci.

Come si formano è in [Come nasce un caso](?topic=flow-case).

## L'elenco

Stesse regole della coda allarmi: viste, filtri, ricerca, selezione multipla. In più c'è la vista **Da verificare**: casi con allarmi che nessuno ha ancora confermato.

Il nome del caso sono le entità coinvolte, per esempio *p.bianchi, OSL-PACS01*.

## La pagina del caso

1. **Verdetto proposto:** esito, affidabilità e riassunto di tutti gli allarmi.
2. **Composizione del caso:** ogni allarme, diviso per parte. Premi una riga per leggere perché è lì.
3. **Commento** che verrà scritto sugli incidenti.
4. **Schede:** Panoramica, Indagine, Attack graph, Cronologia di tutti gli allarmi insieme.

## La composizione del caso

| Parte | All'approvazione |
| --- | --- |
| **Stesso attacco** o **Stessa attività** | Si chiudono con il verdetto |
| **Non correlati** | Escono dal caso con il loro verdetto |
| **Da valutare** | Restano nel caso, aperti |
| **Casi collegati** | Non vengono toccati |

La spunta accanto a un allarme cambia cosa gli succede. Vedi [Approvazione di un caso](?topic=flow-case-approval).

## Casi collegati

- **Con lo stesso attacco:** l'indagine ha trovato in un altro caso allarmi dello stesso attacco. Di solito conviene unirli.
- **Entità in comune:** condividono un account o un host. Può essere un caso, può non esserlo.

**Unisci** sposta gli allarmi nel caso in cui ti trovi e richiede un nuovo verdetto. **Ignora** toglie la proposta. Nexum non unisce mai due casi da solo.

## Creare un caso a mano

1. *Casi › Nuovo caso*.
2. Scegli il cliente, un nome facoltativo e un responsabile.
3. Seleziona almeno **due** allarmi aperti dello stesso cliente.
4. Controlla il riepilogo e premi **Crea caso**. Puoi avviare subito l'indagine.

Un allarme già in un caso va prima tolto da lì, con **Togli**.

## Responsabile, stato e chiusura

Prendere in carico, assegnare o cambiare stato vale per **tutti** gli allarmi aperti del caso. **Altro › Chiudi con esito** li chiude tutti insieme con lo stesso esito, senza verdetto.

## Cosa significa lo stato del caso

- **Da verificare:** gli allarmi sono stati uniti da una regola, nessuno li ha confermati.
- **Confermato:** un verdetto è stato approvato, o un analista ha composto il caso.
