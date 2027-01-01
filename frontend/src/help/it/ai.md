# Analisi AI

Definisce modello, automazione e istruzioni dell'agente. La configurazione del tenant si trova in *Impostazioni › Analisi AI*; quella specifica di un cliente nella scheda *Analisi AI* dell'organizzazione.

## Livelli di configurazione

I valori sono definiti a livello di piattaforma, tenant e organizzazione. **Prevale il livello più specifico.** Ogni sezione riporta l'indicazione *Ereditato* o *Personalizzato*. Le *Regole imposte* dalla piattaforma non possono essere rese meno restrittive.

## Modello

- **Modelli:** configurati dal tenant o condivisi dalla piattaforma. Fornitori supportati: Anthropic, OpenAI, Mistral, Azure OpenAI e server compatibili con le API OpenAI (vLLM, Ollama, LM Studio).
- **Modello predefinito:** utilizzato per le indagini, che in sua assenza non possono essere avviate.
- **Verifica connessione:** controllo di chiave API e modello, da eseguire dopo ogni modifica.
- **Lunghezza massima della risposta:** limite di sicurezza per ogni risposta del modello, ragionamento compreso. Se il campo è vuoto il valore è automatico: un quarto della finestra di contesto, fino a 64.000 token. Un valore inserito manualmente non può superare metà della finestra. Sono addebitati solo i token effettivamente scritti.
- **Ragionamento:** livello di elaborazione del modello. Un livello più alto aumenta tempi e costi. Per i modelli locali è consigliato *Disattivato*. Un livello non supportato dal modello viene sostituito con il più vicino tra quelli supportati.

### Verifica del verdetto

| Modalità | Comportamento |
| --- | --- |
| **Segnala** (predefinita) | Il verdetto è presentato con le segnalazioni residue |
| **Blocca** | L'approvazione richiede la conferma di lettura delle segnalazioni |
| **Disattivata** | Sono applicate soltanto le regole deterministiche |

*Correzione prima dell'analista*, attiva per impostazione predefinita, consente al modello una correzione del verdetto e, se la verifica rileva una ricerca mancante, una ripresa dell'indagine. L'uso di un **modello di verifica diverso** da quello dell'indagine aumenta l'indipendenza del controllo.

## Conoscenza

Configurazione del collegamento a Mentis. Riferimento: [Integrazioni e Mentis](?topic=integrations).

## Automazione

- **Analizza automaticamente i nuovi allarmi:** disattivata per impostazione predefinita. *Severità minima* definisce il livello di attivazione.
- **Playbook SOAR:** abilita gli analisti all'avvio dei playbook.

> Prima dell'attivazione è consigliabile esaminare un campione di indagini avviate manualmente. Iniziare dalla severità *Alta* e monitorare il consumo di token in *Stato del sistema*.

## Indagine

Le **istruzioni di indagine** descrivono le verifiche obbligatorie e i comportamenti ordinari del cliente. Sono lo strumento principale per migliorare la qualità dei verdetti. Lunghezza massima: 4.000 caratteri. Esempi:

- «Gli accessi dalla Svizzera provengono dalla filiale di Lugano.»
- «10.20.0.5 è lo scanner delle vulnerabilità, attivo il lunedì notte.»
- «Gli account con prefisso svc- non devono effettuare accessi interattivi.»

Le istruzioni dell'organizzazione **sostituiscono** quelle del tenant: gli elementi comuni devono essere riportati in entrambe.

Le seguenti regole sono già incluse nei prompt e non devono essere ripetute nelle istruzioni: l'esito riguarda l'attività dell'allarme indagato; le azioni consigliate derivano da fatti provati; isolamento e ripristino richiedono una compromissione provata.

## Prompt

Gestione dei testi inviati al modello. Riferimento: [Prompt](?topic=prompts).

## Correlazione

Parametri per il riconoscimento dei duplicati e il raggruppamento in casi. Riferimento: [Creazione di un caso](?topic=flow-case).

| Condizione | Intervento consigliato |
| --- | --- |
| Raggruppamento di allarmi non correlati | Riduzione degli intervalli per host e IP, o del guardrail *Valori troppo comuni* |
| Suddivisione dello stesso attacco in più casi | Aumento di *Inattività del caso* |

## Tuning

Per le regole del SIEM che generano numerosi falsi positivi (5 in 30 giorni) Nexum può elaborare una proposta di esclusione. La funzione è disattivata per impostazione predefinita. Le proposte saranno consultabili nella futura sezione *Report*. La modifica della regola nel SIEM è sempre a cura del personale autorizzato.
