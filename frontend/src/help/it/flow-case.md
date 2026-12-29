# Come nasce un caso

Ogni allarme che arriva passa da questi controlli. Sono regole fisse, senza AI, e scattano entro mezzo minuto dall'importazione.

```flow
lanes: Controllo, Risultato, Analisi
new 1.1 bell Nuovo allarme | Appena importato dalla sorgente.
repeat 1.2 copy È un ripetuto? | Stessa regola e stessa entità di un allarme aperto, entro 24 ore.
series 2.2 layers Entra nella serie | Segue il primo allarme e si chiude con lui.
common 1.4 search Valori in comune? | Stesso account, host o IP pubblico di un altro allarme aperto.
alone 2.4 bell Resta da solo | Si lavora come allarme singolo.
active 1.6 clock C'è un caso attivo? | Un caso aperto, recente e non pieno.
join 2.6 layers Entra nel caso | Da verificare finché il verdetto non viene approvato.
born 2.8 plus Nasce un caso | Con almeno due allarmi.
study 3.9 spark Indagine del caso | Un verdetto unico su tutti gli allarmi.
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

Anche l'allarme che entra in un caso esistente viene analizzato: il verdetto del caso si aggiorna per tenerne conto.

## Le regole

| Regola | Valore iniziale | Dove si cambia |
| --- | --- | --- |
| Un allarme è un ripetuto se arriva entro | 24 ore | *Analisi AI › Correlazione* |
| Entità che uniscono | Account, host, IP pubblico | *Analisi AI › Correlazione* |
| Il caso accetta allarmi se l'ultimo è di meno di | 24 ore | *Analisi AI › Correlazione* |
| Età massima di un caso | 7 giorni | *Analisi AI › Correlazione* |
| Un host o un IP pubblico unisce solo entro | 6 ore | *Analisi AI › Correlazione* |
| Allarmi per caso | 30 | *Guardrail* |
| Un valore presente in più di | 15 allarmi non unisce | *Guardrail* |

## Perché alcuni allarmi non si uniscono

- **Hanno in comune solo un IP privato.** Un indirizzo interno non unisce mai.
- **Il valore è troppo comune**, come un gateway o uno scanner: unirebbe allarmi che non c'entrano.
- **È passato troppo tempo.** Lo stesso server compare negli allarmi di persone diverse: a giorni di distanza non dice nulla.
- **L'allarme era stato tolto da quel caso.** Non ci rientra da solo; puoi rimetterlo tu.

## Quando il caso è chiuso, vecchio o pieno

Un nuovo allarme collegato resta singolo e riporta *collegato a CASE-n*. Se ne arriva un altro con qualcosa in comune, i due formano un nuovo caso che **prosegue** il precedente.

## Se un allarme corrisponde a due casi

Entra in quello con più valori in comune e Nexum **propone** di unire i due casi. Non li unisce mai da solo: decidi tu con *Unisci* o *Ignora*.

Un caso ha sempre almeno due allarmi. Se ne resta uno, il caso si scioglie e l'allarme torna singolo.
