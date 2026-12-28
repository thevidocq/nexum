# Users and roles

Who can come in and which customers they see. What each role can do is in [Roles and permissions](?topic=roles).

## Inviting a person

1. *Users and roles › Invite user*.
2. Enter name, e-mail, role and organizations.
3. Press **Create invitation** and **copy the link**.
4. Send it to the person yourself: Nexum does not send e-mail.

The link is valid for 72 hours and works once. If it expires, open the user and create a **new invitation link**.

## Choosing the organizations

- **All organizations, including future ones:** for those who follow the whole SOC.
- **Only some:** the analyst does not see the other customers on any page, not even in the counts.

*Tenant admin* and *SOC lead* always see everything.

## The actions on a user

| Action | When to use it | Effect |
| --- | --- | --- |
| **Password reset link** | They forgot it | Valid for 60 minutes. The 6-digit code is still asked for |
| **Reset two-factor** | They lost or changed the phone | They set it up at the next sign-in |
| **Disable** | They leave the team or are away for long | They can no longer come in, the history stays |
| **Withdraw invitation** | Wrong invitation | The link stops working |

> Before resetting a second factor, **verify the identity** of who asks through another channel. It is the typical request of someone trying to steal an account.

## When a person leaves the team

1. Assign their alarms to others: find them in the queue and use **Assign**.
2. Disable them. Their sessions end.

## The second factor

It is required. A single user can be exempted, but then a stolen password would be enough to come in. The exemption stays in the audit log.
