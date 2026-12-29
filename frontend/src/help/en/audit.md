# Audit log

Records **author, operation and date** of every relevant activity. The records cannot be modified or deleted, not even by administrators.

## Recorded events

- Successful, denied and failed sign-ins.
- Changes to users, organizations, sources, integrations, settings, guardrails and prompts.
- Operations on alarms and cases: ownership, closure, approval, rejection.
- Queries run on the customers' data, with author and tables queried. Text and results are kept only in the investigation.
- Updates of the sources and starts of playbooks.

Automatic operations have *System* as their author.

## Search

The available filters are **actor**, **action**, **target** and **outcome**, confirmed with *Apply*. Opening a row shows the details and the values before and after the change.

| Verification | Filter |
| --- | --- |
| Change of a limit | Action: change of a guardrail |
| Approval of a verdict | Target: number of the alarm |
| Attempts to access an account | Outcome: *Denied* or *Failed*. Actor: e-mail of the account |

For the history of a single alarm its **Timeline** tab is available.

## Export

**Export CSV** generates a file with the filtered rows, up to 50,000, starting from the most recent. The format is suitable for delivery during an audit.

## Request ID

The detail of each record includes a **Request ID**, which allows the server administrator to identify the same operation in the technical logs.
