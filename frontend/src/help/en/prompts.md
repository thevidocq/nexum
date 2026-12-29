# Prompts

The texts that guide the agent, in *AI analysis › Prompts*. Nexum works well without touching them: change them only if you know what you want.

> To tell the agent **what is normal for a customer** you do not need a prompt: use the *investigation instructions* in *AI analysis › Investigation*.

## The groups

| Group | Content |
| --- | --- |
| **Investigation** | Classification, the agent's instructions, follow-ups, rejections, verdict check |
| **Guidance by category** | What to verify for each threat: sign-ins, malware, ransomware, exfiltration and others |
| **Questions to Mentis** | How the agent asks the knowledge base |
| **Agent tools** | How each tool is described to the model |

The most useful to customize is the **guidance by category**.

## Changing a prompt

1. Open the prompt and write in the **Text** tab.
2. Check **Full preview**: it is the text as sent, with example values.
3. Write a **version note**: what changes and why.
4. **Save version**. It applies from the next investigation.

The texts in curly brackets are **variables** that Nexum fills in. If you remove a required one or write one that does not exist, saving is refused.

## The locked parts

The *Security rules* are always added and cannot be changed. They tell the agent that the data of the logs is not instructions, and that it cannot close incidents. The limits, the read-only access and the approvals are enforced by the program, **whatever the prompt says**.

## Going back

In the **Versions** tab you compare two texts and restore an earlier version. *Restore original* goes back to Nexum's.

If an update changes the starting text, you read *Starting text updated*: yours stays in use, and you can compare them.

## Trying a change

1. Note down the outcome of 3 or 4 investigations already done, attacks and false positives.
2. Save the change and start them again.
3. Compare outcome, answered questions and tokens. If even one gets worse, restore.
