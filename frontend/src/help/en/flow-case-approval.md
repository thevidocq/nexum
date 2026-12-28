# Approving a case

Approving the verdict of a case decides for all its alarms at once. What happens to each depends on where it is in the *Composition of the case*.

```flow
lanes: Analyst, Part of the case, At the approval, Afterwards
approve 1.1! user Approves the verdict | One click decides for the whole case.
same 2.2 layers Same attack | The alarms tied to the verdict's threat.
other 2.4 file Unrelated | Assessed: they are something else.
later 2.6 clock To assess | Arrived after the analysis.
closed 3.2 check-circle They close | With the verdict's outcome.
leave 3.4 external They leave the case | Each with its own analysis.
stay 3.6 layers They stay in the case | Open, not decided.
source 4.2 refresh Incidents updated | Comment and closure in the source.
own 4.4! user Decided apart | With their own verdict, or in a new case.
redo 4.6 spark New verdict | With Redo the case's verdict.
approve > same
approve > other
approve > later
same > closed
other > leave
later > stay
closed > source
leave > own
stay > redo
```

## What to check before approving

1. **Read the outcome and the summary.** They must explain *all* the alarms in *Same attack*.
2. **Open the Composition of the case.** Beside each part it says what happens: *Closed with the verdict*, *Leave the case*, *Stay in the case*.
3. **Correct it with the checkboxes.** Tick an alarm to keep it in the verdict, untick it to leave it out.
4. **Read the note under the buttons.** It lists the incidents that will get the comment.
5. Press **Approve and close**.

## What happens next

- **The alarms in *Same attack*** close in Nexum and in the source, with their duplicates.
- **Those *Unrelated*** leave the case. If there are several related attacks among them, they form a new case; one alone goes back to the queue with its own verdict to approve.
- **Those *To assess*** stay open. The case stays open with them.
- **The case closes** when its last open alarm closes.

## Exceptions

- ***Undetermined* verdict:** it sends the comment but closes nothing. Beside the alarms you read *Stay open*.
- **A check with issues**, in *Block* mode: you must confirm that you have read them.
- **Linked cases:** they are not touched. If they are the same attack, consider *Merge* **before** approving.

The guardrails *Closing on approval* and *Alarms the verdict left out* let you change this behaviour.
