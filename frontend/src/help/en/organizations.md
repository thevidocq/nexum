# Organizations

An organization corresponds to a customer and has its own sources, integrations, limits and analysts. The data of different organizations is kept separate.

## Creation

From *Organizations › New organization*, specify:

- **Name**, as shown in the queue.
- **Code**, short and upper case, for example *BO*.
- **Description**, optional.

The complete procedure is in [Onboarding a customer](?topic=flow-new-organization).

## Tabs

| Tab | Content |
| --- | --- |
| **Overview** | Details of the organization and state of its sources |
| **Sources** | SIEMs the alarms originate from. Reference: [Sources](?topic=sources) |
| **Integrations** | EDR, identity, ticketing, threat intelligence, SOAR. Reference: [Integrations and Mentis](?topic=integrations) |
| **AI analysis** | Model, knowledge base, instructions and correlation for the organization |
| **Guardrails** | Limits and rules of the organization |

## Inheritance of settings

Without customizations the organization applies the tenant's values. Each section is marked *Inherited from the tenant* or *Customized*.

- In **AI analysis** customization is by section, with *Customize*. *Restore tenant values* removes it.
- In **Guardrails** each value can be customized individually; the others remain aligned with the tenant.

## Deactivation and deletion

| | Deactivation | Deletion |
| --- | --- | --- |
| **Use** | Customer suspended or being decommissioned | Organization created by mistake |
| **Effect** | Ingestion and automatic investigations stop. The alarms can still be handled | The organization is removed, for the assigned users as well |
| **Reversible** | Yes | No |

An organization with sources or alarms **cannot be deleted**: it can only be deactivated.
