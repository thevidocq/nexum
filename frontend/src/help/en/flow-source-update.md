# Source update

When a verdict is approved, Nexum writes the comment on the customer's incident and, if configured, closes it. The update is managed by a persistent queue, which guarantees delivery even when the source is temporarily unavailable.

```flow
lanes: Analyst, Nexum, Source
approve 1.1! user Approval | With the final comment.
queue 2.2 file Queueing | At the same time as the approval.
send 2.3 refresh Sending | Up to 10 automatic attempts, at increasing intervals.
done 3.4 check-circle Incident updated | Comment recorded and incident closed.
failed 2.6 alert-triangle Not sent | Reason shown on the page and in the Timeline.
again 1.7! user Send again | Command of the analyst, after resolving the cause.
approve > queue
queue > send
send > done : Successful
send > failed : Failed
failed > again
again > send
```

## Data sent

| Source | Comment | Closure |
| --- | --- | --- |
| **Microsoft Sentinel** | On the incident, formatted | Status *Closed* with classification |
| **Splunk Enterprise Security** | On the notable, plain text | Closed status |
| **Google Security Operations** | On the case, plain text | Closure of the case |

The severity is never sent. The comment carries the approved text. For a case it is preceded by a line with the case and the incidents that receive it, visible before the approval. Splunk and Google SecOps do not keep the formatting and add Nexum's reference.

## State of the update

The state is shown below the comment:

- **Nothing sent:** verdict not yet approved.
- **Sending:** update queued, normally for a few seconds.
- **Attempt n failed, retrying:** automatic repetition scheduled.
- **Sent:** operation completed, with date and time.
- **Not sent:** intervention required. After resolving the cause, select **Send again**.

## Causes of failure

| Cause | Solution |
| --- | --- |
| Insufficient permissions | Grant the source's account the write permissions listed in [Sources](?topic=sources) |
| Source turned off in Nexum | Turn the source on, then select *Send again* |
| Incident not found | The incident was deleted or merged in the SIEM: no further update is required |

## Authorization to send

The guardrail **Source updates** has three modes:

- **After an analyst's approval** (default).
- **Automatic for benign and false positives**, above the confidence threshold.
- **Never:** the approval records the verdict and the SIEM is updated by the analyst.
