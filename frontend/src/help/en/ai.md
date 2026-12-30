# AI analysis

Defines the agent's model, automation and instructions. The tenant's configuration is in *Settings › AI analysis*; that of a specific customer in the *AI analysis* tab of the organization.

## Configuration levels

Values are defined at platform, tenant and organization level. **The most specific level prevails.** Each section is marked *Inherited* or *Customized*. The platform's *Enforced rules* cannot be made less restrictive.

## Model

- **Models:** configured by the tenant or shared by the platform. Supported providers: Anthropic, OpenAI, Mistral, Azure OpenAI and servers compatible with the OpenAI API (vLLM, Ollama, LM Studio).
- **Default model:** used for the investigations, which cannot start without it.
- **Test connection:** check of API key and model, to be run after every change.
- **Maximum reply length:** safety limit for each reply of the model, reasoning included. When the field is empty the value is automatic: a quarter of the context window, up to 32,000 tokens. A value entered manually cannot exceed half of the window. Only the tokens actually written are billed.
- **Reasoning:** level of processing of the model. A higher level increases times and costs. For local models *Off* is recommended. A level that the model does not support is replaced by the nearest supported one.

### Verdict check

| Mode | Behaviour |
| --- | --- |
| **Warn** (default) | The verdict is presented with the remaining issues |
| **Block** | The approval requires confirmation that the issues were read |
| **Off** | Only the deterministic rules are applied |

*Correction before the analyst*, active by default, allows the model one correction of the verdict and, when the check finds a missing search, one resumption of the investigation. The use of a **checker model different** from that of the investigation increases the independence of the check.

## Knowledge

Configuration of the connection to Mentis. Reference: [Integrations and Mentis](?topic=integrations).

## Automation

- **Analyse new alarms automatically:** off by default. *Minimum severity* defines the activation level.
- **SOAR playbooks:** enables the analysts to start playbooks.

> Before activation it is advisable to examine a sample of investigations started manually. Start from the severity *High* and monitor token consumption in *System status*.

## Investigation

The **investigation instructions** describe the mandatory checks and the customer's ordinary behaviour. They are the main tool for improving the quality of the verdicts. Maximum length: 4,000 characters. Examples:

- "Sign-ins from Switzerland originate from the Lugano branch."
- "10.20.0.5 is the vulnerability scanner, active on Monday nights."
- "Accounts with the prefix svc- must not sign in interactively."

The organization's instructions **replace** those of the tenant: common elements must be present in both.

The following rules are already part of the prompts and need not be repeated in the instructions: the outcome concerns the activity of the alarm under investigation; the recommended actions follow from proven facts; isolation and restore require a proven compromise.

## Prompts

Management of the texts sent to the model. Reference: [Prompts](?topic=prompts).

## Correlation

Parameters for the recognition of duplicates and the grouping into cases. Reference: [Creation of a case](?topic=flow-case).

| Condition | Recommended action |
| --- | --- |
| Unrelated alarms grouped together | Reduction of the intervals for hosts and IPs, or of the guardrail *Values too common* |
| The same attack split into several cases | Increase of the maximum inactivity of the case |

## Tuning

For SIEM rules that generate numerous false positives (5 in 30 days) Nexum can prepare an exclusion proposal. The function is off by default. The proposals will be available in the future *Reports* section. The rule in the SIEM is always modified by authorized personnel.
