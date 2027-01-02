# Approval of a case

The approval of the verdict applies to all the alarms of the case at the same time. The effect on each depends on the group assigned in the *Composition of the case*.

```flow
lanes: Analyst, Group, Effect, Next phase
approve 1.1! user Approval | Single decision for the whole case.
same 2.2 layers Correlated | Alarms attributable to the verdict's threat.
other 2.4 file Not correlated | Alarms assessed and concerning something else.
later 2.6 clock To assess | Alarms that arrived after the analysis, or whose tie is not proved.
closed 3.2 check-circle Closure | With the verdict's outcome.
leave 3.4 external Removal from the case | With their own analysis.
stay 3.6 layers Remain in the case | Open, without a decision.
source 4.2 refresh Incidents updated | Comment and closure in the source.
own 4.4! user Separate decision | On their own verdict or in a new case.
redo 4.6 spark New verdict | Automatic if configured, otherwise started by the analyst.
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

## Checks before the approval

1. **Outcome and summary:** they must be consistent with *all* the alarms of the group *Correlated*.
2. **Composition of the case:** beside each group the effect of the approval is stated: *Closed with the verdict*, *Removed from the case*, *Stay in the case*.
3. **Proof of the tie:** the opened row of a correlated alarm gives the reason and the steps of the investigation that show it, each available to read. *Tie not proved* marks an alarm the agent linked with no step that shows it: it is not selected and stays open. An address used by many people of the organization, such as that of an office or a VPN, is not a tie by itself.
4. **Inclusion of the alarms:** the checkbox beside each alarm determines its inclusion in the verdict.
5. **Incidents concerned:** the note below the commands lists the incidents that will receive the comment.
6. **Confirmation:** select **Approve and close**. If the case has alarms *To assess*, the command is **Approve**; a window lists those that arrived after the analysis: *Analyse the case again* includes them in a new verdict, *Approve* applies the current one and leaves the case open. Before closing, a window names the alarms **not analysed** (linked by the agent, over the limit of analyses per case, or whose analysis failed) and those with **another outcome** in their own analysis. *Analyse the case again* runs the missing analyses; *Approve and close* confirms the closure.

## Effects of the approval

- ***Correlated*:** the alarms and their duplicates are closed in Nexum and in the source.
- ***Not correlated*:** the alarms leave the case. Several related attacks form a new case; a single alarm returns to the queue with its own verdict to approve.
- ***To assess*:** the alarms remain open, and so does the case.
- **Closure of the case:** it occurs when the last open alarm is closed. The approved case remains available with its verdict, even with one alarm only.

## Exceptions

- **Outcome *Undetermined*:** the comment is sent, but no alarm is closed. The alarms are marked *Stay open*.
- **Check with issues in *Block* mode:** the analyst must confirm having examined them.
- **Linked cases:** they are not modified. If attributable to the same attack, they must be merged before the approval.

The behaviour is configurable with the guardrails *Closing on approval*, *Alarms the verdict left out* and *Proven links*.
