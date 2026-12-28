# AI analysis

How the agent works: with which model, when it starts on its own, what it must know of the customer. It is set for the whole tenant in *Settings › AI analysis* and, where needed, for a single customer in its own tab.

## Which level wins

Platform → tenant → organization. **The most specific applies.** A section says whether it is *Inherited* or *Customized*. The platform's *Enforced rules* cannot be loosened.

## Model

- **Models:** the tenant's own and those shared by the platform. Providers: Anthropic, OpenAI, Mistral, Azure OpenAI, or a server of your own that speaks OpenAI's API (vLLM, Ollama, LM Studio).
- **Default model:** the one that investigates. Without it, investigations do not start.
- **Test connection** after every change: it checks key and model.
- **Reasoning:** how much the model thinks before answering. The higher, the slower and more expensive. For a local model *Off* is usually best.

### Verdict check

| Mode | What it does |
| --- | --- |
| **Warn** (at first) | Shows the verdict with the doubts that remain |
| **Block** | With doubts, you must confirm that you read them to approve |
| **Off** | Only the fixed rules, without a checker model |

*Correction before the analyst*, on at first, sends the verdict back to the model once to be corrected. A **checker model different** from the one that investigates makes the check more independent.

## Knowledge

The connection to Mentis. See [Integrations and Mentis](?topic=integrations).

## Automation

- **Analyse new alarms automatically:** off at first. With *Minimum severity* you choose from which level it starts.
- **SOAR playbooks:** lets the analysts start them.

> Before turning it on, try a few dozen investigations by hand. Then begin with *High* and watch the tokens in *System status* for some days.

## Investigation

The **investigation instructions**: what to always verify and what is normal for the customer. It is the simplest way to get better verdicts. Up to 4,000 characters. Examples:

- "Sign-ins from Switzerland are the Lugano branch."
- "10.20.0.5 is the vulnerability scanner, active on Monday nights."
- "Accounts beginning with svc- must never sign in interactively."

The organization's text **replaces** the tenant's: if needed, repeat the common parts.

## Prompts

The texts sent to the model. See [Prompts](?topic=prompts).

## Correlation

Duplicates and grouping into cases: time windows, entities that join, what to do when the case is closed. What each value means is in [How a case is born](?topic=flow-case).

| If you notice that… | Try to… |
| --- | --- |
| Unrelated alarms end up together | Shorten the windows for hosts and IPs, or lower *Values too common* in the guardrails |
| One attack is split into several cases | Raise the idle time of the case |

## Tuning

When a rule of the SIEM gives many false positives (5 in 30 days), Nexum prepares a proposal to exclude them. The proposals will show in the coming *Reports* section. A person always changes the rule, in the SIEM.
