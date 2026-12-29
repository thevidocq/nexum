# Settings and data

The *Settings* apply to the whole tenant and are divided into four tabs.

| Tab | Content |
| --- | --- |
| **General** | Default language and theme, handling of stalled alarms |
| **AI analysis** | Models and behaviour of the agent. Reference: [AI analysis](?topic=ai) |
| **Guardrails** | Limits and controls. Reference: [Guardrails](?topic=guardrails) |
| **Data** | Deletion of alarms and cases |

## General

### Defaults for users

Language and theme applied to users without personal preferences. The language also determines that of the automatic investigations and of the comments sent to the SIEM: it must therefore correspond to the one used by the customers.

### Stalled ownership

Handling of owned alarms without activity.

- **Mark as stalled after (hours):** inclusion in the view *Stalled*. Default: 4 hours. The value 0 turns the function off.
- **Release automatically after (hours):** removal of the owner. Default and recommended value: 0, off. Automatic release can interrupt the handling of an alarm an analyst is still following.

## Data

**Delete alarms and cases** is intended for the end of a trial phase or for a customer's request.

1. Specify the **scope**: whole tenant or individual organizations.
2. Specify the **elements**: alarms with their investigations, or cases only.
3. Verify the number of elements concerned.
4. Type the confirmation text requested.

| Deleted elements | Retained elements |
| --- | --- |
| Alarms, investigations, verdicts, timeline, cases | Settings, organizations, users, sources, integrations, audit log |

- Deleting the **alarms** also deletes the associated cases.
- Deleting only the **cases** keeps the alarms as single alarms.
- The incidents in the SIEM **are not modified**.
- The agent no longer has the previous false positives as a reference.

> **The operation is irreversible.** If a copy of the data is required, request a backup from the server administrator beforehand.

Nexum does not delete alarms automatically: they are retained until deleted manually.
