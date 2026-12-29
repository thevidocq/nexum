# Introduction to Nexum

Nexum is a platform for security operations centres (SOC) that serve several customers. It ingests alarms from SIEMs, has them investigated by an AI agent and presents the analyst with **a reasoned verdict**, to approve or correct.

## Purpose

Every alarm requires recurring work: classification, log queries, search for related alarms, writing of the comment. Nexum performs it consistently and with full traceability. **The final assessment and the decision remain with the analyst.**

## Operating cycle

1. Nexum ingests the alarms from each customer's sources.
2. It recognises repeated alarms and groups related ones into a **case**.
3. The **AI agent** forms a hypothesis, queries the logs read only and proposes a **verdict** supported by evidence.
4. The **analyst** approves, edits or rejects the verdict.
5. On approval, Nexum writes the comment on the customer's incident and closes it.

The complete process is illustrated in [From alarm to closure](?topic=flow-alarm).

## Essential terminology

| Term | Definition |
| --- | --- |
| **Tenant** | The company that uses Nexum, for example an MSSP |
| **Organization** | A customer managed by the tenant |
| **Source** | The SIEM of an organization, where its alarms originate |
| **Alarm** | An incident ingested from a source |
| **Case** | Two or more related alarms, handled together |
| **Investigation** | The AI agent's activity on an alarm or a case |
| **Verdict** | The proposed conclusion: outcome, confidence, evidence and comment |

The full list is in the [Glossary](?topic=glossary).

## Reading paths

- **Analyst:** [Alarm queue](?topic=queue), then [Verdict and approval](?topic=verdict).
- **Tenant admin:** [Onboarding a customer](?topic=flow-new-organization), then [Guardrails](?topic=guardrails).
- **Troubleshooting:** [Problems and solutions](?topic=trouble).

The guide shows each user the topics relevant to their role.
