# Roles and permissions

The role decides **what you can do**. The assigned organizations decide **which customers you see**.

| Role | Who it is for | Customers they see |
| --- | --- | --- |
| **Super admin** | Who runs the platform. Does not handle alarms | None: manages the tenants |
| **Tenant admin** | Who sets up customers, sources, users and AI | All |
| **SOC lead** | Who coordinates the shift | All |
| **Analyst** | Who handles the alarms | Those assigned |
| **Viewer** | Customer contacts and auditors | Those assigned |

## Who can do what

| Action | Analyst | SOC lead | Tenant admin | Viewer |
| --- | --- | --- | --- | --- |
| See alarms and cases | Yes | Yes | Yes | Yes |
| See investigations and AI verdicts | Yes | Yes | Yes | No |
| Take ownership, write notes | Yes | Yes | Yes | No |
| Start investigations, approve or reject a verdict | Yes | Yes | Yes | No |
| Run a query *Awaiting approval* | Yes | Yes | Yes | No |
| Start a SOAR playbook | Yes | Yes | Yes | No |
| Close their own alarms, or those without an owner | Yes | Yes | Yes | No |
| Assign to others | No | Yes | Yes | No |
| Close other people's alarms | No | Yes | Yes | No |
| Reopen a closed alarm | No | Yes | Yes | No |
| See sources and *System status* | Yes | Yes | Yes | No |
| See the list of users | No | Yes | Yes | No |
| Manage organizations, sources, integrations | No | No | Yes | No |
| Manage users, settings, guardrails | No | No | Yes | No |
| Read the audit log | No | No | Yes | No |

The **Super admin** manages tenants, shared models, enforced rules and the state of the platform. They do not see the tenants' alarms.

## Rules for everyone

- You cannot change your own role, customers or second factor: another administrator does.
- If your role or customers change, your sessions end and you sign in again.
- *All organizations, including future ones* saves assigning the analyst again at every new customer.
