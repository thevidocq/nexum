# Models and rules of the platform

*Platform › AI analysis* sets the first values of every tenant and the rules nobody can loosen.

## Sharing a model

In **Models** add a model and make it available to all tenants. The tenants can use it but see neither its key nor its address. What they use is charged to your account with the provider.

## Enforced rules

| Rule | Effect | At first |
| --- | --- | --- |
| **Raw logs never sent** | No tenant can send log lines to the model | Off |
| **Maximum analyses per hour** | A ceiling for each tenant | 120 |
| **Maximum tokens per day** | A ceiling for each tenant. 0: none | 0 |
| **Investigations in parallel** | How many run together on the **whole** platform | 2 |

Tenants and organizations can only make them stricter.

### How many investigations in parallel

- **External model:** raise it a little at a time, for example from 2 to 4, and look in *System status* for errors about the provider's limit.
- **Model of your own:** keep to how many requests at once the graphics card can take, often 1 or 2.

There is one queue for all tenants: who asks first, starts first.

## Prompts and guardrails

The prompts and guardrail values set here apply to the tenants that do not have their own.

## Integrations

*Platform › Integrations* lists the types installed. **Enable** those the tenants may configure: addresses and credentials stay with them.

**Allow private network addresses and plain HTTP** is only for internal systems reached through a VPN. Leave it off if you do not need it.

## Mentis

It is not set here: each tenant connects its own, so nobody can read another's documents.
