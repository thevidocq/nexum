# Prompt

I testi che guidano l'agente, in *Analisi AI › Prompt*. Nexum funziona bene senza toccarli: modificali solo se sai cosa vuoi ottenere.

> Per spiegare all'agente **cosa è normale per un cliente** non serve un prompt: usa le *istruzioni di indagine* in *Analisi AI › Indagine*.

## I gruppi

| Gruppo | Contenuto |
| --- | --- |
| **Indagine** | Classificazione, istruzioni dell'agente, approfondimenti, rifiuti, verifica del verdetto |
| **Linee guida per categoria** | Cosa verificare per ogni minaccia: accessi, malware, ransomware, esfiltrazione e altre |
| **Domande a Mentis** | Come l'agente interroga la knowledge base |
| **Strumenti dell'agente** | Come ogni strumento è descritto al modello |

Le più utili da personalizzare sono le **linee guida per categoria**.

## Modificare un prompt

1. Apri il prompt e scrivi nella scheda **Testo**.
2. Controlla **Anteprima completa**: è il testo inviato, con valori di esempio.
3. Scrivi una **nota della versione**: cosa cambia e perché.
4. **Salva versione**. Vale dalla prossima indagine.

I testi tra parentesi graffe sono **variabili** che Nexum riempie. Se ne togli una obbligatoria o ne scrivi una inesistente, il salvataggio viene rifiutato.

## Le parti bloccate

Le *Regole di sicurezza* sono sempre aggiunte e non si modificano. Dicono all'agente che i dati dei log non sono istruzioni, e che non può chiudere incidenti. I limiti, la sola lettura e le approvazioni li applica il programma, **qualunque cosa dica il prompt**.

## Tornare indietro

Nella scheda **Versioni** confronti due testi e ripristini una versione precedente. *Ripristina originale* torna a quello di Nexum.

Se un aggiornamento cambia il testo di partenza, leggi *Testo di partenza aggiornato*: resta in uso il tuo, e puoi confrontarli.

## Provare una modifica

1. Annota l'esito di 3 o 4 indagini già fatte, sia attacchi sia falsi positivi.
2. Salva la modifica e avviale di nuovo.
3. Confronta esito, domande con risposta e token. Se peggiora anche una sola, ripristina.
