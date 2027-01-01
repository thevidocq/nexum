# Creation of a case

Every ingested alarm goes through the following checks, based on deterministic rules and not on the AI agent. Processing takes place within 30 seconds of ingestion.

```flow
lanes: Check, Result, Analysis
new 1.1 bell New alarm | Ingested from the source.
repeat 1.2 copy Repeated alarm? | Same rule and all the same entities as an open alarm, within 24 hours.
series 2.2 layers Added to the series | The alarm follows the first of the series.
common 1.4 search Entities in common? | Same account, host or public IP as another open alarm.
alone 2.4 bell Single alarm | Handled individually.
active 1.6 clock Active case? | Open case, recent and within the maximum number of alarms.
join 2.6 layers Added to the case | To verify until the verdict is approved.
born 2.8 plus New case | Consisting of at least two alarms.
study 3.9 spark Case analysis | Automatic if configured, otherwise started by the analyst.
new > repeat
repeat > series : Yes
repeat > common : No
common > alone : No
common > active : Yes
active > join : Yes
active > born : No
born > study
join v> study
```

The investigation of the case begins automatically only if *Automatic analysis* is active for the organization. Otherwise it is started by the analyst.

With grouping turned off, cases are created only by the analyst. The investigation still assesses every alarm of the case.

## Grouping criteria

| Criterion | Default value | Configuration |
| --- | --- | --- |
| Interval within which an alarm is considered repeated | 24 hours | *AI analysis › Correlation* |
| Entities used for grouping | Account, host, public IP | *AI analysis › Correlation* |
| Maximum inactivity of a case to accept new alarms | 24 hours | *AI analysis › Correlation* |
| Maximum duration of a case | 7 days | *AI analysis › Correlation* |
| Maximum interval for hosts and public IPs | 6 hours | *AI analysis › Correlation* |
| Maximum number of alarms per case | 30 | *Guardrails* |
| Maximum number of alarms with the same value | 15 | *Guardrails* |

## Exclusion conditions

- **Only a private IP in common.** Internal addresses are not used for grouping.
- **Value too common**, such as a gateway or a scanner, which would produce meaningless correlations.
- **Excessive time interval.** The presence of the same server in alarms distant in time is not a correlation.
- **Alarm previously removed from the case.** It is not added again automatically; the analyst can restore it.

## Case closed, expired or full

A new related alarm remains single, marked *related to CASE-n*. When a further alarm with entities in common arrives, a new case is created and recorded as the **continuation** of the previous one.

## Match with several cases

The alarm is associated with the case with the most entities in common, and Nexum **proposes** merging the two cases. The analyst decides, with *Merge* or *Dismiss*.

A case not decided yet always contains at least two alarms. If only one remains, the case is removed and the alarm is single again. A case already decided stays, even with one alarm.
