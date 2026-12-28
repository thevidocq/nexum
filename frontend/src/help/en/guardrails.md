# Guardrails

The guardrails are **all** the limits and controls on the AI agent and on automatic actions. They are fixed rules of the program, not requests to the model: the agent cannot get around them.

They are in *Settings › Guardrails* (values for every customer) and in *Organization › Guardrails* (values for one customer).

## Changing a value

1. Press the row: it opens in place.
2. Change the value and press **Save**.
3. Under it you see who has another value and the history of the changes.

*Restore default* goes back to the first value. A **Fixed** guardrail protects the data or the analyst's decisions and cannot be turned off.

On a customer's page the column **Interventions, 30 days** shows how many times each guardrail acted. If one acts all the time, it is worth a look.

## Verdict

| Guardrail | What it does | At first |
| --- | --- | --- |
| **Invented values** | Flags an address, account or hash that is named but not in the data | Active |
| **Main alarm not assessed** | Flags a verdict that is not about the alarm | Active |
| **Evidence without proof** | Flags evidence that cites no successful step | Active |
| **Minimum confidence** | Below the threshold an analyst is needed | 50% |
| **Unanswered questions** | With an open question an analyst is needed | Active |
| **Events without data** | An event without data becomes *Suspected* | Fixed |
| **Failed steps as proof** | A failed step cannot be cited | Fixed |
| **Alarm severity** | The agent proposes it, it does not change it | Fixed |

## Queries and data

| Guardrail | What it does | At first |
| --- | --- | --- |
| **Read only** | Refuses queries that write, delete or send | Fixed |
| **Organization's own data** | A query reads only the customer's source | Fixed |
| **Period tied to the alarm** | Refuses periods counted from now | Fixed |
| **Queries per investigation** | Beyond this number the query waits for an analyst | 10 |
| **Queries per follow-up** | The same, for each *Ask the agent* | 10 |
| **Period of a query** | The longest period a query can read | 168 hours |
| **Allowed tables** | The others wait for an analyst | All |
| **Approval of every query** | Every query waits for an analyst | Off |
| **Rows per query** | The most rows read | 5000 |
| **Raw log protection** | The model gets the most frequent values, not the lines | Active |
| **Excluded from the language model** | The customer's alarms do not go to the model. Only on the customer's page | Off |
| **Rows sent to the model** | When raw logs are shared | 50 |
| **Agent turns** | Beyond them it must end with a verdict | 40 |
| **Search for related alarms** | How far back it looks | 30 days |
| **Known false positives** | How far back it gets those of the same rule | 90 days |

## Actions

| Guardrail | What it does | At first |
| --- | --- | --- |
| **Source updates** | Who authorises sending | After approval |
| **Automatic approval threshold** | Minimum confidence, when sending is automatic | 90% |
| **Logs read** | No automatic approval without having read logs | Active |
| **Check done** | No automatic approval if the check could not run | Active |
| **Automatic approval scope** | Only benign and false positives | Fixed |
| **Closing on approval** | In Nexum and in the source, only in Nexum, or not | Both |
| **Closing duplicates** | The same, for repeated alarms | Both |
| **Pending verdict** | An automatic analysis does not replace a verdict waiting for you | Fixed |
| **Playbook runs** | The agent proposes them, a person starts them | Fixed |

## Cases

| Guardrail | What it does | At first |
| --- | --- | --- |
| **Values too common** | A value in more alarms than this does not join | 15 |
| **Alarms per case** | Beyond, a linked case is opened | 30 |
| **Analyses per case** | Investigations of the alarms before the verdict | 8 |
| **Main threat of the case** | The verdict is about the most serious one | Active |
| **Alarms the verdict left out** | They leave the case at the approval | Active |
| **Duplicates from another address** | Another public IP is an alarm of its own | Active |
| **Recurring value in tuning** | Share of false positives with the same value | 60% |
| **Private IP addresses** | They do not join alarms | Fixed |
| **Merging cases** | Only when an analyst confirms | Fixed |

## Usage

| Guardrail | What it does | At first |
| --- | --- | --- |
| **Analyses per hour** | Beyond, the investigation does not start | 30 |
| **Tokens per day** | Beyond, the investigation does not start | No limit |

## The rules of a customer

In *Organization › Guardrails › New rule*. A rule says: **when** this happens, **then** do that.

| When (every condition) | Then |
| --- | --- |
| Host, account, address or network, detection rule, severity, outcome of the verdict | An analyst always decides · Severity at least… · Do not start the investigation automatically · Do not treat as a duplicate |

Before creating it you read **how many alarms it would have touched** in the last 30 days. A rule makes Nexum more cautious, never less: none can approve, close or send.

**Useful examples**

- *Host starts with DC-* → severity at least High, an analyst always decides.
- *Account is one of ceo, cfo* → an analyst always decides.
- *Detection rule contains Test* → do not start the investigation automatically.

## Which value to change

| If you notice that… | Look at |
| --- | --- |
| Many queries stay *Awaiting approval* | *Queries per investigation* |
| The analysts approve false positives almost every time | *Source updates*, automatic with a high threshold |
| The costs grow | *Analyses per hour*, *Analyses per case*, *Tokens per day* |
| Unrelated alarms are joined | *Values too common* |
