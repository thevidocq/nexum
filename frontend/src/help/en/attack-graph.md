# Attack graph

The attack **hour by hour**, in the *Attack graph* tab of an alarm or a case. It comes with the verdict.

## How to read it

- **The columns are hours.** Empty hours are squeezed: *+5 h* means five hours without events.
- **Each box is an event:** what happened, when, to whom, with its MITRE tactic.
- **The arrows** tie an event to the earlier one about the same entity.

Nexum draws the arrows with a rule, not the AI. They mean "same entity, before and after", **not** "it caused".

## The status of an event

| Status | Meaning |
| --- | --- |
| **Confirmed** | A step of the investigation holds the data that shows it |
| **Suspected** | The agent thinks it is likely, but no data proves it |
| **Ruled out** | A hypothesis checked and discarded, listed apart |

An event the agent calls confirmed without data behind it is turned to *Suspected* by Nexum.

Each event names the **step** of the investigation it comes from. Open it to see the log rows.

## What it is for

- Explaining the attack to a colleague or to the customer in a minute.
- Seeing the **gaps**: is something missing between the sign-in and the deletion of the logs?
- Checking that the verdict's summary respects the order of the events.

On a phone the hours are one under the other, without arrows.

## When it is empty

The tab always says why: no investigation, one in progress, no verdict, or no suspicious event. The last is normal for a false positive.
