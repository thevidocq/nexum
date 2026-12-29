# Roles and permissions

The role determines **the permitted operations**. The assigned organizations determine **the visible customers**.

| Role | Responsibility | Visible customers |
| --- | --- | --- |
| **Super admin** | Platform management. Does not handle alarms | None: administers the tenants |
| **Tenant admin** | Configuration of customers, sources, users and AI | All |
| **SOC lead** | Coordination of the shift | All |
| **Analyst** | Alarm handling | Those assigned |
| **Viewer** | Consultation, for customer contacts and auditors | Those assigned |

## Permission matrix

| Operation | Analyst | SOC lead | Tenant admin | Viewer |
| --- | --- | --- | --- | --- |
| View alarms and cases | Yes | Yes | Yes | Yes |
| View investigations and AI verdicts | Yes | Yes | Yes | No |
| Take ownership of alarms, add notes | Yes | Yes | Yes | No |
| Start investigations, approve or reject a verdict | Yes | Yes | Yes | No |
| Run a query *Awaiting approval* | Yes | Yes | Yes | No |
| Start a SOAR playbook | Yes | Yes | Yes | No |
| Close own alarms or alarms without an owner | Yes | Yes | Yes | No |
| Assign alarms to other analysts | No | Yes | Yes | No |
| Close alarms owned by other analysts | No | Yes | Yes | No |
| Reopen a closed alarm | No | Yes | Yes | No |
| View sources and *System status* | Yes | Yes | Yes | No |
| View the list of users | No | Yes | Yes | No |
| Manage organizations, sources and integrations | No | No | Yes | No |
| Manage users, settings and guardrails | No | No | Yes | No |
| View the audit log | No | No | Yes | No |

The **Super admin** manages tenants, shared models, enforced rules and the state of the platform, without visibility of the tenants' alarms.

## General rules

- Users cannot change their own role, organizations or second factor: another administrator must do so.
- A change of role or organizations ends the user's sessions and requires a new sign-in.
- The option *All organizations, including future ones* extends visibility to new customers automatically.
