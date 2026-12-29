# Tenants and super admins

Pages for Super admins only. A tenant is a company that uses Nexum: its data is kept apart from every other tenant's.

## Creating a tenant

1. *Tenants › New tenant*.
2. Name, identifier (lower-case letters, digits and hyphens) and default language.
3. Name and e-mail of the **first tenant admin**.
4. Copy the **invitation link** and send it yourself: Nexum does not send e-mail. It is valid for 72 hours.

From then on the tenant admin manages everything alone.

## More administrators of a tenant

Open the tenant and use **Invite admin**. It is also the way when the only administrator lost access.

## Suspending a tenant

- Its users can no longer sign in.
- Imports and automatic investigations stop.
- The data stays. *Reactivate tenant* puts everything back.

## Super admins

The first is created on the server, the others from *Super admins › Invite user*. Keep **at least two**: nobody can reset their own second factor.

A Super admin does not see the tenants' alarms. To try the working pages you need a user inside a tenant.

## State of the platform

*System status* shows workers, scheduler, database and queues, and the sources of every tenant. If **no instance** of the worker reports, neither imports nor investigations run.
