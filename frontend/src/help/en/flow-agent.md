# Investigation method of the AI agent

The agent applies a constant method: hypothesis, questions, search, verdict. Every step is recorded and can be consulted.

```flow
lanes: AI agent, Nexum, Data, Mentis
read 1.1 bell Alarm reading | Title, entities, tactics and alarms of the case.
context 4.2 file Customer context | Procedures and assets, if a knowledge base is available.
class 1.3 funnel Classification | Category, hypothesis and questions to verify.
query 1.4 search Choice of search | Query, integration or related alarms.
limits 2.5 shield Limit control | Read only, period, tables and number of queries.
logs 3.6 activity Logs and integrations | Customer's source, EDR, identity, ticketing.
result 1.7 spark Analysis of results | Answer to the questions or new search.
verdict 1.8 file Verdict drafting | Outcome, confidence, evidence and comment.
check 2.9 shield Verdict check | Deterministic rules and checker model.
ready 2.10 check-circle Verdict available | In the queue, for the analyst's decision.
read > context
context > class
class > query
query > limits
limits > logs
logs > result
result ^> query : New search
result > verdict
verdict > check
check > verdict : Correction
check > ready
```

Without Mentis, the classification directly follows the reading of the alarm.

## Investigation phases

### 1. Classification

The agent analyses the alarm and defines category, hypothesis, rationale and questions. No query is run in this phase. The questions concern only elements that can be verified in the logs.

### 2. Screening

To answer the questions the agent has the following tools:

| Tool | Function |
| --- | --- |
| **Query** | Interrogation of the source's logs, read only |
| **Correlation** | Search for alarms with the same account, host or address in the last 30 days |
| **Lookup** | Reading of tickets, devices, users and reputation from the integrations |
| **Consultation** | Request to Mentis for the customer's procedures and assets |
| **Guidance** | Consultation of the guidelines for a further threat category |

Before proposing a malicious outcome, the agent looks for a legitimate cause: it searches the accounts, hosts and resources involved both for what they did and for what was done to them, and for a change made shortly before that explains the activity. An attack is called *confirmed* only when the logs leave no other reasonable explanation, otherwise *probable*.

When the evidence shows an attack, the agent looks for its start: it repeats the decisive queries on the earlier periods as long as they find traces. It stops at a period without traces, or when the source's data or the available queries end, and the verdict reports when the attack began and the period examined. The limit *Period of a query* applies to a single query: a longer period takes more queries.

### 3. Verdict

The agent selects **the most probable explanation** and expresses the remaining uncertainty in the confidence. The outcome *Undetermined* is used only when the logs of the activity are missing or two explanations are equivalent.

Before the verdict is presented, the checker model verifies it and asks what was not looked for, beginning with the start of the attack and a possible legitimate cause. When a decisive search is missing, the agent resumes the screening once, with queries set aside for this (*Queries for the check*, 10 by default), and chooses how to proceed.

## Operations not permitted

- Closure of alarms, approval of verdicts and updates of the source.
- Writing or deletion of data through queries.
- Access to the data of other customers.
- Start of playbooks: the agent can only propose them.
- Change of the alarm's severity: the agent can only propose it.

## Simultaneous investigations

The number of investigations running at the same time is defined at platform level (default: 2). The following ones wait in order of request: *In queue 1 of 5* is the next to be executed.

The complete list of limits is in [Guardrails](?topic=guardrails).
