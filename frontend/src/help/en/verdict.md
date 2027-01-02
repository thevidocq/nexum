# Verdict and approval

The verdict is a **proposal** of the AI agent. It takes effect only with the analyst's approval, except for the automatic approval of benign verdicts, if configured in the guardrails.

## Content of the verdict

| Element | Description |
| --- | --- |
| **Outcome** | Malicious, authorized activity, benign, false positive or *Undetermined*. Reference: [States and outcomes](?topic=outcomes) |
| **Confidence** | Degree of certainty of the agent. Below 50% the assessment of an analyst is always required |
| **n of m answered** | Number of questions answered by the logs |
| **Category** | Type of threat |
| **Severity** | Proposed severity, for example *Medium → High · raised*. The alarm's severity is **not** changed |
| **Summary** | Reconstruction of the event and rationale of the outcome |
| **Comment** | Text intended for the incident in the SIEM |
| **Model** | Model that wrote the analysis |
| **Verdict details** | Rationale of category and severity, check and its model, customized prompts |

## *To approve* and *Needs an analyst*

- **To approve:** every question was answered. The verdict is ready for the decision.
- **Needs an analyst:** there are open questions, low confidence, an undetermined outcome, or a rule of the organization that reserves the decision to the analyst.

## Checks before the approval

1. The summary refers to **the alarm under examination**.
2. The decisive evidence, available in *Investigation*, supports the outcome.
3. The *Inconclusive* questions would not change the outcome.
4. No relevant information is missing from the logs, such as maintenance under way.
5. The comment is suitable for publication in the customer's SIEM.

## Available decisions

| Command | Effect |
| --- | --- |
| **Approve and close** | Sends the comment and closes the alarm with the proposed outcome, in the source as well |
| **Edit** | Changes the **comment** before the approval. The outcome is unchanged |
| **Reject** | Rejection with a mandatory reason. Nothing is sent to the source |
| **More › Close with outcome** | Manual closure with a different outcome, without using the verdict |

The note below the commands lists **the incidents** that will be updated and closed.

Any analyst may approve, also for an alarm in charge of another: the timeline and the audit log record who approved.

> **If the outcome is not correct**, the verdict must be rejected or the alarm closed manually. Editing the comment alone does not change the outcome.

## Rejection of a verdict

The rejection dialog requires a reason and offers the option to start a new investigation with that reason, selected by default. **The choice is the analyst's:**

- **Option selected:** a new investigation begins, from the classification. Each point of the reason becomes a question to verify.
- **Option not selected:** the verdict remains rejected, the alarm remains open and is handled manually.

The reason must contain verifiable elements:

- Effective: "10.20.0.5 is the vulnerability scanner, active every Monday at 02:00."
- Not effective: "Wrong verdict, check again."

## Verdict check

Before being presented to the analyst, the verdict is checked for non-existent values, undocumented evidence and unsupported statements. The check covers everything shown to the analyst: verdict, comment, findings, recommendations, answers to the questions and classification. It also reports questions left open although the data answers them, and words in another language. It also asks what was not looked for: when a lead that could change the verdict was left without a search, the investigation resumes once before the verdict is presented. A verdict that says the work is still in progress is asked for again; if it stays unfinished, the earlier one is kept and the analyst decides. Leads still open are listed among the minor remarks. Remaining issues are shown as *Verdict check: 1 issue*, with the passage concerned, and must be examined before the approval.

When the checker model does not answer, the verdict shows a **yellow warning**: only the fixed rules were applied, and the analyst has to check the content.

## SOAR playbooks

If the organization has an integrated SOAR, the section **SOAR playbooks** is available below the verdict. The analyst selects the playbook, chooses *Start* and confirms. The state changes from *Starting* to *Started*, with the link to the execution.

A failed start **is not repeated automatically**, because the request may have been received. The SOAR must be checked before selecting *Start again*.

## After the approval

The update of the source is immediate. Its state is described in [Source update](?topic=flow-source-update). An approval cannot be undone: the SOC lead can reopen the alarm in Nexum, but the comment remains in the SIEM.
