# Organizzazioni

Un'organizzazione corrisponde a un cliente e dispone di sorgenti, integrazioni, limiti e analisti propri. I dati delle diverse organizzazioni sono separati.

## Creazione

Da *Organizzazioni › Nuova organizzazione*, specificare:

- **Nome**, come riportato nella coda.
- **Codice**, breve e in maiuscolo, per esempio *BO*.
- **Descrizione**, facoltativa.

La procedura completa è in [Attivazione di un nuovo cliente](?topic=flow-new-organization).

## Schede

| Scheda | Contenuto |
| --- | --- |
| **Panoramica** | Dati dell'organizzazione e stato delle sorgenti |
| **Sorgenti** | SIEM da cui provengono gli allarmi. Riferimento: [Sorgenti](?topic=sources) |
| **Integrazioni** | EDR, identità, ticketing, threat intelligence, SOAR. Riferimento: [Integrazioni e Mentis](?topic=integrations) |
| **Analisi AI** | Modello, knowledge base, istruzioni e correlazione per l'organizzazione |
| **Guardrail** | Limiti e regole dell'organizzazione |

## Ereditarietà delle impostazioni

In assenza di personalizzazioni l'organizzazione applica i valori del tenant. Ogni sezione riporta l'indicazione *Ereditato dal tenant* o *Personalizzato*.

- In **Analisi AI** la personalizzazione avviene per sezione, con *Personalizza*. *Ripristina valori del tenant* annulla la personalizzazione.
- In **Guardrail** ogni valore è personalizzabile singolarmente; gli altri restano allineati al tenant.

## Disattivazione ed eliminazione

| | Disattivazione | Eliminazione |
| --- | --- | --- |
| **Utilizzo** | Cliente sospeso o in dismissione | Organizzazione creata per errore |
| **Effetto** | Arresto di acquisizioni e indagini automatiche. Gli allarmi restano gestibili | Rimozione dell'organizzazione, anche per gli utenti assegnati |
| **Reversibile** | Sì | No |

Un'organizzazione con sorgenti o allarmi **non può essere eliminata**: è possibile soltanto disattivarla.
