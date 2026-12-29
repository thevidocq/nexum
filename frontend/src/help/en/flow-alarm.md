# From the alarm to the closure

The whole path of an alarm, from the customer's SIEM to the closed incident. The AI agent investigates and proposes a verdict. **The decision stays with the analyst.**

```flow
lanes: Source, Nexum, AI agent, Analyst
alarm 1.1 bell Alarm raised | In the customer's SIEM.
read 2.2 download Ingestion | Nexum reads the new alarms and those that changed.
group 2.3 layers Duplicates and cases | Recognises the repeated ones and joins those that are related.
class 3.4 funnel Classification | Hypothesis and questions to verify.
search 3.5 search Search in the logs | Read-only queries on the source.
verdict 3.6 file Proposed verdict | Outcome, confidence, evidence and comment.
check 2.7 shield Verdict check | Checks the values and the evidence cited.
decide 4.8! user Decision | Approve, edit or reject.
close 2.9 check-circle Closure | The alarm closes with the verdict's outcome.
update 1.10 refresh Incident updated | Comment and closure in the source.
alarm > read
read > group
group > class
class > search
search > verdict
verdict > check
check > decide
decide > class : Reject
decide > close : Approve
close > update
```

## Step by step

| Step | What happens | Where to see it |
| --- | --- | --- |
| **Ingestion** | Nexum reads the source at regular intervals. An alarm already read is updated, never copied. | *System status › Sources* |
| **Duplicates and cases** | A repeated alarm joins the series of the first. Alarms with an account, host or public IP in common form a case. | *Alarms*, *Cases* |
| **Classification** | The agent forms a hypothesis and writes the questions the logs must answer, at most 8. | *Investigation* tab |
| **Search in the logs** | The agent queries the source, read only and within the guardrails. | *Investigation* tab, *Show analysis* |
| **Proposed verdict** | Outcome, confidence, evidence and the comment for the source. | At the top of the alarm's page |
| **Verdict check** | Nexum checks that the addresses, accounts and hashes named are really in the data. | *Verdict details* |
| **Decision** | The analyst approves, edits or rejects. | Buttons under the verdict |
| **Closure** | The alarm closes in Nexum and in the source, with the approved comment. | *Timeline* |

## When an investigation starts

- **On its own**, if *Automatic analysis* is on and the alarm has at least the minimum severity. It is off at first.
- **By hand**, with *Start* on the alarm's page or *Start investigation* in the queue.

## Three special cases

- **You reject the verdict.** The reason you write can lead a new investigation. Nothing is sent to the source.
- **The verdict is *Undetermined*.** Approving it sends the comment but closes nothing: closing stays with you.
- **Automatic approval is on.** It can only concern *Benign* and *False positive* verdicts above the confidence threshold. An attack is never approved on its own.

Read more: [How the AI agent works](?topic=flow-agent), [Verdict and approval](?topic=verdict), [Updating the source](?topic=flow-source-update).
