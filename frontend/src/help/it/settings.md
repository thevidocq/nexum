# Impostazioni e dati

*Impostazioni* vale per tutto il tenant. Ha quattro schede.

| Scheda | Contenuto |
| --- | --- |
| **Generali** | Lingua e tema predefiniti, allarmi fermi |
| **Analisi AI** | Modelli e comportamento dell'agente. Vedi [Analisi AI](?topic=ai) |
| **Guardrail** | Limiti e controlli. Vedi [Guardrail](?topic=guardrails) |
| **Dati** | Eliminazione di allarmi e casi |

## Generali

### Predefiniti per gli utenti

Lingua e tema per chi non ha scelto i propri. La lingua è anche quella in cui l'agente scrive le indagini automatiche, e quindi i commenti nel SIEM: scegli quella che leggono i tuoi clienti.

### Titolarità ferma

Per gli allarmi presi in carico e poi dimenticati.

- **Segnala come fermo dopo (ore):** compaiono nella vista *Fermi*. Di base 4 ore. 0 lo spegne.
- **Rilascia automaticamente dopo (ore):** tornano senza responsabile. Di base 0, cioè mai. È la scelta consigliata: un allarme rilasciato da solo può sfuggire a chi lo stava seguendo.

## Dati

**Elimina allarmi e casi** serve dopo una fase di prova o quando un cliente lo chiede.

1. Scegli **dove**: tutto il tenant o solo alcune organizzazioni.
2. Scegli **cosa**: allarmi con le loro indagini, oppure solo i casi.
3. Leggi quanti ne verranno eliminati.
4. Scrivi il testo richiesto per confermare.

| Si elimina | Resta |
| --- | --- |
| Allarmi, indagini, verdetti, cronologia, casi | Impostazioni, organizzazioni, utenti, sorgenti, integrazioni, audit log |

- Eliminando gli **allarmi** si eliminano anche i casi, che resterebbero vuoti.
- Eliminando solo i **casi**, gli allarmi restano, senza caso.
- Nel SIEM **non cambia nulla**.
- L'agente perde i precedenti: non potrà più riconoscere falsi positivi già chiusi.

> **Non si può annullare.** Se serve una copia, chiedi prima un backup a chi gestisce il server.

Nexum non elimina allarmi da solo: restano finché non li cancelli.
