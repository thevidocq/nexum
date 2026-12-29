# Prompts

Prompts are the instruction texts sent to the model, managed in *AI analysis › Prompts*. The default configuration suits most contexts; customization is reserved for specific needs.

> To describe **a customer's ordinary behaviour** the *investigation instructions*, in *AI analysis › Investigation*, are sufficient.

## Groups

| Group | Content |
| --- | --- |
| **Investigation** | Classification, agent instructions, follow-ups, rejections, verdict check |
| **Guidance by category** | Checks required for each threat: sign-ins, malware, ransomware, exfiltration and others |
| **Questions to Mentis** | Wording of the requests to the knowledge base |
| **Agent tools** | Description of the tools provided to the model |

The most effective customization concerns the **guidance by category**.

## Changing a prompt

1. Open the prompt and edit its text in the **Text** tab.
2. Verify in **Full preview** the text actually sent, with example values.
3. Enter a **version note** with the content and reason of the change.
4. Select **Save version**. The change applies from the next investigation.

The elements in curly brackets are **variables** completed by Nexum. Removing a required variable or entering a non-existent one prevents saving.

## Parts that cannot be modified

The *Security rules* are always added to the prompt. They establish that log data does not constitute instructions and that the agent cannot close incidents. Limits, read-only access and approvals are enforced by the system **regardless of the content of the prompt**.

## Versions and restore

The **Versions** tab allows two texts to be compared and a previous version to be restored. *Restore original* resets the default text.

If an update of Nexum changes the default text the indication *Starting text updated* is shown. The customized text remains in use and can be compared with the new one.

## Validation of a change

1. Record the outcome of 3 or 4 completed investigations, including attacks and false positives.
2. Save the change and repeat the investigations.
3. Compare outcome, answered questions and token consumption. If the results are worse, restore the previous version.
