# Creazione di un caso

Ogni allarme acquisito è sottoposto ai controlli seguenti, basati su regole deterministiche e non sull'agente AI. L'elaborazione avviene entro 30 secondi dall'acquisizione.

```flow
lanes: Controllo, Risultato, Analisi
new 1.1 bell Nuovo allarme | Acquisito dalla sorgente.
repeat 1.2 copy Allarme ripetuto? | Stessa regola e tutte le entità uguali a quelle di un allarme aperto, entro 24 ore.
series 2.2 layers Aggiunta alla serie | L'allarme segue il primo della serie.
common 1.4 search Entità in comune? | Stesso account, host o IP pubblico di un altro allarme aperto.
alone 2.4 bell Allarme singolo | Gestito individualmente.
active 1.6 clock Caso attivo? | Caso aperto, recente ed entro il numero massimo di allarmi.
join 2.6 layers Aggiunta al caso | Da verificare fino all'approvazione del verdetto.
born 2.8 plus Nuovo caso | Composto da almeno due allarmi.
study 3.9 spark Analisi del caso | Automatica se configurata, altrimenti avviata dall'analista.
new > repeat
repeat > series : Sì
repeat > common : No
common > alone : No
common > active : Sì
active > join : Sì
active > born : No
born > study
join v> study
```

L'indagine del caso inizia automaticamente soltanto se *Analisi automatica* è attiva per l'organizzazione. In caso contrario è avviata dall'analista.

Con il raggruppamento disattivato i casi sono creati soltanto dall'analista. L'indagine valuta comunque tutti gli allarmi del caso.

## Criteri di raggruppamento

| Criterio | Valore predefinito | Configurazione |
| --- | --- | --- |
| Intervallo entro cui un allarme è considerato ripetuto | 24 ore | *Analisi AI › Correlazione* |
| Entità utilizzate per il raggruppamento | Account, host, IP pubblico | *Analisi AI › Correlazione* |
| Inattività massima di un caso per accettare nuovi allarmi | 24 ore | *Analisi AI › Correlazione* |
| Durata massima di un caso | 7 giorni | *Analisi AI › Correlazione* |
| Intervallo massimo per host e IP pubblico | 6 ore | *Analisi AI › Correlazione* |
| Numero massimo di allarmi per caso | 30 | *Guardrail* |
| Numero massimo di allarmi con lo stesso valore | 15 | *Guardrail* |

## Condizioni di esclusione

- **Solo un IP privato in comune.** Gli indirizzi interni non sono utilizzati per il raggruppamento.
- **Valore troppo comune**, come un gateway o uno scanner, che produrrebbe correlazioni non significative.
- **Intervallo di tempo eccessivo.** La presenza dello stesso server in allarmi distanti nel tempo non costituisce una correlazione.
- **Allarme rimosso in precedenza dal caso.** Non viene reinserito automaticamente; l'analista può aggiungerlo di nuovo.

## Caso chiuso, scaduto o completo

Un nuovo allarme correlato resta singolo, con l'indicazione *collegato a CASE-n*. All'arrivo di un ulteriore allarme con entità in comune viene creato un nuovo caso, registrato come **prosecuzione** del precedente.

## Corrispondenza con più casi

L'allarme viene associato al caso con il maggior numero di entità in comune e Nexum **propone** l'unione dei due casi. La decisione spetta all'analista, con *Unisci* o *Scarta*.

Un caso non ancora deciso contiene sempre almeno due allarmi. Se ne resta uno solo, il caso viene eliminato e l'allarme torna singolo. Un caso già deciso resta, anche con un solo allarme.
