# How the AI agent works

The agent always follows the same method: hypothesis, questions, search, verdict. Every step stays written and can be read again.

```flow
lanes: AI agent, Nexum, Data, Mentis
read 1.1 bell Reads the alarm | Title, entities, tactics and the alarms of the case.
context 4.2 file Customer's context | Procedures and assets, if the customer has a knowledge base.
class 1.3 funnel Classification | Category, hypothesis and questions to verify.
query 1.4 search Chooses the search | A query, an integration or the related alarms.
limits 2.5 shield Check of the limits | Read only, period, tables and number of queries.
logs 3.6 activity Logs and integrations | The customer's source, EDR, identity, tickets.
result 1.7 spark Weighs the results | Answers the questions or searches again.
verdict 1.8 file Writes the verdict | Outcome, confidence, evidence and comment.
check 2.9 shield Verdict check | Fixed rules and a checker model.
ready 2.10 check-circle Ready for the analyst | In the queue, to approve or to assess.
read > context
context > class
class > query
query > limits
limits > logs
logs > result
result > query : Another search
result > verdict
verdict > check
check > verdict : To correct
check > ready
```

Without Mentis the agent goes straight from reading to classification.

## The three phases

### 1. Classification

The agent reads the alarm and writes category, hypothesis, rationale and questions. It runs no query yet. The questions are only about what the logs can tell.

### 2. Screening

To answer the questions the agent can use:

| Tool | What it is for |
| --- | --- |
| **Query** | Searches the logs of the customer's source, always read only |
| **Correlation** | Looks for other alarms with the same account, host or address, last 30 days |
| **Lookup** | Reads tickets, devices, users and reputation from the integrations |
| **Consultation** | Asks Mentis for the customer's procedures and assets |
| **Guidance** | Reads what to verify for another threat, when it finds signs of it |

### 3. Verdict

The agent chooses **the most probable explanation** and puts the doubt in the confidence. It says *Undetermined* only when the logs of the activity are missing or two explanations weigh the same.

## What it cannot do

- Close, approve or send anything to the source.
- Write or delete data with a query.
- Read another customer's data.
- Start a playbook: it can only propose one.
- Change the alarm's severity: it proposes one.

## Several investigations together

A few investigations run at a time, 2 at first on the whole platform. The others wait in the order they were asked for: *In queue 1 of 5* is the next to start.

The full list of the limits is in [Guardrails](?topic=guardrails).
