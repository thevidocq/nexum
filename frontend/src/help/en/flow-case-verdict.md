# Verdict of a case

Each case has **a single verdict**, produced after the individual analysis of the alarms it contains.

```flow
lanes: Nexum, AI agent, Analyst
start 1.1 layers Case to analyse | Two or more related alarms.
alike 1.2 copy Identical alarms | A single investigation.
each 2.3 search Alarm investigations | One per alarm, with its own questions, queries and verdict.
rank 1.4 activity Main threat | Attacks first, then undetermined outcomes, then severity.
links 2.5 plug Case analysis | Classification and screening of the whole case.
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

- **Individual analyses first.** The *AI investigation* panel shows the phases of the case: *Classification* (the whole picture and the open questions), *Screening* (searches in the logs for what is missing only) and one *Verdict*. While individual alarms are being analysed the case stays at *Classification*, which uses their outcomes. The alarms being analysed are marked *In progress* in the *Alarms* section; the phases of each are on its own page.
- **Screening of the case.** It does not repeat the searches already made for the individual alarms: it checks whether they belong to the same attack, what happened between them, whether other hosts or accounts are involved and the questions left open. If the outcomes are already sufficient, it may run no search.
- **Outcomes acquired.** An alarm already analysed is not analysed again: its outcome is acquired and the analysis of the case starts from it, also when all the alarms concern the same threat. *Analyse the case and every alarm again* repeats the individual analyses too.
- **State of the alarms.** During the investigation of the case the *Alarms* section of the Overview gives the state of each one: *In progress*, *In queue* with its place, the outcome if already analysed, *Included in the analysis of the case* or *Assessed with* the number of the identical alarm.
- **Identical alarms.** Only alarms raised by the same rule with the same entities share one investigation. Every other alarm has its own; the investigations run in parallel, within the limit of the platform. If it finds that an alarm is a different activity, that alarm is set apart: its own verdict counts, if it was already analysed; otherwise it is analysed individually before the verdict of the case.
- **Reuse of analyses.** An alarm already analysed is not analysed again, unless its verdict was rejected.
- **Maximum number.** Up to 8 investigations per case, in addition to that of the main alarm, in order of severity. The other alarms are assessed in the verdict of the case.
- **Main threat.** If another alarm proves more serious, the verdict refers to that one and the change is recorded in the timeline.

## Rejection of the verdict

**The new investigation is not automatic.** In the rejection dialog the analyst decides whether to start it, with the option *Start a new investigation considering this reason*:

- **If selected**, the analysis of the case restarts from the classification, based on the reason given. Valid individual analyses are reused.
- **If not selected**, the verdict remains rejected and the case remains open, handled manually. With automatic analysis active, only an alarm added to the case later starts a new investigation.

## Composition of the case

The verdict assigns each alarm to one of the following groups:

| Group | Definition |
| --- | --- |
| **Correlated** | Alarms attributable to the threat or the activity of the verdict |
| **Not correlated** | Alarms assessed and concerning something else, with their own verdict |
| **To assess** | Alarms that arrived after the analysis, are not yet considered or whose tie is not proved |
| **Linked cases** | Other correlated cases or with entities in common |

## New alarms in the case

With automatic analysis active, the verdict is updated when new alarms arrive. A verdict awaiting a decision is never replaced: the new alarms are assessed after the analyst's decision, or on request with **Assess now**. The same applies to the alarms of a merged case: they remain *To assess*, and the approval of the earlier verdict does not close them.

## Repeating the analysis

The *More* menu offers two options:

- **Analyse the case again:** runs a new investigation of the case, with new queries, and reuses the analyses of the individual alarms.
- **Analyse the case and every alarm again:** repeats the analyses of the individual alarms as well, with longer times and higher consumption.

The new verdict has the section **Compared with the previous analysis**: alarms added and removed with the reason, and any change of main threat, outcome and severity.

The effects of the approval are described in [Approval of a case](?topic=flow-case-approval).
