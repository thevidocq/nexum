# Common problems

## Signing in

| Problem | What to do |
| --- | --- |
| The 6-digit code is refused | Check that the **phone's time** is automatic. Wait for the next code: each works once |
| Account locked | Wait 15 minutes, or ask for a password reset link |
| The invitation link does not work | It expired or was used: ask for a new one |
| I do not see a customer | It is not among your organizations: ask an administrator |
| I do not see a button | Your role does not allow it, or someone else has the alarm in charge |

## Alarms

| Problem | What to check |
| --- | --- |
| No alarms arrive | *System status › Sources*. Often a client secret has expired |
| An incident I see in the SIEM is missing | It is below the minimum severity, already closed in the SIEM, or an **occurrence**: search for its number |
| An alarm cannot be closed | It is an occurrence and follows the first of the series, or someone else has it in charge |
| *Changed by someone else* | Reload the page and do it again: a colleague got there first |

## Investigations

| Message | What it means | Who acts |
| --- | --- | --- |
| *In queue 3 of 7* | Other investigations come first. Wait | Nobody |
| Hourly analysis limit reached | Too many investigations in the last hour | Wait, or an administrator raises *Analyses per hour* |
| The provider's account has no credit | It must be topped up with the model's provider | Who pays for the model |
| The model provider refused the API key | Key expired or revoked | An administrator, in *AI analysis › Model* |
| The provider's request limit was reached | Too many requests together | Try again in a few minutes |
| The model does not exist for this key | The model's name changed or was withdrawn | An administrator chooses another |
| Mentis did not answer in time | The investigation goes on anyway | Nobody, if it is rare |

In any case you can press **Start again**: nothing was sent to the source.

## Verdicts

| Problem | What to do |
| --- | --- |
| Too many verdicts *Requires an analyst* | Read which questions stay open: often an integration is missing, or the queries ran out |
| The agent does not know something obvious about the customer | Write it in the customer's *investigation instructions* |
| The same alarm got two different outcomes | It happens in borderline cases: what counts is the stronger evidence. Reject it and name the decisive fact |
| Comment not sent | Read the reason, solve it, then **Send again**. See [Updating the source](?topic=flow-source-update) |

## Asking for help

Always say:

1. The number of the alarm or of the case.
2. The **time** of the problem.
3. The **exact text** of the message, or a screenshot.

Never send passwords, codes or API keys.
