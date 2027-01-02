# Models and rules of the platform

*Platform › AI analysis* defines the default values of all tenants and the rules that cannot be made less restrictive.

## Shared models

The **Models** section allows a model to be added and made available to all tenants. API key and address are not visible to the tenants. Consumption is charged to the platform's account with the provider.

## Enforced rules

| Rule | Effect | Default |
| --- | --- | --- |
| **Raw logs never sent** | Prevents all tenants from transmitting log lines to the model | Off |
| **Maximum analyses per hour** | Limit for each tenant. 0: no limit | 120 |
| **Maximum tokens per day** | Limit for each tenant. 0: no limit | 0 |
| **Investigations in parallel** | Simultaneous investigations on the **whole** platform. Applied within seconds, without a restart | 2 |

Tenants and organizations can only apply more restrictive values.

### Sizing of parallel investigations

- **External model:** increase the value gradually, for example from 2 to 4, verifying in *System status* that no errors due to the provider's limits occur.
- **Internally hosted model:** keep to the number of simultaneous requests supported by the GPU, often 1 or 2.

The queue is common to all tenants and follows the order of request.

## Prompts and guardrails

The values defined at platform level apply to the tenants without customizations.

## Integrations

*Platform › Integrations* lists the installed types. **Enable** makes a type configurable by the tenants, which manage its addresses and credentials.

**Allow private network addresses and plain HTTP** is intended for internal systems reachable through a VPN. Without this need it must remain off.

## Mentis

The connection to Mentis is configured by each tenant, to guarantee the separation of the documents.
