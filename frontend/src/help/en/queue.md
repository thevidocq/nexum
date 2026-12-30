# Alarm queue

The main operational page, with all the alarms of the organizations assigned to the user. View, filters and sorting are kept between sessions.

## Indicators

The top band shows the open alarms by severity, those unassigned, and those received and closed in the last 24 hours. The values follow the *Organization* filter; the other filters act on the list only.

## Views

| View | Content |
| --- | --- |
| **To approve** | Complete verdicts, awaiting the analyst's decision |
| **Needs an analyst** | Verdicts with elements to be examined: open questions, low confidence or a rule of the organization |
| **Investigation failed** | Interrupted investigations: the reason is on the alarm's page |
| **Investigation in progress** | Investigations running or queued |
| **Open**, **Unassigned**, **Assigned to me** | Alarms to be handled |
| **Stalled** | Owned alarms without activity for some hours |
| **Waiting for organization**, **Escalated** | Alarms awaiting an answer or handled with the customer |
| **Closed in the last 24 h**, **All** | History |

The counter beside *Alarms* in the menu shows the verdicts awaiting a decision.

> **Recommended priority at the start of a shift:** *To approve*, *Needs an analyst*, then *Unassigned* by severity.

## Filters and search

- **Severity:** one or more levels.
- **Organization:** a single organization or a pool.
- **Source:** a single SIEM.
- **Search:** title, incident number, account, host, address, hash.
- **Time range:** last hours, a range of dates, or exact date and time.
- **Clear filters:** restores the complete list.

### Pools

A pool is a group of organizations, for example *Banks*, usable as a single filter. It is created from the *Organization* filter with **New pool** and is visible only to the user who created it.

## Columns

| Column | Content |
| --- | --- |
| **Severity** | Coloured edge and label: Critical, High, Medium, Low |
| **ID** | Number of the incident in the SIEM |
| **Alarm name** | Title, organization, source and number of occurrences of the series |
| **Case** | Case the alarm belongs to |
| **AI verdict** | Outcome, confidence and any missing elements |
| **State**, **Owner**, **Age** | Progress, responsible analyst and time elapsed |

Selecting a heading sorts the list; selecting a row opens the alarm.

## Bulk operations

Up to **100** alarms can be selected for one of the following operations:

- **Start investigation**
- **Assign**, to the current user or to another analyst. For another analyst the alarms must belong to the same organization
- **Close**, with a common outcome and note

Alarms that cannot be modified are skipped; their number is shown at the end.
