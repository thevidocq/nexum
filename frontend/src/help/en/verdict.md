# Verdict and approval

The verdict is a **proposal**. It takes effect only when you approve it.

## What is in the verdict

| Part | How to read it |
| --- | --- |
| **Outcome** | Malicious, authorised activity, benign, false positive or *Undetermined*. See [States and outcomes](?topic=outcomes) |
| **Confidence** | How sure the agent is. Below 50% it always needs an analyst |
| **n of m answered** | How many questions the logs answered |
| **Category** | The type of threat |
| **Severity** | The one the agent would give: *Medium → High · raised*. It does **not** change the alarm's severity |
| **Summary** | What happened and why this outcome |
| **Comment** | The text that will be written on the incident |
| **Verdict details** | Reasons of category and severity, the check, the model used |

## *To approve* or *Requires an analyst*

- **To approve:** the agent answered everything. Check and decide.
- **Requires an analyst:** there is a doubt. A question is open, the confidence is low, the outcome is undetermined, or a rule of the customer always leaves the decision to you.

## What to check before approving

1. Is the summary about **this alarm**?
2. Does the evidence hold? Open at least the decisive one in *Investigation*.
3. Would the *Inconclusive* questions change the outcome?
4. Do you know something the logs do not say, like maintenance under way?
5. Is the comment right for those who will read it in the SIEM?

## The four actions

| Action | Effect |
| --- | --- |
| **Approve and close** | Sends the comment and closes the alarm with that outcome, in the source too |
| **Edit** | Changes the **comment**, then you approve. The outcome stays |
| **Reject** | Sends nothing. If you choose to start a new investigation with this reason, the agent starts from what you write |
| **More › Close with outcome** | You close it with another outcome, without the verdict |

The note under the buttons always says **which incidents** will be updated and what closes.

> **Is the outcome wrong?** Do not approve it with a different comment: reject it and explain why, or close by hand with the right outcome.

## Writing a good reason for a rejection

The agent turns each point into a question. Write facts, not judgements:

- Good: "10.20.0.5 is the vulnerability scanner, it runs every Monday at 2."
- Not useful: "Wrong verdict, check again."

## The verdict check

Before it reaches you, the verdict is checked: invented values, evidence that does not exist, statements no step supports. If doubts remain you read *Verdict check: 1 issue*. Open it before approving: it names the exact sentence.

## SOAR playbooks

If the customer has a SOAR connected, **SOAR playbooks** shows under the verdict. Choose the playbook, press *Start* and confirm. The state goes from *Starting* to *Started*, with the link.

A start that fails **is not repeated on its own**: the request may have arrived anyway. Check in the SOAR before pressing *Start again*.

## After the approval

The update starts at once. How to follow it is in [Updating the source](?topic=flow-source-update). An approval cannot be undone: the SOC lead can reopen the alarm in Nexum, but the comment in the SIEM stays.
