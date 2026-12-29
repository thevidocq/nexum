# Updating the source

When you approve a verdict, Nexum writes the comment on the customer's incident and closes it, if so set. The update goes through a queue, so nothing is lost when the source cannot be reached.

```flow
lanes: Analyst, Nexum, Source
approve 1.1! user Approves | With the comment, edited or not.
queue 2.2 file Queued | Together with the approval, in the same moment.
send 2.3 refresh Sends | Up to 10 attempts, further and further apart.
done 3.4 check-circle Incident updated | Comment written and incident closed.
failed 2.6 alert-triangle Not sent | With the reason, on the page and in the Timeline.
again 1.7! user Send again | After solving the cause.
approve > queue
queue > send
send > done : Sent
send > failed : Failed
failed > again
again > send
```

## What is sent

| Source | Comment | Closure |
| --- | --- | --- |
| **Microsoft Sentinel** | On the incident, formatted | Status *Closed* with the classification |
| **Splunk Enterprise Security** | On the notable, plain text | Closed status |
| **Google Security Operations** | On the case, plain text | The case is closed |

The severity is never sent. The comment is exactly the one you see before approving.

## The state of the update

Under the comment you always read where it stands:

- **Nothing sent:** the verdict is not approved yet.
- **Sending:** it is queued, usually for a few seconds.
- **Attempt n failed, trying again:** Nexum tries again on its own.
- **Sent:** with date and time.
- **Not sent:** someone has to act. Read the reason, solve it and press **Send again**.

## Frequent reasons for *Not sent*

| Reason | What to do |
| --- | --- |
| Missing permissions | The source's account cannot write. See the permissions in [Sources](?topic=sources) |
| The source is turned off in Nexum | Turn it on, then *Send again* |
| Incident not found | It was deleted or merged in the SIEM: there is nothing else to send |

## Who decides whether to send

The guardrail **Source updates** has three values:

- **After an analyst's approval** (at first).
- **Automatic for benign and false positives**, above a confidence threshold.
- **Never:** the approval records the verdict and the analyst updates the SIEM by hand.
