# Cases

A case groups related alarms, for example those concerning the same compromised account or the same server. The analyst assesses them as a whole and takes **a single decision**.

The grouping criteria are described in [Creation of a case](?topic=flow-case).

## List of cases

Offers the same functions as the alarm queue: views, filters, search and multiple selection. The view **To verify** shows the cases whose alarms were grouped automatically and not yet confirmed.

The name of a case consists of the entities involved, for example *p.bianchi, OSL-PACS01*.

## Case page

1. **Proposed verdict:** outcome, confidence and summary of all the alarms.
2. **Composition of the case:** alarms divided by group. Opening a row shows the reason.
3. **Comment** intended for the incidents in the SIEM.
4. **Tabs:** Overview, Investigation, Attack graph and Timeline of the whole case.

## Composition of the case

| Group | Effect of the approval |
| --- | --- |
| **Correlated** | Closure with the verdict's outcome |
| **Not correlated** | Removal from the case, with their own verdict |
| **To assess** | Remain in the case, open |
| **Linked cases** | None |

The checkbox beside each alarm lets the analyst change its inclusion. Reference: [Approval of a case](?topic=flow-case-approval).

- **Findings:** the Overview lists the alarms in time order, each with the outcome of its analysis. The line of the case is where the case was created, as in *Show analysis*, and opens its analysis; alarms with later events are below it. The number and the name open the alarm; the arrow shows role, tactics, state and the *Remove* command. *Membership: To confirm* means that the inclusion of the alarm in the case has not been confirmed yet; it does not concern its analysis.

## Linked cases

- **Correlated:** the investigation identified alarms of the same attack in another case. Merging is generally recommended.
- **Entities in common:** the cases share an account or a host. The analyst must assess the correlation.

**Merge** moves the alarms into the open case and requires a new verdict. **Dismiss** removes the proposal, which is presented again only for a new alarm in common. Merging is always decided by the analyst.

## Relations

In the *Overview* tab, next to *Involved entities*, the command **Show relations** opens the graph of the case: the alarms, the entities that tie them and the linked cases (dashed line). The border of an alarm has the colour of its severity. The graph is built from the data of the alarms, without requests to the model. 

The alarms are on the left, in time order, with the case where it was created; beside them the entities, on the right the linked cases (on a phone, under the alarms). Entities common to several alarms are larger, with the number of alarms. Selecting an item highlights its ties. With no selection, the panel under the graph shows the summary of the case.

The items can be moved by dragging them. **Reset view**, beside the zoom commands, returns positions, zoom, selection and linked cases to their initial state.

| Selection | Result |
| --- | --- |
| **Linked case** | Its alarms appear in the graph, tied to the entities in common; a second selection hides them |
| **Alarm** or **linked case** | Panel under the graph, with summary, verdict, date and the command that opens it |
| **Account**, **host** and other entities | List of the alarms they are in |
| **Indicator** (IP address, domain, URL, hash) | Reputation and alarms, under the graph |

The reputation shown is the one the investigations have already acquired. *Update* (*Check reputation*, when it was never requested) queries the organization's threat intelligence services and uses their quota; the new result is not stored. Internal names and addresses are not sent to external services.

## Manual creation

1. Select *Cases › New case*.
2. Specify organization, owner and, optionally, a name.
3. Select at least **two** open alarms of the same organization.
4. Verify the summary and select **Create case**. The investigation can be started at the same time.

An alarm already associated with a case must first be removed with **Remove**.

## Adding an alarm to a case

On the page of an open alarm that is in no case, **More › Add to a case** lists the cases of the same organization. First those with elements in common (accounts, hosts, indicators), closed ones included; the other closed cases are found with the search by number, name or entity.

- **Open case:** the alarm enters the case and follows its verdict. The existing verdict does not cover it: the case must be analysed again. With automatic analysis on, the new investigation starts on its own.
- **Closed case:** the command becomes **Reopen and add**. The case is reopened with the alarms closed with its outcome, named before the confirmation.

## Owner, state and closure

Taking ownership, assigning and changing state apply to **all** the open alarms of the case. **More › Close with outcome** closes them with the same outcome, without a verdict; the window names the alarms not analysed.

## Verification status

- **To verify:** the alarms were grouped by a rule and are not yet confirmed.
- **Confirmed:** a verdict was approved, or the case was composed by an analyst.
