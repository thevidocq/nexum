# System status

It tells whether Nexum is working for your customers. It refreshes every 30 seconds. It is the first page to open when **no alarms arrive** or **investigations do not start**.

## The summary

| Box | If it is not right |
| --- | --- |
| **Overall state** | Look further down for the row that is not *Operational* |
| **Sources operational** | A SIEM does not answer or refuses the credentials |
| **AI services operational** | The model or Mentis give errors |
| **Integrations operational** | An integration does not answer |
| **Analyses queued** | A high number is normal after a large import, if the queue moves |
| **Outbound failures 24 h** | An approved comment did not reach the SIEM |

## The states

| State | Meaning |
| --- | --- |
| **Operational** | It works |
| **Errors** | It answers, but gave errors in the last hour |
| **Degraded** | It works with problems, or something failed in the last 24 hours |
| **Failing**, **Unreachable** | It does not work: someone has to act |
| **No requests in 24 h** | Nobody used it: it is not a problem |
| **Not configured** | The model is missing, but automatic investigations need it |
| **Not in use** | Turned off or not needed |

## The sections

### Nexum platform

The internal services. If one is not *Operational*, tell whoever runs the server.

### Sources

A row for each SIEM, by customer. Look at **Last read**: if it is much older than the interval you set, there is a problem. Press the row for the details.

### AI services

Every model in use and Mentis, with last response, errors, speed and **tokens today**. *Latency p95* is the time within which 95 answers out of 100 arrive.

### Integrations

Last action, what was sent and what failed.

### Processing

| Activity | What a failure means |
| --- | --- |
| **AI investigations** | An investigation stopped: see the view *Investigation failed* |
| **Grouping into cases** | An alarm stayed out of its case |
| **Updates to the sources** | A comment did not arrive: open the alarm and use *Send again* |
| **SOAR playbooks** | A start failed |
| **Quarantined records** | An incident could not be read: see the source's *Quarantine* tab |

## One check a day

1. Is the *Overall state* *Operational*?
2. Are the outbound failures 0?
3. Are today's tokens in line with the last days?
