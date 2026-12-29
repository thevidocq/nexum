# Alarm queue

The main working page: all the alarms of the customers you follow. It opens as you left it, with view, filters and order.

## The band at the top

Open by severity, unassigned, received and closed in the last 24 hours. It follows the filters you set.

## The views

| View | What it shows |
| --- | --- |
| **To approve** | Verdicts that are ready: only your decision is missing |
| **Needs an analyst** | Verdicts with a doubt: open questions, low confidence or a rule of the customer |
| **Investigation failed** | The agent stopped: the reason is on the alarm's page |
| **Investigation in progress** | The agent is working or queued |
| **Open**, **Unassigned**, **Assigned to me** | The work to do |
| **Stalled** | In charge but untouched for hours |
| **Waiting for organization**, **Escalated** | Waiting for an answer, or shared with the customer |
| **Closed in the last 24 h**, **All** | What is over |

The number beside *Alarms* in the menu counts the verdicts waiting for a decision.

> **Where to begin a shift:** *To approve*, then *Needs an analyst*, then *Unassigned* sorted by severity.

## Filters and search

- **Severity:** one or more.
- **Organization:** one customer, or a pool.
- **Source:** one SIEM.
- **Search:** title, incident number, account, host, address, hash.
- **Time range:** last hours, a range of dates, or exact date and time.
- **Clear filters** puts everything back.

### Pools

A pool is a group of customers with a name, for example *Banks*. You create it in the *Organization* filter with **New pool**, and only you see it. Choosing it filters all its customers together.

## Reading a row

| Column | Meaning |
| --- | --- |
| **Severity** | The coloured edge and the label: Critical, High, Medium, Low |
| **ID** | The incident's number in the SIEM |
| **Alarm name** | With customer and source under it, and the number of occurrences for a series |
| **Case** | The case it is part of |
| **AI verdict** | Outcome and confidence, and what is missing |
| **State**, **Owner**, **Age** | Who works on it and since when |

Press a heading to sort, a row to open the alarm.

## Actions on several alarms

Select up to **100** rows. The bar shows:

- **Start investigation**
- **Assign**, to you or to a colleague. For a colleague the alarms must be of one customer
- **Close**, with the same outcome and note for all

Those that cannot be changed are skipped, and at the end you read how many.
