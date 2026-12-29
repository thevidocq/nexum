# System status

Shows the operational state of Nexum for the user's organizations, updated every 30 seconds. It is the first reference when **alarms are not ingested** or **investigations do not start**.

## Summary

| Indicator | Meaning of an anomaly |
| --- | --- |
| **Overall state** | At least one component is not *Operational* |
| **Sources operational** | A SIEM does not respond or refuses the credentials |
| **AI services operational** | Errors of the model or of Mentis |
| **Integrations operational** | An integration does not respond |
| **Analyses queued** | A high value is normal after a large ingestion, if the queue advances |
| **Outbound failures 24 h** | An approved comment was not delivered to the SIEM |

## States

| State | Meaning |
| --- | --- |
| **Operational** | Regular operation |
| **Errors** | Component active, with errors in the last hour |
| **Degraded** | Partial operation or errors in the last 24 hours |
| **Failing**, **Unreachable** | Component not working: intervention required |
| **No requests in 24 h** | Component not used in the period. It is not an anomaly |
| **Not configured** | Model missing, but required by automatic investigations |
| **Not in use** | Component turned off or not required |

## Sections

### Nexum platform

State of the internal services. Anomalies must be reported to the server administrator.

### Sources

List of the SIEMs by organization. A value of **Last read** much higher than the configured interval indicates an anomaly. Opening the row shows the details.

### AI services

Models in use and Mentis, with last response, errors, response times and **tokens of the day**. *Latency p95* is the time within which 95% of the responses are provided.

### Integrations

Last operation, updates sent and failed.

### Processing

| Activity | Meaning of an error |
| --- | --- |
| **AI investigations** | Investigation interrupted: see the view *Investigation failed* |
| **Grouping into cases** | An alarm was not assessed for grouping |
| **Updates to the sources** | Comment not delivered: use *Send again* on the alarm page |
| **SOAR playbooks** | Start failed |
| **Quarantined records** | Invalid incident: see the source's *Quarantine* tab |

## Recommended daily check

1. *Overall state* is *Operational*.
2. The outbound failures are 0.
3. Token consumption is consistent with that of the previous days.
