# Alarm lifecycle

Describes the states of an alarm, the permitted transitions and the authorized roles. The state indicates the progress of handling; the outcome indicates its conclusion.

```flow
lanes: Handling, Other states
new 1.1 bell New | Ingested, without an owner.
series 2.1 copy In series | Repetition of an open alarm, whose handling it follows.
ack 1.3! user In charge | Assigned to a responsible analyst.
waiting 2.4 clock Waiting | Awaiting an answer from the customer.
escalated 2.6 alert-triangle Escalated | Customer involved, containment under way.
closed 1.8 check-circle Closed | Concluded with an outcome and a note.
new > series : Repetition
new > ack : Ownership
ack > waiting : Wait
ack > escalated : Escalation
ack > closed : Closure with outcome
closed ^> ack : Reopening
```

| State | Definition | Transition performed by |
| --- | --- | --- |
| **New** | Ingested alarm, without an owner | Nexum |
| **In series** | Repetition of an open alarm. Closed together with the first of the series | Nexum; the analyst can separate it |
| **In charge** | Alarm assigned to an analyst | Analyst, SOC lead, Tenant admin |
| **Waiting for organization** | An answer from the customer is awaited | Owner of the alarm |
| **Escalated** | Customer involved, containment under way | Owner of the alarm |
| **Closed** | Alarm concluded with outcome and note | Owner of the alarm, or approval of the verdict |

## Operations and authorized roles

- **Take ownership:** any analyst, on an alarm without an owner. With simultaneous requests the first one recorded prevails; the second analyst is shown the name of the owner.
- **Assign:** SOC lead and Tenant admin, to users enabled for the organization.
- **Change of state and Release:** owner of the alarm, SOC lead and Tenant admin.
- **Close with outcome:** the same roles and, for alarms without an owner, any analyst. Outcome and note are mandatory.
- **Reopen:** SOC lead and Tenant admin. The alarm returns to its previous owner or, without one, to the state *New*. On the page of a closed case all the alarms closed with the outcome of the case are reopened together; those closed with another outcome stay closed and are listed in the confirmation window.

## Transition rules

- From *Waiting* and *Escalated* the alarm can return to *In charge* with **Back in charge**, move from one to the other, or be closed.
- **Release** returns an alarm *In charge* to the state *New*, without an owner.
- The open alarms of a case share state and owner: every change applies to all.
- An owned alarm without activity for the configured period appears in the view **Stalled** (4 hours, configurable in *Settings*).

The available outcomes are described in [States and outcomes](?topic=outcomes).
