# The alarm's page

Everything you need to decide on an alarm, from top to bottom.

## Header

Title, customer, source and incident number. **The number is a link:** it opens the incident in the SIEM. If the alarm is in a case, there is a link to the case too.

On the right are the main button (*Take ownership*, *Close with outcome* or *Reopen*) and the **More** menu.

## The More menu

| Group | Entries |
| --- | --- |
| **State** | Set waiting for organization, Escalate, Back in charge, Close with outcome |
| **Assignment** | Assign, Release |
| **AI investigation** | Start the investigation again |
| **Occurrences** | Not part of the series |

You only see what your role and the alarm's state allow.

## The AI band

Under the details. Depending on the moment it shows:

- **Start**, if nobody has investigated yet.
- **Classification › Screening › Verdict**, while the agent works, with *Stop*.
- **In queue 2 of 5**, if it waits for its turn.
- **The proposed verdict**, with the buttons to decide. See [Verdict and approval](?topic=verdict).
- **The reason**, if the investigation failed, with *Start again*.

## The tabs

| Tab | Content |
| --- | --- |
| **Overview** | Description of the detection, MITRE tactics, entities involved, occurrences, related alarms |
| **Investigation** | Hypothesis, questions with their answers, every search the agent made |
| **Attack graph** | The attack, hour by hour |
| **Timeline** | Everything that happened, with who and when. You add notes here |

**Original event**, in *Overview*, shows the data as the SIEM sent it.

## Series

When the same alarm repeats, Nexum keeps one row in the queue. In *Overview* the **Occurrences** section lists the repetitions. They follow the first one's investigation and close with it.

If a repetition is really something else, open it and choose **More › Not part of the series**: it becomes an alarm of its own.

## Closing by hand

**Close with outcome** asks for an outcome and a note. Use it when there is no verdict, or when your conclusion is different. Closing by hand is **in Nexum**: only the approval of a verdict updates the incident in the SIEM.

For *Duplicate* you must name the original alarm.
