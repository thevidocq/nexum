# Attack graph

Shows the **chronological** reconstruction of the attack for an alarm or a case. It is generated with the verdict.

## Reading the graph

- **The columns correspond to hours.** Intervals without events are compressed: *+5 h* indicates five hours without events.
- **Each box represents an event**, with description, time, entity concerned and MITRE tactic.
- **The arrows** connect an event to the previous one concerning the same entity.

The arrows are determined by a rule of Nexum, not by the AI agent. They indicate a sequence in time on the same entity, **not** a causal relationship.

## Event status

| Status | Meaning |
| --- | --- |
| **Confirmed** | Event documented by the data of an investigation step |
| **Suspected** | Event considered probable by the agent, without confirming data |
| **Ruled out** | Hypothesis verified and discarded, shown separately |

An event declared confirmed without supporting data is reclassified by Nexum as *Suspected*.

Each event states the investigation **step** it originates from, which gives access to the log rows.

## Use

- Illustrate the dynamics of the attack to the customer or to the SOC lead.
- Identify **undocumented intervals**, for example between a sign-in and the deletion of the logs.
- Verify the consistency between the verdict's summary and the sequence of events.

On mobile devices the hours are arranged vertically, without arrows.

## No content

The tab always states the reason: investigation not run, investigation in progress, no verdict, or no suspicious event. The last condition is normal for a false positive.
