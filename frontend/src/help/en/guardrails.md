# Guardrails

The guardrails comprise **all** the limits and controls applied to the AI agent and to automatic actions. They are deterministic rules enforced by the system: the agent cannot bypass them.

The configuration is available in *Settings › Guardrails*, for the whole tenant, and in *Organization › Guardrails*, for a single customer.

## Changing a value

1. Select the guardrail's row to open its configuration.
2. Change the value and select **Save**.
3. Verify the organizations with different values and the history of changes, shown below the field.

*Restore default* resets the default value. The guardrails marked **Fixed** protect the data or the analyst's decisions and cannot be modified.

On the organization's page, the column **Interventions, 30 days** shows the number of activations of each guardrail. A high number suggests a review.

## Verdict

| Guardrail | Function | Default |
| --- | --- | --- |
| **Invented values** | Flags addresses, accounts or hashes cited but absent from the data | Active |
| **Main alarm not assessed** | Flags a verdict that does not refer to the alarm | Active |
| **Evidence without proof** | Flags evidence not tied to a successful step | Active |
| **Unfinished verdict** | Asks again for a verdict still in progress, or keeps the earlier one. Needs the checker model | Active |
| **Minimum confidence** | Below the threshold the analyst's assessment is required | 50% |
| **Unanswered questions** | With open questions the analyst's assessment is required | Active |
| **Events without data** | Reclassifies an undocumented event as *Suspected* | Fixed |
| **Failed steps as proof** | Excludes failed steps from the evidence | Fixed |
| **Alarm severity** | The agent proposes the severity, without changing it | Fixed |

## Queries and data

| Guardrail | Function | Default |
| --- | --- | --- |
| **Read only** | Refuses write, delete or send queries | Fixed |
| **Organization's own data** | Limits queries to the organization's source | Fixed |
| **Public indicators only** | External threat intelligence never receives private addresses or internal names. The query of a URL is removed | Fixed |
| **Period tied to the alarm** | Refuses periods relative to the current moment | Fixed |
| **Queries per investigation** | Beyond the limit, the query awaits the analyst | 10 |
| **Queries per follow-up** | Limit for each request with *Ask the agent* | 10 |
| **Queries for the check** | Set aside for the missing searches the verdict check reports, on top of the investigation's limit. With 0 a missing search is only reported | 10 |
| **Period of a query** | Maximum period that can be queried | 168 hours |
| **Allowed tables** | Queries on other tables await the analyst | All |
| **Approval of every query** | Every query awaits the analyst | Off |
| **Rows per query** | Maximum number of rows read | 5000 |
| **Raw log protection** | Transmits the most frequent values to the model, not the lines | Active |
| **Excluded from the language model** | Excludes the organization's alarms from AI analysis: no investigation starts and no data leaves for the model. Available only at organization level | Off |
| **Rows sent to the model** | Applied when raw logs are shared | 50 |
| **Agent turns** | Beyond the limit the agent must produce the verdict. The lower of this value and *Queries per investigation* plus 6 applies | 40 |
| **Search for related alarms** | Period considered | 30 days |
| **Known false positives** | Period considered for the same rule | 90 days |

## Actions

| Guardrail | Function | Default |
| --- | --- | --- |
| **Source updates** | Authorization to send | After approval |
| **Automatic approval threshold** | Minimum confidence for automatic sending | 90% |
| **Logs read** | Excludes automatic approval when no logs were read | Active |
| **Check done** | Excludes automatic approval if the check did not succeed | Active |
| **Case alarms analysed** | Excludes automatic approval if an alarm of the case was not analysed or has another outcome in its own analysis | Active |
| **Automatic approval scope** | Benign and false positive verdicts only | Fixed |
| **Closing on approval** | In Nexum and in the source, in Nexum only, or none | Both |
| **Closing duplicates** | Same options, for repeated alarms | Both |
| **Pending verdict** | An automatic analysis does not replace a verdict awaiting a decision | Fixed |
| **Playbook runs** | The agent proposes, the analyst starts | Fixed |

## Cases

| Guardrail | Function | Default |
| --- | --- | --- |
| **Values too common** | Excludes from grouping the values present in the alarms of a higher number of different rules | 15 |
| **Alarms per case** | Beyond the limit a linked case is created | 30 |
| **Analyses per case** | Individual investigations before the verdict | 8 |
| **Proven links** | An alarm is correlated only when a successful step of the investigation shows the tie; otherwise it stays *To assess* | Active |
| **Main threat of the case** | Refers the verdict to the most serious threat | Active |
| **Alarms the verdict left out** | Removal from the case at the approval | Active |
| **Duplicates from another address** | A different public IP generates a distinct alarm | Active |
| **Recurring value in tuning** | Minimum share of false positives with the same value | 60% |
| **Private IP addresses** | Excluded from grouping | Fixed |
| **Merging cases** | Only with the analyst's confirmation | Fixed |

## Usage

| Guardrail | Function | Default |
| --- | --- | --- |
| **Reply length** | Stops a reply of the model that reaches the limit set in the model's form | Automatic, up to 64,000 tokens |
| **Analyses per hour** | Beyond the limit an analyst's request is refused; automatic investigations wait in the queue, up to 24 hours | 30 |
| **Tokens per day** | Beyond the limit an analyst's request is refused; automatic investigations wait in the queue, up to 24 hours | No limit |

## Rules of the organization

They are defined in *Organization › Guardrails › New rule*. Each rule associates one or more **conditions** with an **effect**.

| Conditions (all required) | Available effects |
| --- | --- |
| Host, account, address or network, detection rule, severity, outcome of the verdict | An analyst always decides · Severity at least… · Do not start the investigation automatically · Do not treat as a duplicate |

Before creation **the number of alarms concerned** in the last 30 days is shown. Rules can only make the behaviour more restrictive: none can approve, close or send.

**Examples**

- *Host starts with DC-* → severity at least High, an analyst always decides.
- *Account is one of ceo, cfo* → an analyst always decides.
- *Detection rule contains Test* → do not start the investigation automatically.

## Recommended actions

| Condition | Guardrail to consider |
| --- | --- |
| Numerous queries *Awaiting approval* | *Queries per investigation* |
| Systematic approval of false positives | *Source updates*, in automatic mode with a high threshold |
| Increasing costs | *Analyses per hour*, *Analyses per case*, *Tokens per day* |
| Unrelated alarms grouped together | *Values too common* |
