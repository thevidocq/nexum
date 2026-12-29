# Verdict of a case

Each case has **a single verdict**, produced after the individual analysis of the alarms it contains.

```flow
lanes: Nexum, AI agent, Analyst
start 1.1 layers Case to analyse | Two or more related alarms.
alike 1.2 copy Equivalent alarms | Grouped in a single investigation.
each 2.3 search Alarm investigations | One per alarm, with its own questions, queries and verdict.
rank 1.4 activity Main threat | Attacks first, then undetermined outcomes, then severity.
links 2.5 plug Case investigation | Classification and search for the links between the alarms.
verdict 2.6 file Single verdict | On the main threat, with the assessment of every alarm.
check 1.7 shield Verdict check | Control of the values and evidence cited.
decide 3.8! user Decision | Approval, editing or rejection of the verdict.
again 3.5! user New investigation? | The analyst's choice, in the rejection dialog.
open 3.3 clock Manual handling | The case remains open, handled by the analyst.
start > alike
alike > each
each > rank
rank > links
links > verdict
verdict > check
check > decide
decide > again : Reject
again > links : Yes
again > open : No
```

## Processing rules

- **Individual analyses first.** Progress is shown by *Alarms of the case 3/7*. The verdict of the case is produced when all the analyses are complete.
- **List of the alarms.** During the investigation of the case all its alarms are listed, each with its state: *In progress*, *In queue*, *Already analysed* (with the outcome) or *Assessed in this investigation*. *Also covers* names the equivalent alarms.
- **Redoing the verdict.** *Redo the case's verdict* runs the investigation of the case again, with new queries, and reuses the analyses of the individual alarms. *Redo every alarm and the verdict* repeats those as well.
- **Equivalent alarms.** Alarms raised by the same rule on the same account or host share one investigation.
- **Reuse of analyses.** An alarm already analysed is not analysed again, unless its verdict was rejected.
- **Maximum number.** Up to 8 investigations per case, in addition to that of the main alarm, in order of severity. The other alarms are assessed in the verdict of the case.
- **Main threat.** If another alarm proves more serious, the verdict refers to that one and the change is recorded in the timeline.

## Rejection of the verdict

**The new investigation is not automatic.** In the rejection dialog the analyst decides whether to start it, with the option *Start a new investigation considering this reason*:

- **If selected**, the investigation of the case restarts from the classification, based on the reason given. Valid individual analyses are reused.
- **If not selected**, the verdict remains rejected and the case remains open, handled manually.

## Composition of the case

The verdict assigns each alarm to one of the following groups:

| Group | Definition |
| --- | --- |
| **Same attack** | Alarms attributable to the verdict's threat |
| **Unrelated** | Alarms assessed and concerning something else, with their own verdict |
| **To assess** | Alarms that arrived after the analysis or are not yet considered |
| **Linked cases** | Other cases with the same attack or with entities in common |

If the verdict is not malicious, the first group is called *Same activity*.

## New alarms in the case

With automatic analysis active, the verdict is updated when new alarms arrive. A verdict awaiting a decision is never replaced: the new alarms are assessed after the analyst's decision, or on request with **Assess now**.

## Repeating the analysis

The *More* menu offers two options:

- **Redo the case's verdict:** keeps the individual analyses and produces the verdict only.
- **Redo every alarm and the verdict:** repeats the whole analysis, with longer times and higher consumption.

The effects of the approval are described in [Approval of a case](?topic=flow-case-approval).
