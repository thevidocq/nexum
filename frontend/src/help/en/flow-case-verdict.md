# The verdict of a case

A case has **one verdict**. First, though, every alarm is analysed as if it were alone.

```flow
lanes: Nexum, AI agent, Analyst
start 1.1 layers Case to analyse | Two or more related alarms.
alike 1.2 copy Joins those alike | Equal alarms make one investigation.
each 2.3 search One per alarm | Complete: questions, queries and its own verdict.
rank 1.4 activity Picks the most serious | Attacks first, then the undetermined, then by severity.
links 2.5 plug Looks for the links | Which alarms are the same attack.
verdict 2.6 file One verdict | On the most serious threat, with every alarm assessed.
check 1.7 shield Verdict check | Checks the values and the evidence cited.
decide 3.8! user Decision | Approve, edit or reject.
start > alike
alike > each
each > rank
rank > links
links > verdict
verdict > check
check > decide
decide > links : Reject
```

## What it means in practice

- **The analyses of the alarms come first.** While they run you see *Alarms of the case 3/7*, with the state of each. The verdict of the case starts when they are all over.
- **Alarms alike count once.** The same rule on the same account or host: one investigation is good for all.
- **An alarm already analysed is not done again**, unless its verdict was rejected.
- **There is a limit:** 8 investigations per case, besides that of the main alarm. The most serious go first; the others are only assessed in the verdict.
- **The main threat can change.** If another alarm turns out worse, the verdict is about that one, and the timeline says so.

## How to read the result

In the **Composition of the case** each alarm is in one of these parts:

| Part | Meaning |
| --- | --- |
| **Same attack** | Part of the verdict's threat |
| **Unrelated** | Assessed: something else, with its own verdict |
| **To assess** | Arrived later, or not considered yet |
| **Linked cases** | Other cases with the same attack or with entities in common |

*Same attack* reads *Same activity* when the verdict is not malicious.

## If more alarms arrive

If automatic analysis is on, the verdict is updated on its own. A verdict that waits for your decision, though, is never replaced: the new alarms are assessed after you decide. To do it at once use **Assess now**.

## Doing the analysis again

In *More*:

- **Redo the case's verdict:** the alarms keep their analyses. Fast.
- **Redo every alarm and the verdict:** it starts from scratch. Slower and more expensive.

What happens when you approve: [Approving a case](?topic=flow-case-approval).
