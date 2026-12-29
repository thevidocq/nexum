# How a case is born

Every alarm that arrives goes through these checks. They are fixed rules, without AI, and run within half a minute of the import.

```flow
lanes: Check, Result, Analysis
new 1.1 bell New alarm | Just imported from the source.
repeat 1.2 copy Is it repeated? | Same rule and same entity as an open alarm, within 24 hours.
series 2.2 layers Joins the series | Follows the first alarm and closes with it.
common 1.4 search Values in common? | Same account, host or public IP as another open alarm.
alone 2.4 bell Stays alone | Worked as a single alarm.
active 1.6 clock Is a case active? | An open case, recent and not full.
join 2.6 layers Joins the case | To verify until the verdict is approved.
born 2.8 plus A case is born | With at least two alarms.
study 3.9 spark Investigation of the case | One verdict on all the alarms.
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

An alarm that joins an existing case is analysed too: the verdict of the case is updated to take it into account.

## The rules

| Rule | First value | Where to change it |
| --- | --- | --- |
| An alarm is repeated if it comes within | 24 hours | *AI analysis › Correlation* |
| Entities that join | Account, host, public IP | *AI analysis › Correlation* |
| A case accepts alarms if its last one is younger than | 24 hours | *AI analysis › Correlation* |
| Maximum age of a case | 7 days | *AI analysis › Correlation* |
| A host or a public IP joins only within | 6 hours | *AI analysis › Correlation* |
| Alarms per case | 30 | *Guardrails* |
| A value in more than | 15 alarms does not join | *Guardrails* |

## Why some alarms are not joined

- **They only share a private IP.** An internal address never joins.
- **The value is too common**, like a gateway or a scanner: it would join unrelated alarms.
- **Too much time has passed.** The same server is in the alarms of different people: days apart it says nothing.
- **The alarm had been taken out of that case.** It does not go back on its own; you can put it back.

## When the case is closed, old or full

A new related alarm stays alone and says *related to CASE-n*. If another one comes with something in common, the two form a new case that **continues** the earlier one.

## When an alarm matches two cases

It joins the one with more values in common, and Nexum **proposes** to merge the two. It never merges them on its own: you decide with *Merge* or *Dismiss*.

A case always has at least two alarms. If one is left, the case is dissolved and the alarm is single again.
