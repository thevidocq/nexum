# Modelli e regole della piattaforma

*Piattaforma › Analisi AI* stabilisce i valori di partenza di tutti i tenant e le regole che nessuno può allentare.

## Condividere un modello

In **Modelli** aggiungi un modello e attiva *Disponibile per tutti i tenant*. I tenant lo possono usare ma non vedono né chiave né indirizzo. I consumi vanno sul tuo account presso il fornitore.

## Regole imposte

| Regola | Effetto | Iniziale |
| --- | --- | --- |
| **Log grezzi mai inviati** | Nessun tenant può mandare le righe dei log al modello | Spenta |
| **Massimo di analisi per ora** | Tetto per ogni tenant | 120 |
| **Massimo di token giornalieri** | Tetto per ogni tenant. 0: nessuno | 0 |
| **Indagini in parallelo** | Quante girano insieme su **tutta** la piattaforma | 2 |

Tenant e organizzazioni possono solo renderle più severe.

### Quante indagini in parallelo

- **Modello esterno:** aumenta un po' alla volta, per esempio da 2 a 4, e guarda in *Stato del sistema* se compaiono errori di limite del fornitore.
- **Modello in casa:** resta su quante richieste insieme regge la scheda grafica, spesso 1 o 2.

La coda è unica per tutti i tenant: chi chiede prima, parte prima.

## Prompt e guardrail

Il testo dei prompt e i valori dei guardrail impostati qui valgono per i tenant che non hanno i propri.

## Integrazioni

*Piattaforma › Integrazioni* elenca i tipi installati. **Abilita** quelli che i tenant possono configurare: indirizzi e credenziali restano a loro.

**Consenti indirizzi di rete privati e HTTP in chiaro** serve solo per sistemi interni raggiunti via VPN. Lascialo spento se non è necessario.

## Mentis

Non si imposta qui: ogni tenant collega il proprio, così nessuno può leggere i documenti di un altro.
