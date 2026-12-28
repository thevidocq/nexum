# Organizations

An organization is a customer. It has its own sources, integrations, limits and analysts. The data of two organizations never mix.

## Creating an organization

*Organizations › New organization*. You need:

- **Name**, as you want to see it in the queue.
- **Code**, short and upper case, for example *BO*.
- **Description**, optional.

The complete sequence is in [A new customer from scratch](?topic=flow-new-organization).

## The tabs

| Tab | What it is for |
| --- | --- |
| **Overview** | The customer's details and the state of its sources |
| **Sources** | The SIEMs its alarms come from. See [Sources](?topic=sources) |
| **Integrations** | EDR, identity, tickets, reputation, SOAR. See [Integrations and Mentis](?topic=integrations) |
| **AI analysis** | Model, knowledge base, instructions and grouping for this customer |
| **Guardrails** | Limits and rules of this customer |

## What it inherits from the tenant

Until you change something, the organization follows the tenant. Beside each section you read *Inherited from the tenant* or *Customized*.

- In **AI analysis** press *Customize* for a section. *Restore tenant values* goes back.
- In **Guardrails** each value changes on its own; the others keep following the tenant.

## Deactivating or deleting

| | Deactivate | Delete |
| --- | --- | --- |
| **When** | The customer is suspended or leaving | It was created by mistake |
| **Effect** | No imports and no automatic investigations. The alarms stay and can be handled | It disappears, for the assigned users too |
| **Can you go back?** | Yes, at any time | No |

An organization with sources or alarms **cannot be deleted**: deactivate it.
