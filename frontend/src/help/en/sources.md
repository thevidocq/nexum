# Sources

A source is the SIEM of an organization. It provides the alarms, is queried during investigations and receives the approved comments.

## Supported sources and minimum permissions

| Source | Required permissions |
| --- | --- |
| **Microsoft Sentinel** | *Microsoft Sentinel Reader* for the incidents, *Log Analytics Reader* for the queries, *Microsoft Sentinel Responder* for the comments |
| **Splunk Enterprise Security** | Role *ess_analyst* with *edit_notable_events*, search on the *notable* index and on the indexes of interest |
| **Google Security Operations** | *Chronicle API Viewer*, plus *caseComments.update* and *cases.update* for comments and closure |

Microsoft Sentinel requires an app registration in Entra ID with a client secret, Splunk an authentication token, Google the JSON key of a service account.

Without write permissions ingestion and investigations remain operational, but the approved comments are *Not sent*.

## Adding a source

Select *Organization › Sources › Add source* and complete the following fields.

| Field | Guidance |
| --- | --- |
| **Name** | Short and identifying, for example *BO-SENTINEL*: it is shown in the queue |
| **Polling interval** | From 30 seconds to 15 minutes. Recommended value: 60 seconds |
| **Minimum severity** | Threshold below which incidents are not ingested |
| **First import: hours back** | Up to 720. With automatic analysis active, a long period starts a high number of investigations |
| **Import incidents already closed** | To be activated only to recover history |
| **Severity mapping** | Correspondence between the values of the SIEM and the severities of Nexum |

**Test connection** verifies credentials and permissions and lists the missing ones.

## Tabs

- **Configuration:** parameters and credentials.
- **Runs:** ingestions performed, with the incidents read, new, updated and filtered.
- **Errors:** error responses of the SIEM.
- **Quarantine:** invalid incidents.
- **Schema:** tables the agent can query, updated daily or on request with *Read again*.

> If a table that exists in the SIEM is reported as missing during an investigation, update the list with **Read again** in the *Schema* tab.

## Deactivation

A source that is turned off is neither ingested nor queried and does not receive the approved updates. When it is turned on, ingestion resumes from the last recorded point. A source with associated alarms cannot be deleted.

## Credential management

Credentials are encrypted and no longer viewable. To replace them, enter the new value; an empty field keeps the existing one. The renewal of the **client secret** must be planned before it expires, the most frequent cause of interrupted ingestion.
