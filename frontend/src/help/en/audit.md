# Audit log

The record of **who did what and when**. It cannot be changed or deleted, not even by an administrator.

## What it records

- Sign-ins that succeeded, were denied or failed.
- Changes to users, organizations, sources, integrations, settings, guardrails and prompts.
- Actions on alarms and cases: ownership, closure, approvals, rejections.
- Queries run on the customers' data, by whom and on which tables. The text and the results stay in the investigation only.
- Updates sent to the source and playbooks started.

Automatic actions have *System* as their actor.

## Searching

Filter by **actor**, **action**, **target** and **outcome**, then press *Apply*. Press a row to see the details, with the values before and after.

| Question | How to search |
| --- | --- |
| Who changed a limit? | Action: change of a guardrail |
| Who approved this verdict? | Target: the alarm's number |
| Is someone trying to use an account? | Outcome: *Denied* or *Failed*, actor: the e-mail |

For a single alarm its **Timeline** tab is handier.

## Exporting

**Export CSV** downloads the filtered rows. At most 50,000, from the latest: filter before exporting. It is the format to give to an auditor.

## The request ID

Opening a row you find its **Request ID**. Give it to whoever runs the server: with it they find the same operation in the technical logs.
