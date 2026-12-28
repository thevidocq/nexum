# Settings and data

*Settings* applies to the whole tenant. It has four tabs.

| Tab | Content |
| --- | --- |
| **General** | Default language and theme, stalled alarms |
| **AI analysis** | Models and behaviour of the agent. See [AI analysis](?topic=ai) |
| **Guardrails** | Limits and controls. See [Guardrails](?topic=guardrails) |
| **Data** | Deleting alarms and cases |

## General

### Defaults for users

Language and theme for those who have not chosen their own. The language is also the one the agent writes automatic investigations in, and so the comments in the SIEM: choose the one your customers read.

### Stalled ownership

For alarms taken in charge and then forgotten.

- **Mark as stalled after (hours):** they show in the *Stalled* view. 4 hours at first. 0 turns it off.
- **Release automatically after (hours):** they go back to having no owner. 0 at first, that is never. It is the advised choice: an alarm released on its own can escape the person who was following it.

## Data

**Delete alarms and cases** is for the end of a trial, or when a customer asks for it.

1. Choose **where**: the whole tenant or only some organizations.
2. Choose **what**: alarms with their investigations, or only the cases.
3. Read how many will be deleted.
4. Type the text asked for, to confirm.

| Deleted | Kept |
| --- | --- |
| Alarms, investigations, verdicts, timeline, cases | Settings, organizations, users, sources, integrations, audit log |

- Deleting the **alarms** deletes the cases too, as they would be empty.
- Deleting only the **cases**, the alarms stay, in no case.
- In the SIEM **nothing changes**.
- The agent loses the precedents: it can no longer recognise false positives already closed.

> **It cannot be undone.** If you need a copy, first ask whoever runs the server for a backup.

Nexum never deletes alarms on its own: they stay until you delete them.
