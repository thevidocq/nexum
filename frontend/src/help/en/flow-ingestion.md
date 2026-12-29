# Ingestion from the sources

How an incident of the SIEM becomes an alarm of Nexum. Nexum reads the incidents, **it does not copy the logs**: those stay in the source and are queried only during an investigation.

```flow
lanes: Source, Nexum, Result
read 1.2 download Reads the incidents | New and changed since the last read.
time 2.1 clock Interval over | Every 60 seconds at first.
valid 2.3 check Readable data? | Each incident is checked on its own.
bad 3.3 alert-triangle Quarantine | Kept and visible, not discarded.
level 2.5 funnel Severe enough? | After the severity mapping.
low 3.5 x Filtered | Below the source's minimum severity.
save 2.7 file Saves the alarm | New, or updated if already there.
group 2.8 layers Duplicates and cases | Grouping rules.
queue 3.9 bell Alarm queue | Visible to the customer's analysts.
time > read
read > valid
valid > bad : No
valid > level : Yes
level > low : No
level > save : Yes
save > group
group > queue
```

## The guarantees

- **No copies.** An incident read again updates its alarm, it does not create another.
- **Nothing lost after an interruption.** Nexum goes on from the last saved point.
- **Late records are not lost.** Every read covers the minutes before too, because SIEMs record late.
- **An unreadable incident does not stop the others.** It goes to quarantine and the read goes on.
- **A source that is stuck does not slow the others down.**

## Severity

Each source has a **mapping**: for each value of the SIEM you choose Nexum's severity (Critical, High, Medium, Low). Sentinel, for example, has no *Critical*: you decide how to treat *High*.

Below the **minimum severity** the incident is not imported. A rule of the customer that raises the severity applies before this check.

## Where to look

| Question | Where |
| --- | --- |
| Is the source being read? | *System status › Sources*, column *Last read* |
| How many incidents did it read? | Source › *Runs*: read, new, updated, filtered |
| Why is an incident missing? | *Runs* (filtered?) and *Quarantine* (unreadable?) |
| What error did it give? | Source › *Errors* |
