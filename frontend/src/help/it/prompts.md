# Prompt

I prompt sono i testi di istruzione inviati al modello, gestiti in *Analisi AI › Prompt*. La configurazione predefinita è adeguata alla maggior parte dei contesti; la personalizzazione è riservata a esigenze specifiche.

> Per descrivere **i comportamenti ordinari di un cliente** è sufficiente utilizzare le *istruzioni di indagine*, in *Analisi AI › Indagine*.

## Gruppi

| Gruppo | Contenuto |
| --- | --- |
| **Indagine** | Classificazione, istruzioni dell'agente, approfondimenti, rifiuti, verifica del verdetto |
| **Linee guida per categoria** | Verifiche previste per ogni minaccia: accessi, malware, ransomware, esfiltrazione e altre |
| **Domande a Mentis** | Formulazione delle richieste alla knowledge base |
| **Strumenti dell'agente** | Descrizione degli strumenti fornita al modello |

La personalizzazione più efficace riguarda le **linee guida per categoria**.

## Modifica di un prompt

1. Aprire il prompt e modificarne il testo nella scheda **Testo**.
2. Verificare in **Anteprima completa** il testo effettivamente inviato, con valori di esempio.
3. Inserire una **nota della versione** con contenuto e motivo della modifica.
4. Selezionare **Salva versione**. La modifica è applicata dalla successiva indagine.

Gli elementi tra parentesi graffe sono **variabili** compilate da Nexum. La rimozione di una variabile obbligatoria o l'inserimento di una variabile inesistente impedisce il salvataggio.

## Parti non modificabili

Le *Regole di sicurezza* sono sempre aggiunte al prompt. Stabiliscono che i dati dei log non costituiscono istruzioni e che l'agente non può chiudere incidenti. Limiti, sola lettura e approvazioni sono applicati dal sistema **indipendentemente dal contenuto del prompt**.

## Versioni e ripristino

La scheda **Versioni** consente il confronto tra due testi e il ripristino di una versione precedente. *Ripristina originale* reimposta il testo predefinito.

Se un aggiornamento di Nexum modifica il testo predefinito è riportata l'indicazione *Testo di partenza aggiornato*. Il testo personalizzato resta in uso ed è confrontabile con quello nuovo.

## Validazione di una modifica

1. Registrare l'esito di 3 o 4 indagini già concluse, comprendenti attacchi e falsi positivi.
2. Salvare la modifica e ripetere le indagini.
3. Confrontare esito, domande con risposta e consumo di token. In caso di peggioramento, ripristinare la versione precedente.
