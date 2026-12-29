# Queries beyond the limits

Every query of the agent undergoes two checks before being sent to the source. The first can **refuse** it; the second can **hold** it for the analyst.

```flow
lanes: AI agent, Nexum, Source, Analyst
ask 1.1 search Query drafting | With objective and reference period.
safe 2.2 lock Query permitted? | Read only, existing tables, exact dates.
refused 1.4 x Query refused | The agent receives the reason and can correct it.
limit 2.5 sliders Within the limits? | Number, period and allowed tables.
wait 4.6! user Awaiting approval | Execution, editing or dismissal by the analyst.
run 3.7 activity Execution | Interrogation of the source.
result 1.8 spark Result | Recorded as a step of the investigation.
ask > safe
safe > refused : No
safe > limit : Yes
limit > wait : No
limit > run : Yes
wait > run : Run
run > result
```

## Reasons for refusal

- Attempt to write, delete or send data.
- Use of a table that does not exist in the source.
- Period relative to the current moment, for example "last 4 hours", not consistent with the date of the alarm.

A refused query does not reach the source and **does not count** towards the limit.

## Reasons for holding

| Reason shown | Reference guardrail |
| --- | --- |
| The investigation's query budget is spent | *Queries per investigation* (10) |
| The time window is longer than allowed | *Period of a query* (168 hours) |
| The table is not among those allowed | *Allowed tables* (all) |
| The policy asks for approval of every query | *Approval of every query* (off) |

## Handling a held query

1. Open the **Investigation** tab: the rows *Awaiting approval* show the query text and the reason.
2. Select **Run** to execute it, **Edit** to correct it or **Dismiss** to discard it.
3. To include the result in the assessment, send a request with **Ask the agent**: running the query alone does not update the verdict.

The limit counts only successful queries. Each request sent with *Ask the agent* has a separate limit.

> If queries are held frequently, the Tenant admin can raise **Queries per investigation**. A higher value answers more questions and increases token consumption.
