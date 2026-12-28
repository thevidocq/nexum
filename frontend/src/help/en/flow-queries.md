# Queries beyond the limits

Every query of the agent goes through two checks before it reaches the source. The first can **refuse** it, the second can **hold** it for an analyst.

```flow
lanes: AI agent, Nexum, Source, Analyst
ask 1.1 search Prepares the query | With its purpose and the period to read.
safe 2.2 lock Is it safe? | Read only, existing tables, exact dates.
refused 1.4 x Refused | The agent reads the reason and corrects it.
limit 2.5 sliders Within the limits? | Number, period and allowed tables.
wait 4.6! user Awaiting approval | The analyst runs it, edits it or dismisses it.
run 3.7 activity Run | The source answers.
result 1.8 spark Result to the agent | It becomes a step of the investigation.
ask > safe
safe > refused : No
safe > limit : Yes
limit > wait : No
limit > run : Yes
wait > run : Run
run > result
```

## When it is refused

- It tries to write, delete or send data.
- It uses a table that does not exist in that source.
- It counts time *from now*, for example "last 4 hours". On yesterday's alarm it would read the wrong hours.

A refused query never reaches the source and **does not use up** the limit.

## When it waits for an analyst

| Reason shown | Guardrail to look at |
| --- | --- |
| The investigation's query budget is spent | *Queries per investigation* (10) |
| The time window is longer than allowed | *Period of a query* (168 hours) |
| The table is not among those allowed | *Allowed tables* (all) |
| The policy asks for approval of every query | *Approval of every query* (off) |

## What to do with a query *Awaiting approval*

1. Open the **Investigation** tab: the rows *Awaiting approval* show the query's text and the reason.
2. **Run** starts it, **Edit** lets you correct it first, **Dismiss** discards it.
3. If you want the agent to use it in the verdict, write in **Ask the agent** what it should assess again.

Only successful queries count: those in error do not use up the limit. A request with *Ask the agent* has a limit of its own.

> If you often see that the query budget is spent, ask an administrator to raise **Queries per investigation**. More queries give more answers, and use more tokens.
