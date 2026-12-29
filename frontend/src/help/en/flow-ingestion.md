# Ingestion from the sources

Describes how an incident of the SIEM becomes an alarm of Nexum. Incidents are ingested, **not logs**, which remain in the source and are queried only during an investigation.

```flow
lanes: Source, Nexum, Result
time 2.1 clock Schedule | Default interval: 60 seconds.
read 1.2 download Incident reading | New and modified since the last ingestion.
valid 2.3 check Valid data? | Check performed on every incident.
bad 3.3 alert-triangle Quarantine | Incident kept and available for consultation.
level 2.5 funnel Severity admitted? | After the severity mapping.
low 3.5 x Excluded | Below the source's minimum severity.
save 2.7 file Recording | New alarm or update of an existing one.
group 2.8 layers Duplicates and cases | Grouping rules.
queue 3.9 bell Alarm queue | Available to the organization's analysts.
time > read
read > valid
valid > bad : No
valid > level : Yes
level > low : No
level > save : Yes
save > group
group > queue
```

## Reliability guarantees

- **No duplication.** An incident ingested several times updates the existing alarm.
- **Recovery after an interruption.** Ingestion resumes from the last recorded point.
- **Handling of delays.** Every read includes the preceding minutes, to cover incidents the SIEM recorded late.
- **Isolation of errors.** An invalid incident is quarantined without interrupting ingestion.
- **Independence of the sources.** The unavailability of one source does not affect the others.

## Severity

The source's **mapping** associates each value of the SIEM with a severity of Nexum (Critical, High, Medium, Low). Microsoft Sentinel, for example, has no *Critical* level: the correspondence of *High* is defined by the administrator.

Incidents below the **minimum severity** are not ingested. The organization's rules that raise the severity are applied before this check.

## Control points

| Verification | Reference |
| --- | --- |
| Ingestion active | *System status › Sources*, column *Last read* |
| Number of incidents ingested | Source › *Runs*: read, new, updated, filtered |
| Missing incident | *Runs* (excluded by severity) and *Quarantine* (invalid) |
| Ingestion errors | Source › *Errors* |
