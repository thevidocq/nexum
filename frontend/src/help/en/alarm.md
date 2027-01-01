# Alarm page

Brings together the information and commands required to assess an alarm.

## Header

Shows title, organization, source and incident number. **The number is a link** to the incident in the SIEM. If the alarm belongs to a case, a link to the case is also present.

On the right are the main command (*Take ownership*, *Close with outcome* or *Reopen*) and the **More** menu.

## More menu

| Group | Commands |
| --- | --- |
| **State** | Set waiting for organization, Escalate, Back in charge, Close with outcome |
| **Assignment** | Assign, Release |
| **AI investigation** | Start the investigation again |
| **Occurrences** | Not part of the series |

Only the commands permitted by the user's role and by the alarm's state are shown.

## AI investigation panel

Located below the alarm's details. Depending on progress it shows:

- **Start**, if no investigation has been run. If the alarm is part of a case, a window asks what to analyse: *Analysis of the alarm* starts the analysis of the alarm only, *Whole case* starts the analysis of the case and opens its page. Alarms already analysed are not analysed again.
- **Case being analysed**, with the link to the case, if its analysis is in progress.
- **Classification › Screening › Verdict**, during the investigation, with the command *Stop*.
- **In queue 2 of 5**, if the investigation awaits execution.
- **The proposed verdict**, with the decision commands described in [Verdict and approval](?topic=verdict).
- **The reason for the interruption**, if the investigation failed, with the command *Start again*.

## Tabs

| Tab | Content |
| --- | --- |
| **Overview** | Description of the detection, MITRE tactics, entities involved and occurrences |
| **Investigation** | Hypothesis, questions with their answers and searches run by the agent |
| **Attack graph** | Chronological reconstruction of the attack |
| **Timeline** | Record of activities, with author and time, duration of each investigation, and entry of notes |

The command **Original event**, in *Overview*, shows the data in the format received from the SIEM.

## Relations

In the *Overview* tab, next to *Involved entities*, the command **Show relations** opens a graph.

- **Alarm in a case:** the graph of the case, with the alarm already selected. Described in *Cases*, section *Relations*.
- **Alarm not in a case:** the alarm and its entities. Under each entity is the number of other alarms of the same organization that contain it, over the last 30 days. With no selection, the panel under the graph shows the summary of the alarm.

Selecting an entity shows its alarms in the graph and in the list below it; a second selection hides them. At most 20 alarms are shown for each entity, open and most severe first; **Open list** opens all of them in the queue. For an indicator, its reputation is shown too.

## Repeated alarms

An alarm repeats another when it has the same rule and all the same entities: account, host, addresses, files. The same alarm on another host is a distinct alarm, with its own analysis. For a repeated alarm the queue shows a single row. The **Occurrences** section, in *Overview*, lists the repetitions, which follow the investigation of the first alarm and are closed with it.

If an occurrence concerns a distinct event, the analyst can separate it with **More › Not part of the series**. Nexum separates it on its own when the source adds to it an entity that the first alarm does not have.

## Manual closure

**Close with outcome** requires an outcome and a note. It is used when there is no verdict or when the analyst's conclusion differs from the proposed one. Manual closure takes effect **in Nexum only**: the incident in the SIEM is updated exclusively by the approval of a verdict.

The outcome *Duplicate* requires the original alarm.
