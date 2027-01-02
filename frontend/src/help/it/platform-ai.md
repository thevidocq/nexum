# Modelli e regole della piattaforma

*Piattaforma › Analisi AI* definisce i valori predefiniti di tutti i tenant e le regole che non possono essere rese meno restrittive.

## Modelli condivisi

La sezione **Modelli** consente di aggiungere un modello e di renderlo disponibile a tutti i tenant. Chiave API e indirizzo non sono visibili ai tenant. I consumi sono addebitati sull'account della piattaforma presso il fornitore.

## Regole imposte

| Regola | Effetto | Predefinito |
| --- | --- | --- |
| **Log grezzi mai inviati** | Impedisce a tutti i tenant la trasmissione delle righe dei log al modello | Disattivata |
| **Massimo di analisi per ora** | Limite per ogni tenant. 0: nessun limite | 120 |
| **Massimo di token giornalieri** | Limite per ogni tenant. 0: nessun limite | 0 |
| **Indagini in parallelo** | Indagini simultanee sull'**intera** piattaforma. Applicato in pochi secondi, senza riavvio | 2 |

Tenant e organizzazioni possono applicare soltanto valori più restrittivi.

### Dimensionamento delle indagini in parallelo

- **Modello esterno:** aumentare gradualmente il valore, per esempio da 2 a 4, verificando in *Stato del sistema* l'assenza di errori dovuti ai limiti del fornitore.
- **Modello ospitato internamente:** attenersi al numero di richieste simultanee supportato dalla GPU, spesso 1 o 2.

La coda è comune a tutti i tenant e segue l'ordine di richiesta.

## Prompt e guardrail

I valori definiti a livello di piattaforma si applicano ai tenant privi di personalizzazioni.

## Integrazioni

*Piattaforma › Integrazioni* elenca i tipi installati. **Abilita** rende un tipo configurabile dai tenant, che ne gestiscono indirizzi e credenziali.

**Consenti indirizzi di rete privati e HTTP in chiaro** è destinata ai sistemi interni raggiungibili tramite VPN. In assenza di questa esigenza deve restare disattivata.

## Mentis

Il collegamento a Mentis è configurato da ciascun tenant, a garanzia della separazione dei documenti.
