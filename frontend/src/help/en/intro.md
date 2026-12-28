# What Nexum is

Nexum collects the alarms from the customers' SIEMs, has an AI agent analyse them, and brings the analyst **a verdict that is already explained**, to approve or to correct.

## The problem it solves

A SOC with many customers gets more alarms than it can investigate in depth. Each one needs the same work: understand what it is about, query the logs, look for similar alarms, write a comment. Nexum does this work and leaves to the person the part that matters: **deciding**.

## How it works, in short

1. Nexum reads the alarms from each customer's sources.
2. It recognises the repeated ones and joins those that are related in a **case**.
3. The **AI agent** forms a hypothesis, queries the logs read only and proposes a **verdict** with its evidence.
4. The **analyst** approves, edits or rejects.
5. Nexum writes the comment on the customer's incident and closes it.

The whole path, with its drawing, is in [From the alarm to the closure](?topic=flow-alarm).

## The words to know

| Term | Meaning |
| --- | --- |
| **Tenant** | The company that uses Nexum, for example an MSSP |
| **Organization** | A customer of the tenant |
| **Source** | The SIEM of an organization, where its alarms come from |
| **Alarm** | An incident read from a source |
| **Case** | Two or more alarms that look like the same story |
| **Investigation** | The AI agent's work on an alarm or a case |
| **Verdict** | The proposed conclusion: outcome, confidence, evidence, comment |

The others are in the [Glossary](?topic=glossary).

## Where to begin

- **Are you an analyst?** Read [Alarm queue](?topic=queue), then [Verdict and approval](?topic=verdict).
- **Do you run the tenant?** Begin with [A new customer from scratch](?topic=flow-new-organization) and [Guardrails](?topic=guardrails).
- **Is something wrong?** Go to [Common problems](?topic=trouble).

This guide shows only the topics that concern your role.
