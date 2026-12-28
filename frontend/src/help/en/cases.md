# Cases

A case brings together the alarms that look like the same story: the same stolen account, the same attacked server. You work and decide **once** instead of ten times.

How they form is in [How a case is born](?topic=flow-case).

## The list

The same rules as the alarm queue: views, filters, search, selection of several. There is one more view, **To verify**: cases with alarms nobody has confirmed yet.

A case is named after its entities, for example *p.bianchi, OSL-PACS01*.

## The page of the case

1. **Proposed verdict:** outcome, confidence and a summary of all the alarms.
2. **Composition of the case:** every alarm, by part. Press a row to read why it is there.
3. **Comment** that will be written on the incidents.
4. **Tabs:** Overview, Investigation, Attack graph, Timeline of all the alarms together.

## The composition of the case

| Part | At the approval |
| --- | --- |
| **Same attack** or **Same activity** | Closed with the verdict |
| **Unrelated** | Leave the case with their own verdict |
| **To assess** | Stay in the case, open |
| **Linked cases** | Not touched |

The checkbox beside an alarm changes what happens to it. See [Approving a case](?topic=flow-case-approval).

## Linked cases

- **With the same attack:** the investigation found alarms of the same attack in another case. It is usually better to merge them.
- **Entities in common:** they share an account or a host. It may be a coincidence, or not.

**Merge** moves the alarms into the case you are in and asks for a new verdict. **Dismiss** removes the proposal. Nexum never merges two cases on its own.

## Creating a case by hand

1. *Cases › New case*.
2. Choose the customer, an optional name and an owner.
3. Select at least **two** open alarms of the same customer.
4. Check the summary and press **Create case**. You can start the investigation at once.

An alarm already in a case must first be taken out of it, with **Take out**.

## Owner, state and closure

Taking ownership, assigning or changing state applies to **all** the open alarms of the case. **More › Close with outcome** closes them all together with the same outcome, without a verdict.

## What the status of a case means

- **To verify:** a rule joined the alarms, nobody confirmed them.
- **Confirmed:** a verdict was approved, or an analyst put the case together.
