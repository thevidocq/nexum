# Users and roles

The page manages access to the platform and visibility of the organizations. The permissions of each role are described in [Roles and permissions](?topic=roles).

## Inviting a user

1. Select *Users and roles › Invite user*.
2. Specify name, e-mail, role and organizations.
3. Select **Create invitation** and copy the generated link.
4. Transmit the link to the user through a secure channel: Nexum does not send e-mail.

The link is valid for 72 hours and can be used once. After it expires, a **new invitation link** can be generated from the user's page.

## Assignment of the organizations

- **All organizations, including future ones:** visibility of the whole tenant.
- **Selected organizations:** the others are not visible on any page, counts included.

*Tenant admin* and *SOC lead* always have full visibility.

## Operations on a user

| Operation | Use | Effect |
| --- | --- | --- |
| **Password reset link** | Forgotten password | Link valid for 60 minutes. The second factor is still required |
| **Reset two-factor** | Device lost or replaced | New configuration at the next sign-in |
| **Disable** | End of service or long absence | Access revoked, history kept |
| **Withdraw invitation** | Incorrect invitation | Link no longer valid |

> The identity of the requester must be **verified through an independent channel** before resetting the second factor: it is a frequent account compromise technique.

## Offboarding a user

1. Identify the alarms owned by the user in the queue and reassign them with **Assign**.
2. Disable the user. The active sessions are ended.

## Second factor

Two-factor authentication is mandatory. Individual users can be exempted, with a reduction of the level of protection. The exemption is recorded in the audit log.
