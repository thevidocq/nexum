# Query oltre i limiti

Ogni query dell'agente è sottoposta a due controlli prima dell'invio alla sorgente. Il primo può **rifiutarla**; il secondo può **sospenderla** in attesa dell'analista.

```flow
lanes: Agente AI, Nexum, Sorgente, Analista
ask 1.1 search Stesura della query | Con obiettivo e periodo di riferimento.
safe 2.2 lock Query ammessa? | Sola lettura, tabelle esistenti, date esatte.
refused 1.4 x Query rifiutata | L'agente riceve il motivo e può correggerla.
limit 2.5 sliders Entro i limiti? | Numero, periodo e tabelle consentite.
wait 4.6! user Da approvare | Esecuzione, modifica o annullamento da parte dell'analista.
run 3.7 activity Esecuzione | Interrogazione della sorgente.
result 1.8 spark Risultato | Registrato come passo dell'indagine.
ask > safe
safe > refused : No
safe > limit : Sì
limit > wait : No
limit > run : Sì
wait > run : Esegui
run > result
```

## Motivi di rifiuto

- Tentativo di scrittura, cancellazione o invio di dati.
- Utilizzo di una tabella non presente nella sorgente.
- Periodo relativo al momento corrente, per esempio «ultime 4 ore», non coerente con la data dell'allarme.

Una query rifiutata non raggiunge la sorgente e **non viene conteggiata** nel limite.

## Motivi di sospensione

| Motivo indicato | Guardrail di riferimento |
| --- | --- |
| Le query consentite per l'indagine sono esaurite | *Query per indagine* (10) |
| L'intervallo di tempo supera quello consentito | *Intervallo di una query* (168 ore) |
| La tabella non è tra quelle consentite | *Tabelle consentite* (tutte) |
| La policy richiede l'approvazione di ogni query | *Approvazione di ogni query* (disattivato) |

## Gestione di una query sospesa

1. Aprire la scheda **Indagine**: le righe *Da approvare* riportano il testo della query e il motivo della sospensione.
2. Selezionare **Esegui** per avviarla, **Modifica** per correggerla o **Scarta** per escluderla.
3. Per includere il risultato nella valutazione, inviare una richiesta con **Chiedi all'agente**: l'esecuzione della query, da sola, non aggiorna il verdetto.

Il limite conteggia soltanto le query riuscite. Ogni richiesta inviata con *Chiedi all'agente* dispone di un limite separato.

> Se le sospensioni sono frequenti, l'Amministratore tenant può aumentare **Query per indagine**. Un valore più alto consente di rispondere a più domande e comporta un maggiore consumo di token.
