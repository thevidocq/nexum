# AI investigation

Where you read **how** the agent got to the verdict. Every statement must be possible to verify here.

## Starting an investigation

- **From the page:** *Start*, or *More › Start the investigation again*.
- **From the queue:** select the alarms and press *Start investigation*.
- **On its own:** if automatic analysis is on for that customer.

It usually takes 3 to 7 minutes. You can change page: it goes on.

## The Investigation tab

### Classification

The hypothesis, the rationale and the **questions**. Beside each question is its answer:

| Answer | Meaning |
| --- | --- |
| **Confirmed** | The logs say yes |
| **Ruled out** | The logs say no |
| **Inconclusive** | It searched, but the data is not enough |
| **Not verified** | It could not search |

*5 of 7 answered* counts only the first two.

### Screening

A row for each search, with the table read, the objective and the result. The column **In the verdict** says where it was used: *Q1* is the first question, *E2* the second piece of evidence.

Press a row to see the text of the query, the period and **the rows found**. *Open in…* runs the same query in the SIEM.

> *0 rows* is not an error: often it is the proof that something did **not** happen.

The rows *Awaiting approval* wait for you: see [Queries beyond the limits](?topic=flow-queries).

## Ask the agent

At the bottom of the tab. Write a request in plain words and the agent goes on from what it already knows.

It works well when you are precise:

- "Check whether d.riva signed in from other hosts after 01:00."
- "The address 102.26.16.112 is the customer's VPN exit. Assess it again."

The answer can change the verdict. You then read *Updated after the request of…* with the earlier verdict. If the request fails, the verdict before it still stands.

## Show analysis

A page on what happened behind the scenes:

- **Map:** the agent in the middle and, around it, whom it asked.
- **Timeline:** how long each exchange took. Those that failed are red.
- **Log:** the complete list, with duration and tokens.

While the investigation runs, the page follows it live.

## If it stops

You read the reason at the top. The most common ones are in [Common problems](?topic=trouble). *Stop* ends it by hand: what it already found can still be read.

## Several investigations of the same alarm

*Start again* begins a new investigation, which does not see the earlier one. The selector *Investigation 2 of 3* lets you read them all.
