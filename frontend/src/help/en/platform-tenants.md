# Tenants and Super admins

Functions reserved for Super admins. A tenant corresponds to a company that uses Nexum; the data of different tenants is kept separate.

## Creation of a tenant

1. Select *Tenants › New tenant*.
2. Specify name, identifier (lower-case letters, digits and hyphens) and default language.
3. Specify name and e-mail of the **first tenant admin**.
4. Copy the **invitation link** and transmit it through a secure channel: Nexum does not send e-mail. The link is valid for 72 hours.

The tenant is then managed by its own administrator.

## Additional administrators

The function **Invite admin**, on the tenant's page, adds administrators and restores access when the only administrator is unavailable.

Selecting an administrator in the list opens the account's sheet, with its actions:

- **Disable:** access is revoked at once and the open sessions are closed. *Enable* restores the account.
- **Password reset link:** to be sent through a secure channel.
- **Reset two-factor:** a new enrolment is requested at the next sign-in.

## Suspension of a tenant

- The tenant's users cannot sign in.
- Ingestion and automatic investigations are stopped.
- The data is retained. *Reactivate tenant* restores operation.

## Super admins

The first account is created on the server, the following ones from *Super admins › Invite user*. **At least two** Super admins are required, because nobody can reset their own second factor.

The same actions are available for the Super admins, except on one's own account. The last active Super admin cannot be disabled.

Super admins have no visibility of the tenants' alarms. Access to the operational functions requires an account belonging to the tenant.

## State of the platform

*System status* shows workers, scheduler, database, queues and sources of all tenants. Without **active instances** of the worker, neither ingestion nor investigations are executed.
