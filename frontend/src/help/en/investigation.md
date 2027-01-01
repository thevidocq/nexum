# AI investigation

The tab documents the path that led to the verdict. Every statement of the agent can be traced to a verifiable step.

## Starting an investigation

- **From the alarm page:** *Start* or *More › Start the investigation again*. If the alarm is part of a case, a window asks whether to analyse the alarm only (*Analysis of the alarm*) or the *Whole case*.
- **From the queue:** selection of the alarms and command *Start investigation*.
- **Automatic:** if automatic analysis is active for the organization.

The duration depends on the model, the queries and Mentis: usually a few minutes, more for a case or with Mentis on a server without a GPU. For a case it includes the analyses of its alarms. The investigation continues after leaving the page.

## Investigation tab

### Classification

Shows hypothesis, rationale and the **questions** to verify, each with its answer:

| Answer | Meaning |
| --- | --- |
| **Confirmed** | The logs confirm the element |
| **Ruled out** | The logs exclude the element |
| **Inconclusive** | Search performed, insufficient data |
| **Not verified** | Search not possible |

The classification is written before the searches. If the results contradict one of its statements, for example a number of connections, the text is corrected together with the verdict.

The indication *5 of 7 answered* counts only the answers *Confirmed* and *Ruled out*.

### Screening

Shows one row per search, with the table queried, the objective and the result. The column **In the verdict** states where the result was used: *Q1* is the first question, *E2* the second piece of evidence.

Opening a row shows the query text, the period and **the rows returned**. The command *Open in…* runs the same query in the SIEM.

> The result *0 rows* is not an error: it can document the absence of an activity.

The rows *Awaiting approval* require the analyst's intervention. Reference: [Queries beyond the limits](?topic=flow-queries).

## Ask the agent

The field at the bottom of the tab accepts follow-up requests in natural language. The agent continues from the elements already collected.

Requests must be specific, for example:

- "Verify whether d.riva signed in from other hosts after 01:00."
- "The address 102.26.16.112 is the customer's VPN exit. Reassess the outcome."

A follow-up can change the verdict. In that case the indication *Updated after the request of…* is shown, with the previous verdict. If the follow-up fails, the previous verdict remains valid.

## Show analysis

Detail page on the execution of the investigation:

- **Map:** the agent and the systems queried.
- **Timeline:** duration of each exchange, with the failed ones highlighted.
- **Log:** complete list, with duration and tokens.

For a case, the timeline of its alarms (bell icon, severity and name) is at the top, with the state of each analysis (*In progress*, *In queue* with its place, or the outcome) and, where it was created, the case, marked by its icon. Every alarm of the case has its own line: one assessed together with another says *Assessed with #…*, and its line opens the analysis they share. When all the alarms are identical, they are assessed directly by the investigation of the case: they say *Included in the analysis of the case*, and the line opens the analysis of the case. Selecting a line shows its analysis; the selected line has its title in bold.

During the investigation the page is updated in real time.

## Interruptions

The reason for an interruption is shown at the top. The most frequent causes are described in [Problems and solutions](?topic=trouble). The command *Stop* halts the investigation; the results already acquired remain available.

## Subsequent investigations

*Start again* runs a new investigation, independent of the previous one. Investigations are numbered from the first (*Investigation #1*, *Investigation #2*) and the selector gives access to all of them.
