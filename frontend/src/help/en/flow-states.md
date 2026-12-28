# The life of an alarm

The states of an alarm and who can change them. The state says who is working on it; the outcome says how it ended.

```flow
lanes: Work, Other states
new 1.1 bell New | Imported, nobody works on it.
series 2.1 copy In series | Repeats an open alarm and follows the first of the series.
ack 1.3! user In charge | An analyst owns it and works on it.
waiting 2.4 clock Waiting | An answer from the customer is needed.
escalated 2.6 alert-triangle Escalated | The customer is involved, containment under way.
closed 1.8 check-circle Closed | Closed with an outcome and a note.
new > series : Repeats
new > ack : Take ownership
ack > waiting : Wait
ack > escalated : Escalate
ack > closed : Close with outcome
closed > ack : Reopen
```

| State | Meaning | Who changes it |
| --- | --- | --- |
| **New** | Imported, without an owner | Nexum |
| **In series** | The same alarm as one already open. Not worked on its own: it closes with the first | Nexum; an analyst can separate it |
| **In charge** | An analyst owns it | Whoever takes it, or assigns it |
| **Waiting for organization** | The customer has to answer | The alarm's owner |
| **Escalated** | The customer is involved, containment under way | The alarm's owner |
| **Closed** | Closed with an outcome and a note | The owner, or an approval |

## Who can do what

- **Take ownership:** any analyst, on an alarm without an owner. If two people press together the first one gets it, and the other sees the colleague's name.
- **Assign:** SOC lead and Tenant admin, to anyone who can work on that organization.
- **Change state, Release:** the alarm's owner, the SOC lead or the Tenant admin.
- **Close with outcome:** the same people, and any analyst when the alarm has no owner. Outcome and note are required.
- **Reopen:** SOC lead and Tenant admin. The alarm goes back in charge of its owner, or to *New* when it has none.

## Good to know

- From *Waiting* and *Escalated* you go back with **Back in charge**, move from one to the other, or close.
- **Release** takes an alarm *In charge* back to *New*, without an owner.
- The open alarms of a case always share state and owner: changing one changes them all.
- An alarm in charge but untouched for hours shows in the **Stalled** view (4 hours, changed in *Settings*).

The possible outcomes are in [States and outcomes](?topic=outcomes).
