# Sources

A source is a customer's SIEM. The alarms come from here, the agent queries the logs here, the approved comment goes back here.

## Supported sources and minimum permissions

| Source | Permissions to ask for |
| --- | --- |
| **Microsoft Sentinel** | *Microsoft Sentinel Reader* for the incidents, *Log Analytics Reader* for the queries, *Microsoft Sentinel Responder* for the comments |
| **Splunk Enterprise Security** | Role *ess_analyst* with *edit_notable_events*, search on the *notable* index and on the indexes to investigate |
| **Google Security Operations** | *Chronicle API Viewer*, plus *caseComments.update* and *cases.update* for comments and closure |

Sentinel needs an app registration in Entra ID with a client secret. Splunk needs an authentication token. Google needs the JSON key of a service account.

Without the write permissions Nexum still works: the approval records the verdict, but the comment will be *Not sent*.

## Adding a source

*Organization › Sources › Add source*.

| Field | Advice |
| --- | --- |
| **Name** | Short and easy to recognise, for example *BO-SENTINEL*: it shows in the queue |
| **Polling interval** | From 30 seconds to 15 minutes. 60 seconds is right almost always |
| **Minimum severity** | Below it, incidents are not imported |
| **First import: hours back** | Up to 720. Careful: with automatic analysis on, a long import starts many investigations |
| **Import incidents already closed** | Useful for history, usually no |
| **Severity mapping** | For each value of the SIEM, the severity in Nexum |

Press **Test connection**: it checks credentials and permissions and says what is missing.

## The tabs of a source

- **Configuration**
- **Runs:** every read, with the incidents read, new, updated and filtered.
- **Errors:** what the SIEM answered.
- **Quarantine:** incidents that could not be read.
- **Schema:** the tables the agent can query, updated once a day. *Read again* updates them at once.

> If the agent says that a table does not exist but you know it does, press **Read again** in *Schema*.

## Turning a source off

While it is off it is not read or queried, and approved updates do not leave. When it is on again it goes on from where it was. A source with alarms cannot be deleted.

## Credentials

They are encrypted and never shown again. To change them write the new value; an empty field keeps the stored one. Note down when the **client secret expires**: it is the most common reason for a source that stops working.
