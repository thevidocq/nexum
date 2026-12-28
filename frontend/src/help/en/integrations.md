# Integrations and Mentis

The logs say what happened. The integrations say **who, on which device and whether it is normal**. The agent reads them on its own during the investigation.

## What can be connected

| Type | Products | What the agent reads |
| --- | --- | --- |
| **Ticketing** | ServiceNow, Jira | Open tickets, changes and maintenance |
| **EDR** | CrowdStrike, Microsoft Defender, Trend Vision One | Devices and alerts |
| **Identity** | Microsoft Entra ID | User, MFA, risk, last sign-ins |
| **Threat intelligence** | VirusTotal, OpenCTI | Reputation of addresses, domains and hashes |
| **SOAR** | Sentinel playbooks, Splunk SOAR, Cortex XSOAR, Google SecOps SOAR, webhook | The list of playbooks to start |

Except for the SOARs, they are all **read only**: Nexum changes nothing in those systems. A playbook starts only when a person confirms it.

## Adding an integration

1. *Organization › Integrations › Add integration* and choose the type.
2. Enter address and credentials. Use an account **with read permissions only**.
3. Press **Test**.
4. Use **Try a lookup** with something real, for example one of the customer's hosts: this checks the permissions too.

If the type you look for is not there, a Super admin has to enable it.

## Which one to connect first

- **Entra ID**, if many alarms are about sign-ins: it says whether the user has MFA and where they usually sign in from.
- **Threat intelligence**, if many investigations stay open on "is this address malicious?".
- **Ticketing**, if many alarms are authorised activity: the agent can find the change.

Outside, the agent only asks for the reputation of public indicators, never of internal names or addresses.

## Mentis

Mentis is the knowledge base: the customer's procedures, assets and documents. The agent asks it things like "whose server is this?" and cites the documents used.

**Connecting it**

1. In *Settings › AI analysis › Knowledge* enter the address and API key of Mentis. The key needs the permission *Ask questions*.
2. In *Organization › AI analysis › Knowledge* choose the matching **Mentis customer**.

**Disconnecting it** for one customer: set *Mentis customer* to *None*. The investigations go on with the model alone.

| Setting | Meaning | First value |
| --- | --- | --- |
| **Consultations during the screening** | How many questions each investigation can ask, besides the final one | 5 |
| **Wait for an answer** | How many minutes to wait before going on | 10 |

If Mentis does not answer, the investigation goes on and the classification says so.
