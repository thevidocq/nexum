# Source simulator

Use Nexum without any real SIEM or EDR: a simulator plays the part of your organizations' sources, and Nexum
reads it exactly as it would read Microsoft Sentinel. Alarms arrive, change, get closed in the source;
some sources fail now and then. Everything you do in Nexum (queue, take ownership, journal, analysis,
connector health, quarantine) works on this data as it would on real data.

It is a development and demo tool. **It is off by default and must never be enabled on a production
installation.**

- [How it works](#how-it-works)
- [Start a simulation](#start-a-simulation)
- [Commands](#commands)
- [Scenarios](#scenarios)
- [Turn the simulation off](#turn-the-simulation-off)
- [Write a scenario](#write-a-scenario)
- [Safety](#safety)
- [Troubleshooting](#troubleshooting)
- [For developers](#for-developers)

## How it works

```
 scenario (YAML) ──▶ simulator ◀── HTTPS-like API calls ── worker (real connector plugin) ──▶ alarms in Nexum
                   (emulates the vendor APIs:
                    Entra ID token, Sentinel incidents and entities)
```

- The **simulator** is an extra container (`simulator`, Compose profile `sim`). It emulates the vendor
  APIs with the same paths, parameters, pagination and error responses as the real ones.
- A **scenario** describes organizations, their sources, how many alarms each source raises per day, which
  kinds, how they evolve in the source, and the faults the source suffers.
- `sim load` creates in Nexum a **simulated tenant** named *Simulation – &lt;scenario&gt;* with the
  scenario's organizations, three users and one **simulated connector** per source.
- The simulated connectors are ordinary connectors run by the worker, with one difference: their
  requests go to the simulator instead of the vendor. So the whole ingestion path is exercised: plugin,
  cursor, deduplication, quarantine, retries, health, circuit breaker.
- The data is **deterministic**: a scenario started at a given time always produces the same incidents.
  A restart of the simulator resumes the running scenario where it was.
- In the interface the only sign is the word **Simulated** next to the source type of a connector, and in
  the tenant list of the Super Admin.

- The simulator emulates **only the sources**. AI analysis of the simulated alarms uses the real models and
  Mentis configured: the simulated tenant inherits *Platform › AI analysis* (or set its own in *Settings ›
  AI analysis*); map each simulated organization to a Mentis customer in its *AI analysis* tab.

What is emulated today: **Microsoft Sentinel** (token, incidents with paging and `$filter`, entities, queries, schema, updates) **Splunk Enterprise Security** (notables through the search API, the review history, SPL queries, indexes and fields, `notable_update`) and **Google Security Operations** (service account token, cases with their involved entities, comments, closing, UDM search). Each new connector comes with its emulation (CrowdStrike Falcon…); the scenario then uses `type: crowdstrike` and so on.

## Start a simulation

On the server where Nexum runs (installed as in [INSTALL.md](../INSTALL.md)):

1. Enable the simulator in `.env`:

   ```
   NEXUM_SIMULATOR_ENABLED=true
   ```

2. Start the simulator and recreate the services that read the setting:

   ```sh
   docker compose --profile sim up -d simulator
   docker compose up -d api worker scheduler
   ```

3. Load a scenario (`--language it` for an Italian interface by default):

   ```sh
   docker compose exec api python -m app.cli sim load mssp-demo --language it
   ```

   The command prints three sign-in accounts. **They are shown only once**: copy them.

   ```
   Tenant 'Simulation – mssp-demo' created: 3 organizations, 3 simulated connectors.
   The connectors read the simulator every 60 s; the first alarms appear within a minute.

   Sign-in accounts (shown only now; no second factor, simulated tenant only):
     tenant_admin  admin@sim-mssp-demo.local          Hq4mT9xLw2ZcR7bN
     soc_lead      lead@sim-mssp-demo.local           pW8sKd3NvY6fJ2qA
     analyst       analyst@sim-mssp-demo.local        Tc5rG1zMx7BhE4uL
   ```

4. Open Nexum and sign in with one of them. Within a minute the queue fills with the last 48 hours of
   alarms; new ones keep arriving.

The three accounts see every organization of the simulated tenant: the SOC lead and the analyst to work the
queue (try taking the same alarm from two browsers), the tenant admin to look at connectors, runs,
errors and quarantine. They have no second factor, being demo accounts of a simulated tenant only.

If you lose the passwords, run `sim reset` and `sim load` again: the scenario starts over.

## Commands

All commands run in the `api` container:

| Command | What it does |
| --- | --- |
| `python -m app.cli sim list` | Scenarios available, with their sources and rates |
| `python -m app.cli sim load <scenario> [--language en\|it]` | Starts the scenario in the simulator and creates the simulated tenant, organizations, users and connectors. Refused if a simulation is already loaded |
| `python -m app.cli sim status` | Running scenario, incidents in each simulated source, faults active now, alarms in Nexum per connector |
| `python -m app.cli sim clear` | Deletes the simulated alarms with their investigations, and their cases; keeps tenant, organizations, users, connectors, integrations, models, settings, audit records and evaluations. The sources are read again from their first import's hours back (49 for the demo scenarios). Refused while an investigation is queued or running |
| `python -m app.cli sim switch <scenario>` | As `clear`, and goes on with another scenario: the tenant keeps its name, organizations, users, connectors, models and settings. The scenario must have at least one of its organizations (`mssp-demo`, `mssp-multi`, `mssp-enterprise` and `mssp-enterprise-siems` have them in common); otherwise it is refused and nothing changes. A connector whose source is not in the new scenario is deleted, with what was set on it; missing connectors and organizations are created; an organization without a source in the new scenario stays, with its settings |
| `python -m app.cli sim report` | What Nexum made of the alarms compared with what really happened, for `mssp-enterprise` and `mssp-enterprise-siems` ([Report](#report)). Reads only and asks no model |
| `python -m app.cli sim reset` | Stops the scenario and deletes every simulated tenant with **all** its data (alarms, journal, analyses, users, connectors, runs, audit records of that tenant). Tenants that are not simulated are never touched |

Example:

```sh
docker compose exec api python -m app.cli sim status
```

```
Simulator: scenario mssp-demo since 2026-12-06T08:37:08+00:00
  BO-SENTINEL          40 incidents in the source
  OSL-SENTINEL         41 incidents in the source
  ENN-SENTINEL         28 incidents in the source
Nexum: Simulation – mssp-demo
  BO-SENTINEL          33 alarms
  ENN-SENTINEL         25 alarms
  OSL-SENTINEL         39 alarms
```

Fewer alarms than incidents is expected: incidents already closed in the source are not imported
(*Import incidents already closed in the source* is off), and malformed records go to quarantine.

`load` and `reset` are recorded in the platform audit log (`simulator.loaded`, `simulator.reset`); `clear` and
`switch` in the tenant's (`simulator.cleared`, for `switch` with the new scenario).

Use `clear` after an upgrade that changes the simulated data: alarms imported before it can disagree with the logs,
which are always generated by the version that runs.

### Report

`sim report` answers two questions on `mssp-enterprise` and `mssp-enterprise-siems`, where the truth of every alarm is known:

- **Grouping:** for each attack with at least two alarms, whether they are all in one case or split, and which cases hold
  alarms of different activities. It can be read as soon as the alarms are imported and grouped.
- **Verdicts:** for each investigated alarm, whether the outcome it would end with, if the verdicts were approved, is the
  right one, and what decides it when it is not. Alarms not investigated are counted apart. An alarm that is no attack is
  right with any legitimate outcome; for false positives and benign activities, the report also says how many have exactly
  theirs, since a rule to correct closed as *authorized* is not corrected.

With sources of more than one SIEM, a table compares them: attacks whose alarms are together, verdicts right, wrong and
undecided, alarms without a verdict, average minutes of an investigation, and queries refused (by Nexum or by the source) out
of those asked. Investigate about as many alarms on each SIEM, with the same model, before drawing a conclusion: the alarms
are of the same kinds, not the same ones.

### Evaluation

Sixteen alarms whose truth is known (`simulator/evaluation.py`), to measure the verdicts instead of judging them one at a
time, half attacks and half legitimate activities, each with its own account and host, and logs that decide it. Ten are
plain; six are harder: legitimate activities that look like an attack (an administrator's VPN from abroad with another
suspicious alarm on the account, a weekly job that stops the audit, a company program that is not signed) and attacks
that look ordinary (MFA accepted after six refusals, a few failures and then in, a scan of a few ports). No document
explains them. The other alarm of an account or a host is imported and not judged.

| Command | What it does |
| --- | --- |
| `python -m app.cli eval start` | Adds to the simulated tenant the organization *Officine Adriatiche &lt;moment&gt;*, imports its alarms and asks for the investigations of those to judge, with the tenant's model and settings. The running scenario is not touched |
| `python -m app.cli eval report` | The latest evaluation: for each alarm the expected answer, the verdict, the confidence, the questions answered and the time; for one that is wrong or undecided, what in the logs decides |
| `python -m app.cli eval remove` | Deletes the organizations of the evaluations with their data |

An attack is *right* with *true positive, malicious*; a legitimate activity with *true positive, authorized*, *benign* or
*false positive*. The organization has no knowledge base and no integration: what is measured is the model on the logs.
Only the first investigation of an alarm counts. Models vary from one run to the next: compare two versions on the same
model, and more than once. The logs are there for two weeks.

### Evaluation of the cases

The sixteen alarms are judged one at a time. Six cases (`simulator/evaluation_groups.py`, twenty alarms of the
organization *Cantieri Ortona*) measure what a case adds: what its one verdict keeps together and what it leaves out.

| Case | What it is |
| --- | --- |
| `one-attack` | One stolen account in four alarms: all of the same attack |
| `attack-and-routine` | On one server, a macro and the scan of its program; a backup with an old password and a program installed everywhere have nothing to do with them |
| `maintenance` | One scheduled job in three alarms: no attack |
| `one-hand-three-accounts` | Three accounts used from one workstation: one attack |
| `routine-then-attack` | The first alarm is the user's VPN, the second a real attack: the verdict of the first must not close the second |
| `failed-then-stolen` | The first alarm is a brute force that never succeeds; then a stolen account switches the audit off on the same server. The verdict is about the stolen account; the brute force ends on its own |

`eval start --cases` imports the alarms, puts them into cases as at every arrival and asks for the investigation of each
case; `eval report --cases` compares. What counts is how each alarm would end if the verdict were approved: with the
case's outcome when it is linked, with its own when it is left out. A case is right when every alarm ends as what it is and
the alarms of its attack stay together, without those of another attack. The last line names the attacks that would be closed as legitimate: there must be none.
`eval remove` deletes these organizations too.

`python -m app.cli stop-analyses` stops every investigation queued or running, of every tenant; the verdicts given stay.

## Scenarios

| Scenario | Content | Use |
| --- | --- | --- |
| `mssp-demo` | Banca Orizzonte, Ospedale San Luca, Energia Nord, each with its Sentinel workspace; about 60 incidents a day in total; 48 hours of history at load | Daily use, demos, trying the interface |
| `mssp-multi` | Banca Orizzonte on Microsoft Sentinel, Ospedale San Luca on Splunk Enterprise Security, Energia Nord on Google SecOps; about 55 incidents a day; 48 hours of history | Trying the investigation and the updates on different SIEMs |
| `mssp-enterprise` | The three organizations of `mssp-demo` as companies of about 45 people, on Sentinel; the truth of every alarm is known | Judging the grouping and the verdicts |
| `mssp-enterprise-siems` | Six such companies, two each on Sentinel, Splunk ES and Google SecOps | Comparing the investigations on the three SIEMs |
| `load` | Five organizations, about 5,000 incidents a day, 72 hours of history (about 15,000 alarms at load); no faults | Trying the ingestion of many alarms; the load test has its own data ([loadtest/](../loadtest/README.md)) |

What `mssp-demo` contains:

- **Alarm kinds:** impossible travel, sign-in from anonymous IP, encoded PowerShell, brute force, mailbox
  forwarding to an external domain, unsigned binary from `%TEMP%`, DNS beaconing, local admin account
  created, mass download from SharePoint, ransomware behaviour, audit policy changed, internal port scan.
  Each with its organization's users, hosts and networks, MITRE tactics and techniques, products and entities
  (account, IP, host, file hash, URL, process, domain).
- **Life in the source:** about half the incidents move to *Active* minutes after creation; some are
  raised to High; some are closed by the organization's team as false or benign positive after hours. Nexum
  records each change in the alarm journal, without touching the analyst's state or owner.
- **Faults:**
  - OSL-SENTINEL answers *429 Too Many Requests* with `Retry-After` for 4 minutes every 6 hours;
  - ENN-SENTINEL is unavailable (*503*) for 15 minutes every 12 hours: retries, then *Degraded*/*Failing*,
    the circuit breaker and the recovery are visible in the connector;
  - BO-SENTINEL sends one malformed record every 45 incidents: it lands in the connector's
    **Quarantine** tab while the rest of the run goes on.

  Fault windows start one period after the scenario starts, never in the first hours.

### mssp-enterprise

The same three organizations and sources as companies at work, about 45 people each, every person with their own
computer. In `mssp-demo` the alarms are drawn at random on a few accounts that share addresses, domains and programs, so
unrelated ones end up tied to each other. Here each alarm is a step of an activity written from beginning to end, with
its own people, hosts and indicators, and its traces in the logs:

- **Attacks**, one every 40 hours per organization, four kinds each: a phishing message that ends with the mailbox
  forwarded, a password spray, repeated MFA requests, an employee who leaves with the files, ransomware, a supplier's
  account, an exposed server, a USB drive.
- **Legitimate activities**, 5 to 7 a day per organization: a VPN exit abroad, the scheduled vulnerability scan, server
  maintenance, a software rollout, a new computer, a mailbox forwarded for the holidays, an old saved password…
- **Rules that are wrong** (false positives) and **everyday activities** (benign), 1 to 3 a day per organization
  (`simulator/enterprise/everyday.py`). Of a false positive, the logs show that what the alarm says did not happen: the
  office's address placed abroad for everybody, a known program called new, files moved and counted as downloads, photos
  renamed and taken for ransomware, an account removed and read as added. Of a benign one, the days before show as much: a
  daily download, an evening session from home, a news program, the daily delivery to customers. Their incidents are
  numbered from 5001.
- **Everyday work** of everybody in the logs (sign-ins, programs, files, mail, network), to compare an alarm with.
- At load: 6 days of history, about 180 alarms, 9 to 12 attacks. Nobody is in two activities in the same days. No faults.

What really happened is in the simulator (`GET /_sim/truth`), never in the alarms or the logs: `sim report` reads it.

To go from `mssp-demo` to it, keeping every setting:

```sh
docker compose exec api python -m app.cli sim switch mssp-enterprise
```

### mssp-enterprise-siems

As `mssp-enterprise`, with six companies on three SIEMs, two each. Which company is on which was drawn by lot:

| SIEM | Companies |
| --- | --- |
| Microsoft Sentinel | Ospedale San Luca, Utensileria Tirino |
| Splunk Enterprise Security | Energia Nord, Trasporti Maielletta |
| Google SecOps | Banca Orizzonte, Cantine Alto Vomano |

The two companies of a SIEM have the eight kinds of attack between them, so every SIEM has the same ones, and as many
legitimate activities a day. At load: 6 days of history, over 250 alarms. To go to it from `mssp-demo` or `mssp-enterprise`:

```sh
docker compose exec api python -m app.cli sim switch mssp-enterprise-siems
```

## Turn the simulation off

Three levels, from the lightest:

1. **Remove the simulated data** (the simulator keeps running, ready for a new `load`):

   ```sh
   docker compose exec api python -m app.cli sim reset
   ```

2. **Stop the simulator:**

   ```sh
   docker compose --profile sim stop simulator
   docker compose --profile sim rm -f simulator
   ```

   A plain `docker compose up -d` never starts it: it runs only with `--profile sim`.

3. **Disable the feature:** set `NEXUM_SIMULATOR_ENABLED=false` in `.env` (or remove the line: false is
   the default), then:

   ```sh
   docker compose up -d api worker scheduler
   ```

   With the setting off: `sim` commands refuse to run; a simulated connector left behind never runs (its
   runs fail with *simulated connector, the source simulator is off* and it shows as *Failing*), and it
   never falls back to the vendor's API.

Order to switch everything off: 1, then 2, then 3.

To remove the simulator's own state as well (the running scenario and its start time):

```sh
docker volume rm nexum_simdata
```

(the volume name is `<project>_simdata`; `docker volume ls | grep simdata` shows it).

## Write a scenario

Scenarios are YAML files in `simulator/scenarios/`; the file name is the scenario name. After adding or
changing one, rebuild and recreate the simulator (`docker compose --profile sim up -d --build simulator`).

```yaml
name: my-scenario                 # same as the file name
description: One line shown by `sim list`
seed: 42                          # change it to get different data
backlog_hours: 24                 # history present at load (0–720)

organizations:
  - code: ACME                    # organization code in Nexum (2–12 letters/digits)
    name: Acme Industries
    domain: acme.example          # used for user principal names
    network: 10.50.0.0/16         # internal addresses
    users: [j.smith, a.jones, adm.smith]
    hosts: [ACME-WS-01, ACME-DC01, ACME-FS01]
    sources:
      - name: ACME-SENTINEL       # connector name in Nexum; unique in the scenario
        type: sentinel            # emulated types: sentinel, splunk, secops
        incidents_per_day: 30     # average; the daily count varies by ±25 %
        templates: all            # or a list, e.g. [impossible_travel, brute_force]

faults:                           # optional
  - source: ACME-SENTINEL
    kind: rate_limited            # rate_limited (429), server_error (500), unavailable (503), auth_failed (401)
    every_hours: 4
    minutes: 5
  - source: ACME-SENTINEL
    kind: malformed               # one malformed record every N incidents
    every_incidents: 30
```

Template names: `impossible_travel`, `anonymous_ip`, `encoded_powershell`, `brute_force`,
`mailbox_forwarding`, `unsigned_binary`, `dns_beaconing`, `admin_account_created`, `mass_download`,
`ransomware_behavior`, `audit_policy_change`, `port_scan` (defined in `simulator/templates.py`).

With `activities: written` the alarms are activities of a company (`simulator/enterprise/`) instead of templates drawn at
random: `incidents_per_day` counts the legitimate activities, `templates` and `hosts` are not used, and each organization
has, instead of `users`, the fields `people` (how many), `departments`, `servers` (`files`, `domain`, `backup`, `scanner`,
`management`, `exposed`, `critical`), `supplier` (account), `city`, `office_ip` and `attacks` (kinds, in turn). Example:
`simulator/scenarios/mssp-enterprise.yaml`.

A scenario with an error (unknown template, fault on an unknown source, missing field) is refused by
`sim list` and `sim load` with the reason.

## Safety

- **Off by default.** `NEXUM_SIMULATOR_ENABLED` is false unless you set it; the `simulator` container
  starts only with `--profile sim`.
- **No redirection of real connectors.** Only connectors created by `sim load` are simulated; the flag
  cannot be set or changed through the API or the interface. A real connector always calls its vendor's
  official endpoints.
- **A simulated connector never reaches a vendor.** With the setting off it does not run at all.
- **Isolation.** Simulated data lives in its own tenant: users of other tenants never see it, as for
  any tenant. `sim reset` deletes only tenants marked as simulated.
- **No secrets.** The simulated connectors carry placeholder settings; the simulator accepts any client
  ID and secret.
- **Network.** The simulator is on the internal `default` network, publishes no port and makes no
  outbound call.
- The demo accounts have no second factor: acceptable for a simulated tenant on a test installation,
  another reason never to enable the simulator in production.

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `The source simulator is off` | `NEXUM_SIMULATOR_ENABLED=true` missing in `.env`, or `api`/`worker` not recreated after setting it: `docker compose up -d api worker scheduler` |
| `The simulator … cannot be reached` | The simulator is not running: `docker compose --profile sim up -d simulator`; check `docker compose --profile sim ps` |
| `A simulated tenant already exists` / `already running` | A simulation is loaded: `sim reset` first |
| No alarms after a few minutes | `sim status`: incidents in the source but 0 alarms → look at the connector's **Runs** and **Errors** tabs, and `docker compose logs worker` |
| Connector *Failing* with *simulated connector, the source simulator is off* | The setting was turned off with simulated connectors still present: `sim reset` (with the setting on), or leave them, they never run |
| Connector *Degraded* for a few minutes | Expected in `mssp-demo`: a fault window, or a record in quarantine |

## Query emulation

For the investigation (DESIGN.md, *Direction*), the Sentinel emulation answers the Log Analytics query API: `POST /sentinel/loganalytics/v1/workspaces/{workspace}/query` with `{"query", "timespan"}` (the workspace is the source key, e.g. `bo-sentinel`).

- **Tables** (`simulator/logs.py`), the last 14 days, consistent with the incidents: `SigninLogs`, `DeviceProcessEvents`, `DeviceFileEvents`, `DeviceLogonEvents`, `OfficeActivity`, `SecurityAlert`, `CommonSecurityLog` (firewall), `DnsEvents` and `AuditLogs` (changes in the directory). Normal background activity, plus the traces of each incident's template (unusual sign-ins, failed logons, suspicious command lines, renamed files, mailbox rules, the scanned ports, the beacon's queries). Each host has one internal address, the same in every alarm and table. A port scan can be decided (`simulator/network_logs.py`): half are authorized, the scheduled assessment (`nessusd.exe`, `svc_vulnscan`, the same time on the two days before), the others are run once by the user from a temporary folder, with ports 445 and 3389 reached. So can a suspicious sign-in (`simulator/identity_logs.py`): half of the impossible travels are the user's VPN and registered device, from the same address on the days before; the others, and every sign-in from an anonymising network, are attacks: unregistered device, then mail read, a forwarding rule and a new MFA method. What really happened is in `simulator/truth.py`, to compare a verdict with.
- **KQL** (`simulator/kql/`: `lexer`, `values`, `operators`, `functions`, `parser`, `aggregates`, `tabular`): a table, then:
  - `where` (also `filter`): `==` `!=` `<>` `<` `<=` `>` `>=`, `=~` `!~`, `has` (whole term), `contains`, `startswith`, `endswith`, `hasprefix`, `hassuffix`, each with `_cs` and `!` forms; `in` / `!in` (case-sensitive), `in~` / `!in~`, `has_any`, `has_all`; `between (a .. b)` / `!between` (`b` may be a timespan); `matches regex`; `and` binds tighter than `or`, parentheses, arithmetic (`+ - * / %` on numbers, datetimes, timespans).
  - Literals: strings (also `@"verbatim"`), numbers, `true`/`false`/`null`, `datetime(2026-12-16T23:15:00Z)`, `datetime(2026-12-16)`, `datetime("…")` and bare ISO datetimes (`2026-12-16T23:15:00`); a datetime without zone is UTC. Timespans `100ms`, `10s`, `30m`, `30min`, `1h`, `7d` (and the long unit names); `dynamic([…])`.
  - Functions: `ago`, `now`, `todatetime`, `startofday`, `bin`/`floor`, `tostring`, `toint`/`tolong`, `todouble`/`toreal`, `tobool`, `tolower`, `toupper`, `strlen`, `strcat`, `substring`, `split`, `extract`, `trim`, `isempty`, `isnotempty`, `isnull`, `isnotnull`, `not`, `iff`/`iif`, `coalesce`, `abs`, `round`, `parse_json`/`todynamic`, `array_length`.
  - Dotted names (`LocationDetails.city`, also `LocationDetails["city"]`) read inside a dynamic column; null when the key is missing.
  - Typed comparison: a number against a string that parses as a number compares as numbers (`ResultType != 0` excludes `"0"`); a datetime against a string compares as datetimes.
  - `project` (renames `IP = IPAddress`, expressions; unnamed expressions are `Column1`, …), `project-away`, `project-rename`, `extend`, `summarize` with `count()`, `countif()`, `dcount()`, `dcountif()`, `make_set()`, `make_list()`, `min()`, `max()`, `sum()`, `avg()`, `take_any()`, `arg_max(x, * | cols)`, `arg_min(…)`, several aggregations with optional names (`n = count()`), `by` several keys including `bin(TimeGenerated, 1h)`; `top N by x [asc|desc]`, `count`, `distinct a, b`, `sort by`/`order by a desc, b asc` (descending by default, `nulls first|last`), `take`/`limit`.
  - `//` comments are ignored; a `|` inside a string is text.
  - **Errors** (all 400 `BadArgumentError`, message prefixed `Simulated KQL subset:`; never a 500): a name that is not a column at that point of the query → `Failed to resolve scalar expression named 'X'` (in `where`, `project`, `extend`, `summarize`, `sort`, `top`, also after a `project` dropped the column); `let`, `union`, `join`, `search`, `lookup`, `mv-expand`, `parse`, `make-series`, `evaluate` and any other operator → `operator not supported by the simulator: <op>`; an unknown function → `function not supported by the simulator: <name>()`; a table not in the workspace → `table not found`; control commands (`.show …`) are refused. Not a validator of real KQL.
- Every table of the schema exists in the query API, the one without data (`Syslog`) empty: a query on it answers no rows, and its columns are known.
- **Schema:** `GET /sentinel/loganalytics/v1/workspaces/{workspace}/metadata` lists the tables and columns (`simulator/logs.py`, `SCHEMAS`), including the one without data (`Syslog`); the `Usage` table has one row per table and day with data.
- Same authentication and fault windows as the incident API.

## Splunk Enterprise Security emulation

`simulator/splunk.py`, under `/splunk/api/services`. The simulated connector's **token is the source key** (e.g. `osl-splunk`): it selects the scenario source, as the workspace name does for Sentinel.

- `GET …/authentication/current-context` (the connection test), `GET …/data/indexes`.
- `POST …/search/jobs` with `exec_mode=oneshot`, `output_mode=json`, `earliest_time`/`latest_time`, `count`, `offset`: the `notable` macro (the source's incidents as notables: `event_id`, `rule_title`, `urgency`, `status`/`status_label`/`status_end`, `review_time`, MITRE annotations, entity fields), `| inputlookup incident_review_lookup` (comments and closings written by Nexum), `| tstats count where index=* by index`, and a **subset of SPL** (`simulator/spl/`), times in UTC:
  - Search: `index=…` (also `IN`), `field=value` with `*` and without case, `!=`, `<` `<=` `>` `>=`, `field IN (…)`, words, `NOT`, `AND`, `OR` (before `AND`, as in Splunk), parentheses.
  - Events: `search`, `where`, `eval`, `fieldformat`, `rex` (also `mode=sed`), `regex`, `bin`/`bucket`, `table`, `fields` (`+`/`-`), `rename`, `dedup`, `sort`, `head`, `tail`, `reverse`, `uniq`, `fillnull`, `filldown`, `makemv`, `mvexpand`, `mvcombine`, `nomv`, `convert`, `fieldsummary`.
  - Statistics: `stats`, `eventstats`, `streamstats`, `chart`, `timechart`, `top`, `rare`, `transaction` (without `startswith`/`endswith`), with `count`, `dc`, `values`, `list`, `min`, `max`, `sum`, `avg`, `range`, `median`, `mode`, `stdev`, `var`, `first`, `last`, `earliest`, `latest`, `earliest_time`, `latest_time`, percentiles, `count(eval(…))`, `values(*) as *`.
  - Functions of `eval` and `where`: `simulator/spl/functions.py` (`if`, `case`, `coalesce`, `match`, `like`, `replace`, `cidrmatch`, `strftime`, `relative_time`, `split`, the `mv…` ones, …).
  - Anything else (`iplocation`, `join`, `lookup`, `appendpipe`, …) is a 400 that names the command.
- **Indexes:** the log tables of `simulator/logs.py` as `azure_signin`, `edr_process`, `edr_file`, `edr_logon`, `o365`, `alerts`, `network`, `dns`, `azure_audit` (same fields, `_time`), plus `linux` (exists, no data) and `notable`.
- `POST …/notable_update` (`ruleUIDs`, `comment`, `status`): kept in the writes as for Sentinel; status 5 closes the notable.
- Same fault windows (429, 500, 503, 401); a malformed notable has no `urgency`.

## Google Security Operations emulation

`simulator/secops.py`. The token endpoint (`POST /secops/oauth`) accepts any signed JWT assertion; the Chronicle API is under `/secops/api/v1/projects/{project}/locations/{region}/instances/{customer_id}`, where the **customer ID is the source key** (e.g. `enn-secops`).

- `GET …/cases` (newest created first, `pageSize`, `pageToken`), `GET …/cases/{id}`, `GET …/cases/{id}/caseAlerts/-/involvedEntities`, `GET`/`POST …/cases/{id}/caseComments`, `POST …/cases:executeBulkClose`.
- `GET …:udmSearch` (`query`, `timeRange.startTime`, `timeRange.endTime`, `limit`): the log tables of `simulator/logs.py` as UDM events (`simulator/udm_events.py`: `USER_LOGIN`, `PROCESS_LAUNCH`, `FILE_CREATION`, `FILE_MODIFICATION`, `FILE_MOVE`, `FILE_DELETION`, `EMAIL_UNCATEGORIZED`, `USER_RESOURCE_ACCESS`, `NETWORK_CONNECTION`, `NETWORK_DNS`, `USER_UNCATEGORIZED`, `GENERIC_EVENT` for the alerts) and a **subset of UDM search** (`simulator/udm.py`): `field = "value"`, `!=`, `/regex/` (both also `nocase`), numbers and comparisons, `IN (…)`, `any`/`all`, `AND` (also left out), `OR`, `NOT`, parentheses; the grouped fields `ip`, `hostname`, `user`, `email`, `domain`, `hash`, `file_path`; `re.regex`, `net.ip_in_range_cidr`, `strings.to_lower`/`to_upper`/`contains`/`starts_with`/`ends_with`. Fields in snake_case as in the real search.
- Same fault windows; a malformed case has no `priority`. A simulated SecOps connector gets a throw-away service account key, created when the scenario is loaded.

## Writes (approved updates)

The Sentinel emulation accepts the updates Nexum sends: `PUT …/incidents/{name}/comments/{id}` (created or replaced under the client's id), `GET`/`PUT …/incidents/{name}` (labels; the etag must match, 412 otherwise; title, severity and status required), `GET …/incidents/{name}/comments`. Writes are kept apart from the generated incidents (`simulator/writes.py`, `writes.json` next to the state file), applied on read (labels, `lastModifiedTimeUtc`, etag), kept across restarts and cleared when the scenario stops.

## For developers

- Code: `simulator/` (engine, templates, vendor emulations, control API on `/_sim/*`), Nexum side in
  `backend/app/sim/` and `python -m app.cli sim`.
- A connector plugin declares the base URLs it calls (`ConnectorType.endpoints`, e.g. Sentinel
  `("login", "management")`); for a simulated connector the factory replaces them with
  `<NEXUM_SIMULATOR_URL>/<type>/<name>`. The plugin code is the same for real and simulated sources.
- It also declares the setting that names the scenario source (`ConnectorType.simulator_key`: Sentinel
  `workspace_name`, Splunk `token`, SecOps `customer_id`); `sim load` sets it to the source key and fills the
  other required settings with placeholders, or with the values of `ConnectorType.simulator_placeholders` when a
  plain placeholder will not do (SecOps: a service account key the plugin can sign with).
- **Every new connector comes with its emulation** in `simulator/<type>.py`, registered in
  `simulator/app.py`, and its type added to `engine.SOURCE_TYPES`.
- Tests: `backend/tests/test_simulator.py` runs the real connector against the simulator in process
  (determinism, faults, ingestion, the guard when the setting is off, load and reset). CI also starts the
  `simulator` container, loads `mssp-demo`, waits for alarms and resets.
