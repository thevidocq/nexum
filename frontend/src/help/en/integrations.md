# Integrations and Mentis

Integrations complement the logs with information on **users, devices, authorizations and reputation**. The agent consults them during the investigation.

## Available integrations

| Type | Products | Information consulted |
| --- | --- | --- |
| **Ticketing** | ServiceNow, Jira | Open tickets, changes and maintenance |
| **EDR** | CrowdStrike, Microsoft Defender, Trend Vision One | Devices and alerts |
| **Identity** | Microsoft Entra ID | User, MFA, risk, last sign-ins |
| **Threat intelligence** | VirusTotal, OpenCTI | Reputation of addresses, domains and hashes |
| **SOAR** | Sentinel playbooks, Splunk SOAR, Cortex XSOAR, Google SecOps SOAR, webhook | List of the available playbooks |

Except for the SOARs, all integrations operate **read only**. Starting a playbook always requires the analyst's confirmation. The state **Outcome unknown** indicates that the SOAR may have received the request and gave no readable answer: verify in the SOAR whether the playbook started before starting it again.

## Configuration

1. Select *Organization › Integrations › Add integration* and specify the type.
2. Enter address and credentials of an account **with read-only permissions**.
3. Run **Test**.
4. Run **Try a lookup** with real data, for example one of the customer's hosts, to verify the permissions as well.

Types not present in the list must be enabled by the Super admin.

## Priority criteria

- **Entra ID**, with numerous sign-in alarms: provides MFA state and the user's usual sign-ins.
- **Threat intelligence**, if questions about the reputation of addresses frequently remain open.
- **Ticketing**, if a significant share of the alarms concerns authorized activity: it allows the corresponding change to be identified.

Only public indicators are transmitted to external threat intelligence services: private addresses and internal names are blocked, and the query of a URL is removed. A server name under a public domain, for example `server01.company.com`, is not recognized as internal.

## Mentis

Mentis is the knowledge base with the customers' procedures, assets and documents. The agent consults it, for example, to identify the owner of a server, and cites the documents used.

**Activation**

1. In *Settings › AI analysis › Knowledge* enter the address and API key of Mentis. The key requires the permission *Ask questions*.
2. In *Organization › AI analysis › Knowledge* select the corresponding **Mentis customer**.

**Deactivation** for a single organization: set *Mentis customer* to *None*. Investigations continue with the model alone.

**Removing the key:** *Remove the key*, beside the field, deletes the stored key on saving.

| Setting | Description | Default value |
| --- | --- | --- |
| **Consultations during the screening** | Maximum number of consultations per investigation, in addition to the final one | 5 |
| **Wait for an answer** | Minutes to wait before continuing | 10 |

If Mentis is not reachable, the investigation continues and the condition is reported in the classification.
