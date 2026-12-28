# Analisi AI

Come lavora l'agente: con quale modello, quando parte da solo, cosa deve sapere del cliente. Si imposta per tutto il tenant in *Impostazioni › Analisi AI* e, dove serve, per il singolo cliente nella sua scheda.

## Chi vince tra i livelli

Piattaforma → tenant → organizzazione. **Vale il più specifico.** Una sezione mostra se è *Ereditata* o *Personalizzata*. Le *Regole imposte* dalla piattaforma non si possono allentare.

## Modello

- **Modelli:** quelli del tenant e quelli condivisi dalla piattaforma. Fornitori: Anthropic, OpenAI, Mistral, Azure OpenAI, o un server proprio compatibile con OpenAI (vLLM, Ollama, LM Studio).
- **Modello predefinito:** quello che fa le indagini. Senza, le indagini non partono.
- **Verifica connessione** dopo ogni modifica: controlla chiave e modello.
- **Ragionamento:** quanto il modello riflette prima di rispondere. Più alto è, più è lento e costoso. Per un modello locale conviene *Disattivato*.

### Verifica del verdetto

| Modalità | Cosa fa |
| --- | --- |
| **Segnala** (iniziale) | Mostra il verdetto con i dubbi rimasti |
| **Blocca** | Con dei dubbi, per approvare devi confermare di averli letti |
| **Disattivata** | Solo le regole fisse, senza modello di verifica |

*Correzione prima dell'analista*, attiva di base, rimanda il verdetto al modello una volta per correggersi. Un **modello di verifica diverso** da quello dell'indagine rende il controllo più indipendente.

## Conoscenza

Il collegamento a Mentis. Vedi [Integrazioni e Mentis](?topic=integrations).

## Automazione

- **Analizza automaticamente i nuovi allarmi:** spento di base. Con *Severità minima* scegli da quale livello partire.
- **Playbook SOAR:** permette agli analisti di avviarli.

> Prima di attivarla, prova qualche decina di indagini a mano. Poi inizia da *Alta* e controlla i token in *Stato del sistema* per qualche giorno.

## Indagine

Le **istruzioni di indagine**: cosa verificare sempre e cosa è normale per il cliente. È il modo più semplice per migliorare i verdetti. Fino a 4.000 caratteri. Esempi:

- «Gli accessi dalla Svizzera sono la filiale di Lugano.»
- «10.20.0.5 è lo scanner delle vulnerabilità, attivo il lunedì notte.»
- «Gli account che iniziano con svc- non devono mai fare accessi interattivi.»

Il testo dell'organizzazione **sostituisce** quello del tenant: se serve, ripeti anche le parti comuni.

## Prompt

I testi inviati al modello. Vedi [Prompt](?topic=prompts).

## Correlazione

Duplicati e raggruppamento in casi: finestre di tempo, entità che uniscono, cosa fare quando il caso è chiuso. Il significato di ogni valore è in [Come nasce un caso](?topic=flow-case).

| Se noti che… | Prova a… |
| --- | --- |
| Finiscono insieme allarmi che non c'entrano | Ridurre le finestre per host e IP, o *Valori troppo comuni* nei guardrail |
| Lo stesso attacco è diviso in più casi | Aumentare *Inattività del caso* |

## Tuning

Quando una regola del SIEM produce molti falsi positivi (5 in 30 giorni), Nexum prepara una proposta per escluderli. Le proposte saranno visibili nella futura sezione *Report*. La regola la modifica sempre una persona, nel SIEM.
