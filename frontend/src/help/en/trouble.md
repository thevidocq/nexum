# Problems and solutions

## Sign-in

| Problem | Solution |
| --- | --- |
| The 6-digit code is not accepted | Verify that the device's date and time are set automatically. Wait for the next code: each code can be used once |
| The account is locked | Wait 15 minutes or request a password reset link from an administrator |
| The invitation link is not valid | The link has expired or was already used: request a new one from an administrator |
| A customer is not visible | The organization is not assigned to the user: request the assignment from an administrator |
| An operation is not available | The role does not permit it, or the alarm is owned by another analyst |

## Alarms

| Problem | Verification |
| --- | --- |
| No new alarms are ingested | *System status › Sources*. The most frequent cause is an expired client secret |
| An incident present in the SIEM does not appear in Nexum | The incident is below the minimum severity, already closed in the SIEM, or an **occurrence**: search for its number |
| An alarm cannot be closed | It is an occurrence and follows the first alarm of the series, or it is owned by another analyst |
| *Someone else changed this in the meantime* | Another user modified the element: reload the page and repeat the operation |

## Investigations

| Message | Meaning | Action |
| --- | --- | --- |
| *In queue 3 of 7* | Other investigations take precedence | None |
| Hourly analysis limit reached | Maximum number of investigations in the last hour | Wait, or request an increase of *Analyses per hour* from the administrator |
| The provider's account has no credit | Credit exhausted with the model provider | Top-up by the administrator |
| The model provider refused the API key | Key expired or revoked | Update by the administrator, in *AI analysis › Model* |
| The provider's request limit was reached | Too many simultaneous requests | Restart the investigation after a few minutes |
| The model does not exist for this key | Model renamed or withdrawn by the provider | Selection of another model by the administrator |
| The model did not answer in time | No answer from the model, after four attempts at growing intervals | Run the investigation again. If it happens again, the administrator checks the provider or the model's server |
| This is the earlier verdict | The model did not answer while the verdict was being revised: the steps indicated are not considered | Run the investigation again before deciding |
| Mentis did not answer in time | The investigation continues without Mentis | None, if occasional |

In every case the investigation can be restarted with **Start again**: no data was sent to the source.

## Verdicts

| Problem | Solution |
| --- | --- |
| High number of verdicts *Needs an analyst* | Examine the open questions: the most frequent causes are a missing integration and the query limit |
| The agent does not consider known information about the customer | Add it to the organization's *investigation instructions* |
| Two investigations of the same alarm produced different outcomes | Possible in borderline cases: compare the evidence and reject the less supported verdict, stating the decisive element |
| Comment not sent | Examine the reason given, resolve the cause and select **Send again**. Reference: [Source update](?topic=flow-source-update) |

## Requesting support

The report must include:

1. Number of the alarm or case.
2. Date and **time** of the problem.
3. **Exact text** of the message, or a screenshot.

Passwords, codes and API keys must never be included.
