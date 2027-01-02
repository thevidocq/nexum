# Changelog

All notable changes to this project are documented here. Every commit updates this file so that work can be resumed from any session.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions follow [SemVer](https://semver.org/).

## [Unreleased]

### Added
- **False positives and benign alarms in the simulation:** nine new activities in `mssp-enterprise` and `mssp-enterprise-siems`, 1 to 3 alarms a day per organization. In five the rule is wrong and the logs show it (the office's address placed abroad, a known program called new, files moved counted as downloads, photos renamed taken for ransomware, an account removed read as added); in four it is what the person does every day. The simulation had attacks and authorized activities only, so these two outcomes were never tried. `sim report` says how many of them have exactly their outcome. The other alarms of a running simulation stay as they are.
- **Simulated companies on three SIEMs:** scenario `mssp-enterprise-siems`, six companies with known truth, two each on Microsoft Sentinel, Splunk Enterprise Security and Google SecOps, drawn by lot; every SIEM has the same eight kinds of attack. `sim report` compares the SIEMs: grouping, verdicts, minutes, queries refused. `sim switch` now goes to a scenario with other sources too: it replaces the connectors, creates the missing organizations and keeps users, models and settings.
- **Simulator, query languages of Splunk and Google:** the SPL emulator, now a package (`simulator/spl/`), answers what an investigation writes: `OR` and parentheses, `eval`, `rex`, `timechart`, `bin`, `transaction`, `top` and all the usual statistics, where it knew only `stats count`. UDM search has `IN`, grouped fields, `any`/`all`, regex, network and string functions. The Google events say all that the logs say: a file created, renamed or deleted was always *modified*, and a mail rule had no readable details.
- **Add to a case:** in *More*, on the page of an open alarm that is in no case. It lists the cases of the organization, first those with something in common and what it is, with a search. A closed case is reopened first, and the dialog says with which alarms. An alarm taken out of a case by its verdict could not go back into it. The API refuses to add to a closed case without `reopen`: it used to leave it open with its decided alarms closed.
- **Time zone and time format of a user:** *Account › Interface*, for that user on every browser: the time zone (*Automatic*, the device's, by default) and 24 hours (default) or AM/PM. They apply to every date and time of Nexum and to the date filters, whose days were always those of the browser. Migration 0057; new dependency `tzdata`.
- **Realistic simulated data:** scenario `mssp-enterprise`, the three organizations of `mssp-demo` as companies of about 45 people, where every alarm belongs to an activity written from beginning to end: 8 kinds of attack and 13 legitimate or harmless activities, with the everyday work of everybody in the logs. In `mssp-demo` the alarms share a few accounts, domains and programs, and unrelated ones end up in the same case.
- **`sim switch <scenario>`:** changes the simulated data and keeps tenant, organizations, users, connectors, models and settings. **`sim report`:** compares the grouping and the verdicts with what really happened (`docs/SIMULATOR.md`).
- **Relations of a case:** *Show relations*, in the overview of a case, opens a graph of its alarms with the accounts, hosts and indicators that tie them and the linked cases. A click on a linked case opens it into its alarms, tied to what they have in common, and the graph is arranged again. The items can be moved. Under the graph, what is selected: an alarm or a case with its summary and verdict; an entity with its alarms; an indicator with the reputation the investigations found too, with a new check on request.
- **Relations of an alarm:** *Show relations*, in the overview of an alarm, opens the graph of its case with the alarm selected. For an alarm outside a case, it opens a graph of its entities, each with the number of other alarms of the organization it is in over the last 30 days: a click on an entity brings them out.
- **Proven links:** an alarm is correlated with the attack only when a step of the investigation shows the tie, as already for the evidence. The code checks that the step exists and holds data, the checker model whether it shows the tie; the agent can correct it once. Without proof the alarm stays *To assess*, open, for the analyst (new guardrail *Proven links*, on by default). The page shows the steps beside each correlated alarm. Prompts changed: *propose_verdict*, *report_check*, *verdict_check*.
- **Compared with the previous analysis:** a case analysed again shows the alarms added and removed, with the reason, and any change of main threat, outcome and severity.

### Changed
- **A shared address is not a tie:** an address many accounts of the organization work from (an office, a VPN, a proxy) no longer ties two alarms of different accounts: the agent looks for something else in common, and the verdict check reports a link that rests on it alone. Alarms of unrelated people ended up in an attack because they worked in the same office. Prompts changed: *propose_verdict*, *verdict_check*, *report_check*.
- **The same ordinary activity is not a campaign:** several people who do the same thing in the same days, each with their own account and device (new computers handed out, for instance), follow a procedure of the organization: it takes something more to call it an attack or to link their alarms.
- **Data taken by the person themselves:** the guidance on exfiltration also checks for a resignation, the end of a contract or a change of role in the days before, and for files of areas the person does not work on; the usual device and MFA do not make it legitimate.
- **A legitimate cause before a malicious outcome:** the agent searches the accounts, hosts and resources involved on both sides, what they did and what was done to them, and whether a change made shortly before explains the activity. The verdict check asks for it when no step looked for it. The guidance of every category has, beside the signs of an attack, their normal explanation.
- **Questions that can be answered:** the classification is told which integrations are connected, and no longer asks for a reputation or a device's state that nothing can give. Its questions look both ways: for the attack and for a legitimate cause.
- **Confirmed or probable:** the comment calls an attack confirmed only when the logs leave no other reasonable explanation.
- **General prompts:** the examples taken from past investigations are gone; a test refuses addresses, accounts, hosts and case numbers in the original texts. A tenant with its own version of a prompt keeps it until it restores the original.
- **Dates always in full:** day, month, year and time to the second everywhere. The lists of a case, the graph of the relations, the steps of an investigation, the attack graph and the system status showed only the day and the minute, or the time alone. In the lists of a case the date is now under the title, not in a column beside it.
- **One number for the investigations in parallel:** *Platform › AI analysis › Investigations in parallel* is the only one. The worker had its own limit in `.env` (`NEXUM_WORKER_AI_CONCURRENCY`, default 8), and the lower of the two won: a setting above it did nothing, and nothing said so. Now the worker follows the setting within 10 seconds, without a restart. The variable is no longer read: it can be removed from `.env`.
- **Relations in columns:** the graph of a case and of an alarm was arranged by forces and its places meant nothing. Now the alarms are on the left in time order, with the case where it was created, what ties them beside, the linked cases (or the other alarms) on the right; on a phone under the alarms. An entity common to several alarms is larger and says how many; what is selected stays lit with its ties and the rest fades. Under the graph there is always something: with no selection, the summary of the case or of the alarm. *Reset view*, beside the zoom, puts back places, zoom, selection and the linked cases opened (it replaces *Tidy up*). `d3-force` is no longer used.
- **Show analysis:** the search for related alarms is called *Correlation* in the map and in the timeline too, as in the table of the screening.
- **Overview of a case:** the list of the alarms, now *Findings*, has the line of the case too, where it was created, as in *Show analysis*, which it opens. The list stays also while a verdict waits for its approval.
- **One analysis only for identical alarms:** the alarms of a case shared one analysis when they had the same rule, or even only a MITRE tactic in common, on the same account or host: a mass download and an upload outside were looked at once. Now only the same rule with the same entities, all of them; any other alarm has its own analysis, in parallel, before that of the case. Cases of similar alarms use more tokens.
- **Maximum reply length, automatic value:** up to 64,000 tokens, from 32,000. A model that reasons at length reached the limit during the verdict check, which was then repeated with less reasoning. Still a quarter of the context window: nothing changes for a window of 128,000 tokens or less, nor for a model with its own value.
- **Authorized activity or benign:** the two definitions given to the agent overlapped, and two identical alarms of one case (a new company laptop synchronizing its files) got one each. Now what counts is whether the activity is usual for the account or host: out of the ordinary with a legitimate cause, or organized work, is *authorized*; the same as the days before is *benign*. Automatic approval covers only *benign*, so more verdicts wait for an analyst. The help follows the same rule. A tenant with its own text of the prompt *Verdict proposal* keeps it until it restores the default.
- **The start of an attack:** the investigation goes back in time until it finds when the attack began, window after window, and gives its totals over the whole attack; it used to stop at the day around the alarm. The verdict check asks for it when it is missing. More queries and tokens for an attack that lasts days. A tenant with its own text of the prompt *Investigation agent* keeps it until *Restore original*.
- **Show analysis of a case:** every alarm has its own line, also one assessed together with another (it was named only on the other's line), and the alarm node of the map says how many they are.
- **Verdict:** the model that wrote the analysis is shown above the details, without opening them.

### Fixed
- **A verdict left unfinished:** a verdict sent back for a correction could come back as a note on work in progress (*I still have to check…*) and took the place of the complete one before it. The checker model now says whether a verdict is final: one that is not is asked for once more, and if it is still unfinished the earlier one stands, for an analyst to decide. New guardrail *Unfinished verdict*, on by default; it needs the checker model. Prompts changed: *propose_verdict*, *report_check*, *verdict_check*; a tenant with its own text keeps it until *Restore original*.
- **Google SecOps, field names:** the schema and the results showed the fields as the API answers them (`emailAddresses`), a form that a search does not read: the agent's queries were refused. They now have the names of a search (`email_addresses`). Read the schema of each Google source again after the upgrade, or wait for the daily read.
- **First queries refused on Splunk:** the agent used an index as a Sentinel table (`network | …` instead of `index=network …`), because nothing told it how a query begins. Each connector now gives an example of a query of its source, in the text of the tool *query_source*. A tenant with its own text of that prompt keeps it until *Restore original*.
- A test of the simulated Google events still called the code they were moved from.
- A test of the simulated Google events passed only in the evening: what the simulation holds depends on the hour. It now has a fixed one.
- **Google SecOps, rare events refused:** the event types of a source were those of the last day, so a search on one that is rare, such as a mail rule (`EMAIL_UNCATEGORIZED`), was refused as *not in this source*. They are now those of the last 30 days. In Splunk, an index without events in the last day had no fields in the schema.
- **Duration of the investigation of a case:** it left out the analyses of its alarms (13 minutes for an investigation of 26). It now starts from the first of them, in the verdict and in the *Investigation* tab. The *Timeline* says beside each verdict how long it took.
- **The same alarm on another host was hidden as a duplicate:** one entity in common was enough, so the same detection on two hosts of one account (within 24 hours) was one series: only the first was analysed and its approval closed the other unseen. Now only an identical alarm is a duplicate: the same rule (the title, for Sentinel) and all the same entities. An occurrence to which the source adds an entity leaves its series. Migration 0056 separates the open occurrences that are not identical; they are grouped as new alarms.
- **One analysis for identical alarms** did not work for Sentinel, which gives no rule name: each of them was analysed. Duplicates and analyses of a case now follow one rule. An alarm under a guardrail rule *Do not treat as a duplicate* always has its own analysis.
- **Show analysis of a case of identical alarms:** they have one investigation, that of the case; the list of alarms said *In progress* without the sign of a work going on and *Not analysed*. Each now says *Included in the analysis of the case* and, once over, with which alarm it was assessed. Its line shows that analysis in the page, as for the other alarms. The same in the overview of the case.
- **Cases with the grouping off:** with *Group alarms on arrival* (or the recognition of duplicates) turned off, the investigation of a case made by hand assessed only one of its alarms, and never started on its own even with *Automatic analysis* on. The setting now decides only how cases are filled: a case is always investigated with all its alarms.
- **A model that stops answering:** a silence of two minutes ended the turn at once, and a verdict being revised stayed the earlier one, without the searches made after it and without saying so. Now a silence, a dropped connection and a server error are all asked again, up to 4 attempts with longer waits, each silence allowed to last longer (2, 4, 5 minutes). When every attempt fails during a revision, the earlier verdict says that it is the earlier one and which steps it does not consider, and it always requires an analyst.
- **Compared with the previous analysis:** it said that the correlated alarms had not changed when one of another case was no longer linked.

## [0.9.0] – 2026-12-31

Release note: `docs/releases/v0.9.0.md`.

### Added
- **Nothing is closed unseen:** an approval could close alarms that no investigation had been about, without saying so: those the agent links with its verdict, those over the limit of analyses of a case, those whose analysis failed. The same for an alarm whose own analysis has another outcome than the case's. A window now names them before, and offers to analyse the case again; the server refuses an approval that was not told of them; the audit record names them.
- **Automatic approval** never approves a case with such alarms: it waits for an analyst (new guardrail *Case alarms analysed*, on by default).
- **Closing by hand**, one or many alarms or cases: the window names those not analysed.

### Fixed
- **Overview of a case:** an alarm assessed with another one says so (*Assessed with #1581*) also once the investigation is over; it read *Not analysed*.

Speed with many alarms and many analysts.

### Added
- **Load test** (`loadtest/`): twenty analysts on 100,000 alarms, with the results before and after this change.

### Changed
- **Counts of the alarms and of the cases:** they no longer look at the investigations of every closed alarm; those of the cases are one query instead of eight. Pages that show the same counts ask for them once.
- **Search** of alarms and cases uses indexes (migration 0055, which adds the PostgreSQL extension `pg_trgm`).
- The search of the cases finds an alarm by its identifier and by the reference of one of its occurrences too.
- **Related alarms** use the indexed form of the values: `CORP\ada` and `ada` are the same account.
- **Case list, queue and alarm lists** no longer read what they do not show (original events, whole alarms). The total of the queue comes with its first page only.
- ***Show analysis*** of a running investigation reads that investigation only.
- **System status** reads the settings of all the organizations at once.

### Fixed
- Requests that held every connection and asked for a second one for the settings, the providers or the place in the queue could stop each other until the time limit.
- An alarm assessed with another one was shown as not analysed after the investigation of its case was stopped.

Reopening a case, and what its pages say of its alarms.

### Changed
- **Reopen on a closed case** opens again all the alarms closed with its outcome. It opened only the one its verdict was about: the others stayed closed, without saying so, and a new investigation of the case did not look at them. Those closed with another outcome stay closed and are named in the confirmation.
- **Show analysis of a case** lists every alarm of the case, those with no analysis of their own too, with why.
- **Alarms of an open case:** those closed are marked *Closed* on their line.
- **Phases of a case:** the first one is *Classification* again while its alarms are analysed.

Installation, upgrade and backup.

### Added
- **`backup.sh` and `restore.sh`:** database and `.env` with checksums, encryption on request, the last 7 kept; restored on the same server or on a new one. The build in GitHub tries it at every change, losing every volume first.
- **`upgrade.sh`:** backup, build, stop, migrations, start, check; it refuses while investigations are running. `restore.sh --with-version` goes back; `--trial` tries a backup elsewhere without touching the sources.
- `NEXUM_WORKERS`: number of worker containers, kept at every upgrade.
- **`check.sh`** (`app.cli health`): what works and what does not, the secret key and the age of the last backup included.

### Changed
- **Migrations** run in a service of their own, `migrate`, before the application starts: worker and scheduler of the old version no longer meet the new tables, and a long migration no longer fails the start.
- **Exact dependencies** (`backend/requirements.lock`, with checksums) for the image and the tests: the same commit gives the same image.
- PostgreSQL accepts 200 connections (`NEXUM_DB_MAX_CONNECTIONS`): with two workers the default 100 could be exceeded.
- The API has 40 seconds to end the requests in progress at a stop; it was killed after 10.
- **Show analysis of a case:** the analysis shown under the list is marked in it from the start, across the whole panel; it was only in bold, and on a phone the mark stayed on the last line touched.

### Security
- Worker and scheduler no longer hold the password of the owner of the database.
- With the simulator off nobody signs in to a simulated tenant: its accounts have no second factor.

Clarity of an investigation that is going on or was interrupted.

### Changed
- **Case:** while its alarms are analysed, the first phase reads *Analysis of the alarms: 1 of 3* instead of *Classification*; *Waiting for* names each alarm with those assessed with it (*#1438 (with #1439)*).

### Fixed
- **Timeline:** an investigation interrupted by a restart of the worker is written in the timeline, with the reason; it ended without a trace.

Consolidation of the code and of the documentation, after the same study.

### Added
- **Administrators:** a Super Admin disables, enables, sends a new password link to, and resets the second factor of, the other super admins and the administrators of the tenants (*Super admins* and the tenant's page: a row opens the account). One super admin always stays active.
- *Remove the key* deletes the stored Mentis key.

### Changed
- In the timeline of a case and in its analysis page an alarm has the bell and its severity before its name, in place of a coloured dot.
- Detection tuning is off by default: no page shows its proposals yet, and it used the organization's model every hour.
- One implementation for what was written more than once: the order and the names of the severities, the reading again of a page after an action, the name of a case, the actions on an account.
- **Documentation:** DESIGN, RELIABILITY, LOGGING, README and INSTALL describe what the application does; what is not built is in *Planned* (DESIGN). INSTALL says what an approval writes in the source.

### Removed
- What nothing used: 100 interface texts and 94 style rules, old components, `GET /api/v1/review`, `GET /api/v1/review/counts` and `POST /api/v1/investigations/bulk` (use `/alarms?view=`, `/alarms/counts`, `/alarms/bulk`), 14 events never written, generated files that were in the repository.

### Fixed
- **Verdict check:** it no longer asks to link an alarm that cannot be linked (closed, a repetition of another, or in an investigation that links none): it is told which can.
- *Try a lookup*: on a phone, a long message goes to a new line; it came out of the dialog.

Consolidation of the interface, after the same study.

- **Alarms and cases:**
  - the updates that the approval of a case sends to the source are followed one by one: how many alarms have it, which do not and why, and *Send again* sends those. Only the update of the alarm the verdict is about was shown;
  - investigations, or a case, that cannot be read show the error. The alarm looked never investigated and could be started again;
  - *Start again* and *Analyze again*, when refused, say why;
  - what is opened in a step of a live analysis stays open; it closed every 250 ms;
  - in a case with alarms of two sources, entities and analyses go by alarm and no longer by its number, which two sources can share;
  - a query held while the page is open opens by itself; the timeline is read again while it is open;
  - an investigation interrupted by a restart has the same name in the lists and on its page.
- **Verdict check:** the checker is given the severity, the state and the outcome of the related alarms, as the agent is: it reported as *not shown* what the verdict said of them. When it does not read the verdict, the notice says why, and no longer *Checked by*.
- **Settings:** what is being written stays when the page is read again, and can be saved after somebody else's change; typing a model name no longer fills the provider's name nor asks the server at every key; *Suspend* a tenant does not save its form.
- **Session:** with the server unreachable the page says so, instead of showing the sign-in page; nothing of the previous user stays on screen when another one signs in.
- **Keyboard and reading:** the rows of steps, audit and schema open from the keyboard; the settings fields have a name for screen readers; the closed menu on a phone is out of the tab order; one focus ring; text contrast of at least 4.5:1.

### Changed
- *Show analysis* is only in the *Investigation* tab.
- *Try a lookup* gives its result and its errors in the language of the user, without leaving the dialog on a phone.
- *System status*: the counts of the integrations are named for what they count, the playbooks.
- One word for each concept in both languages (source, timeline, disabled, dismissed, ...); the Italian texts are impersonal. English dates have the day first and 24 hours everywhere.
- One size for headings, title bars, corners and text.

### Fixed
Consolidation of the sources, the playbooks and the usage limits, after the same study. Each point has a test that failed before. Migration **0054**.

- **Sources:**
  - an incident deleted or merged in Sentinel no longer stops the import of all the others: it is imported without its entities;
  - a source with no incident at its first run, or set to start from now, misses nothing that comes later: the starting point was computed again at each run;
  - the last alarms of a *Purge* no longer come back at the next import, unless they change in the source;
  - an alarm reopened is no longer closed in the source by a closure still waiting, or sent again; the comment that goes with it stays;
  - the timeline says what was really written in the source, not what was asked.
- **Playbooks:**
  - a start without a readable answer (timeout, cut connection, server error) is *Outcome unknown*, no longer *Not started*, and starting it again asks for a confirmation;
  - the same playbook is not started twice on an alarm by two analysts, two tabs or a request sent again;
  - a start no longer waits behind the updates of a source that is down, for up to three hours;
  - a start that finds every place taken waits; it ended as failed although nothing had been sent.
- **Integrations:**
  - external threat intelligence (VirusTotal) never receives private addresses or internal names: checked by the code, it was only an instruction to the agent. New fixed guardrail *Public indicators only*;
  - an integration that refuses its credentials, or does not answer, is shown in *System status*; only failed playbooks were;
  - credentials that can no longer be read can be entered again; the page failed.
- **Usage limits:**
  - an organization's limits are compared with its own use, and the tenant's with that of all its organizations; an organization could be stopped by the others' investigations;
  - an automatic investigation over the limit waits in the queue, up to 24 hours, and says so; it failed, and its alarm was never investigated;
  - 0 as the platform's maximum of analyses per hour is no maximum, as the page says of the tokens; it stopped every investigation.
- **Settings:**
  - an organization excluded from the language model starts no investigation; each automatic one ended as failed, and the page said that Mentis would do it;
  - *Analyses per case* is changed on the Guardrails page only;
  - detection tuning works with more than 50 false positives as its minimum, counts them all, and asks the model from the worker: the scheduler could not reach it.
- **Verdict check:** a check cut by the length of the model's reasoning is asked for again with the lowest level.
- **Investigation:** the classification shows the corrected text only; the row *Correction* with the earlier text is gone.
- **Upgrades and operation:** the worker has the 60 seconds it needs to end what it is doing (10 before), begins nothing new meanwhile, and hands over what is left; a long job of the scheduler no longer costs it its place; `NEXUM_WORKER_AI_CONCURRENCY` reaches the worker; old records of imports (30 days), quarantine (30) and resolved platform events (90) are deleted, as the documentation said; `sim clear` keeps the evaluations of the cases.

Consolidation of cases, approvals and the verdict check, after a study of the whole code. Each point has a test that failed before. Migration **0053**.

- **The decision is the analyst's:**
  - a verdict that Nexum makes after a rejection is never approved by the policy, until an analyst approves one; one that agreed with the rejected verdict could be;
  - a rejection without *Start a new investigation* starts none; where the investigations start on their own it did, for the alarms the verdict had already been given. Only an alarm that joins later starts one, a new one;
  - the policy never answers the source for an alarm that an analyst closed with another outcome while the investigation was going on;
  - a request (*Ask the agent*) on an alarm that is, or was, in a case is answered on that alarm: it went to the case, also one the alarm had left, and its verdict was replaced.
- **A verdict decides only what it was given:** the alarms of a merged case, or added by hand, while a verdict waits or is being made are *To assess*; its approval closed them too, in the source as well. The same for the alarms of a case without a verdict when an added alarm, or the merged case, brings one. An alarm added through the API is held as any other of the case (its own verdict no longer decided apart).
- **Nothing is left that nobody can work on:**
  - a case whose alarms are closed as duplicates of one outside it closes, or is dissolved when nobody decided it; it stayed open with no alarms;
  - when the main alarm leaves while the verdict is being made, a new one starts; the case stayed without;
  - a case stopped and started again at once has the analyses that were ending; they were skipped;
  - the alike alarms of a case made by hand are assessed with the one analysed for them; nobody did;
  - *Purge* of the cases alone gives the alarms back their verdicts, and no longer fails with an internal error when investigations are queued.
- **Two at once:** the grouping decides on a case after it has it (an alarm joined, and reopened, a case being closed; or was never grouped when the case was being merged); approving, ending an investigation, noting and changing a case take their locks in one order, so none fails with *Others are working on the same data*; a step stored while Mentis answers keeps its number.
- **The verdict check:**
  - a path or a registry key in code marks, in brackets, in the original event or in a cell with JSON is recognized; it was reported as invented;
  - a mistyped or cut value (`91.51.205.25` for `91.51.205.251`) is reported; a piece of a longer value passed;
  - it reads the reason of a changed category and, of the recommendations, the hashes and the public addresses too;
  - the main alarm is recognized by the short name of its host and by any form of its address;
  - an event, a recommendation or an evidence that the model removes because the check asked stays out; it came back;
  - a number in a sentence (*12 failed logons*) is no longer taken for incident #12; a command in the comment keeps its `[1]`; the records of an integration count as proof of an event;
  - the checker gets the whole original event within its window, and always the comment for the source.
- A merge proposal that was dismissed comes back only for an alarm that arrived later. What followed or continued a merged case follows the one it is in. *Confirmed in 24 h* counts what was confirmed then. An organization turned off starts none of the analyses its automatic cases were waiting for, and what waits for it is no longer a delay in System status. The limit of analyses of a case is counted once for each investigation. `find-duplicates` leaves alone the alarms in a case.

### Added
- **The level of reasoning chosen for a model is kept:** Mistral 5 Flash refuses the temperature with a message that also names the reasoning (*temperature is controlled by reasoning_effort*), and Nexum took away the reasoning level: the model then reasoned at its highest, long investigations and verdict checks cut at the reply's limit. Only what is refused is left out now. A level that a model does not take becomes the nearest one it takes, in place of none; the log says which.
- **The classification says what the verdict says:** it is written before the queries and stayed as it was, so a case showed 15 connections in its classification and 40 in its verdict. The verdict now also gives the texts of the classification that the steps show to be wrong, rewritten by the model; they take their place, and *Show the first text* gives what was there. The verdict check reads the classification as corrected, and an error left in it sends the verdict back. Investigations already made keep their text until they are run again. No migration.
- **The texts of a verdict no longer name fields and their values** (*state=closed*, *without a key*): the default prompt asks for words.
- **Queries for the check, a new limit (10 by default):** when the verdict check asked for a search nobody had made, the model could make it only with the queries it had left. A large case spends them all before its verdict, so the question was lost. These are set aside for it, on top of the investigation's own, with the turns to use them. In *Guardrails*, at every level; 0 only reports the missing search. No migration.
- **Maximum reply length, a setting of each model:** how long a reply could be was fixed in the code (2,000, 4,000 or 8,000 tokens by kind of request). A model that reasons before answering spent them on its reasoning: the verdict check of a case was cut twice and lost. It is now in the model's form, reasoning included, for every request; left empty it is automatic, a quarter of the context window up to 32,000 tokens. Shown among the guardrails (*Reply length*). Migration 0052.
- **What filled a reply that was cut** is in the log (`ai.reply.truncated`: reasoning or answer, with the tokens).
- **The verdict check asks what nobody looked for, and the model investigates it:** the check judged only what the verdict said. In a case, an investigation that ran no query at all missed a third host reached by the attacker, and the check passed. The checker now asks about the leads left without a search, and the verdict goes back to the model with its tools: until now, once a verdict was proposed, it could not query any more. What to look for and how stays the model's decision; Nexum only passes the question on. Once per investigation, within its queries; it can add some minutes.
- **The investigation of a case goes on from those of its alarms:** the model was told to rely on them, and could stop there. They are now given as where it starts.
- **The verdict of a case is checked against the data of its alarms:** the case was given only the conclusions of each alarm's investigation, so neither it nor the checker could see that one said more than its rows (a sign-in with a single factor told as MFA; 15 connections, those of the first 15 minutes, told as all of them where there were 40). The checker now also reads the results that the verdicts of the alarms cite, and reports a count given without the period it is of. The case is given what each investigation verified, with its details and the period searched for each finding, which Nexum adds itself, and what its own check found unsupported, which was lost.
- **The verdict check no longer reports the terms of the trade** (*pattern*, *command line*) as words in another language: only common words left untranslated or half translated.
- **The verdict check reads all that the analyst reads:** the checker model was given the verdict's texts only, so *Verdict check passed* said nothing of the answers to the questions, the findings, the actions and the classification. In a case, a question stayed *Inconclusive* although a query had answered it, and the classification said that a sign-in used MFA where its row said single factor. The checker now gets these parts too, and reports a question left open that a step answers, a "nothing found" of a query that could not find it, and what the rows contradict in the classification. Invented addresses, hashes and domains are looked for in the findings and the answers as well.
- **The verdict check reports words in another language,** with their correction: in the comment for the source they send the verdict back once, elsewhere they are minor.
- **The case in *Show analysis* is where it was created in the timeline of its alarms,** with the icon of the cases in place of the severity. It was the last line whatever its time, as one more alarm. The line shown has its title in bold, in place of a coloured block.
- **An alarm found to be something else than the one it was analysed with counts by itself:** alarms that look alike are analysed as one, before anyone has looked at them, and stayed one even when that analysis said they were not the same. An attack put with a benign alarm was missing from *Show analysis*, could not be the main threat, and the verdict of the case had its outcome without its evidence. Now an alarm with a verdict always has its own line and weight, and one set apart that nobody has analysed is analysed before the verdict of the case, which waits for it.
- **An approved case is never dissolved for having one alarm left:** when the approval took out the alarms of something else and one remained, the case disappeared with its verdict (*This case no longer exists*) and was not counted among those confirmed. It stays, closed with its verdict and its history. Two alarms are still the least for a case nobody decided.
- **The approval of a case says when it will not close it:** with alarms that arrived after the verdict the button is *Approve*, not *Approve and close*, and a window says which ones are not included, with *Analyse the case again* beside the approval, which leaves the case open. It was said only afterwards.
- **The alarms of a case in *Show analysis* are the timeline of its overview:** time, severity, title, number and where the analysis is, with its place in the queue, and the case as the last line, with when it was created, in place of *Verdict of the case*. It was a list with a look of its own.
- The *Investigation* tab and *Show analysis* of a case not analysed yet say so of the case; they said *Alarm not analysed yet*. The guide says what the screening of a case looks for, and what starting the analysis of an alarm in a case asks.
- **The AI band of a case shows the phases of the case, once:** *Classification › Screening › Verdict*, with the same names as an alarm's, also in the *Investigation* tab. While its alarms are analysed the case is at the classification, which needs their outcomes, and the timeline below says which ones are *In progress*; the page of each has its own phases. It replaces the two stages, the titles and the count of the alarms done, which read as the same work done twice.
- **Starting the analysis of an alarm that is in a case asks what to analyse:** the alarm alone or the whole case, with how many of its alarms are analysed already and whether a new verdict replaces the one there is. It started the alarm alone, without saying that the case could be analysed. The case chosen, its page opens; while the case is being analysed the alarm's page says so, with the link, in place of *Start*. Not for a follow-up request, a rejected verdict's reason or several alarms started from the queue.
- **A case of one threat goes on from the analysis there is:** when its alarms were the same attack and one had been analysed, the investigation of the case began again from nothing and did not read that verdict. It is now given to it, as in the cases of more threats, with the verdicts of the alarms like it: the agent looks only for what was left open and for whether the other alarms are the same activity. *Analyse the case and every alarm again* still starts from the beginning.
- During the investigation of a case, an alarm with a verdict of its own shows it in the timeline, not *Assessed with #n*.
- **The alarms of a case under investigation are listed once:** the AI band repeated the alarms that the overview lists right below. The band keeps the phases and the count (*Alarms 1 of 3*); each line of the timeline says where its analysis is (*In queue 14 of 16*, *In progress*, its outcome once analysed, *Assessed with #2218*). An alarm being analysed is shown even beyond the first ten lines.
- **No alarm is lost while a source changes during an import:** the Sentinel connector followed the source's pages by position, so an incident changed while they were read (a first import, or the recovery after a long stop) made the one at the edge of a page disappear, with no error: 1 of 14,114 in the load test. Each page now asks for what changed from the last change read. The SecOps cursor no longer passes the start of the reading; Splunk was already right. All three are tested with a source that changes between the pages. The documents no longer present the daily reconciliation as existing: it is planned.
- **The alarms of a case are a light timeline** in place of the tree of phases: one line each in time order, with the severity as a dot, the number and the title (a link to the alarm), and what its analysis found; role, tactics, state, membership, duplicates and *Remove* open under the line. Three or more alarms in a row with the same title are one line, and beyond ten lines the others are shown on request.
- **The page of a case not investigated yet says what is known of its alarms:** beside each one its analysis (*Benign 87%*, *Not analysed*, *In progress*), and in the AI band how many of the case's. It said *New · To verify* of an alarm already analysed: *to verify* was about its membership of the case, which is now under the alarm as *Membership: to confirm*.
- **The outcome of an alarm is about that alarm** (default prompt `tool.propose_verdict`): malicious activity of the same account or host in another incident is named by its number and no longer weighs on the outcome; a case's verdict still is of the whole case. **The recommended actions follow from what was proven**, on the hosts and accounts involved: first the cause, isolation and restore only with a proven compromise. They were instructions of one tenant; a new tenant has them from the start. Prompts customized by a tenant or the platform keep their text.
- **Technical terms on the case page:** *Correlated* and *Not correlated* (they were *Same attack* or *Same activity*, and *Unrelated*), *Analyse the case again* and *Analyse the case and every alarm again* (they were *Redo...*: the first runs a new investigation, not only a new verdict). *Remove* in place of *Take out*.
- **While a case is investigated, every alarm of it is listed**, in the band of the case and in *Show analysis*: in progress, waiting, *Already analysed* with its outcome, or *Assessed in this investigation*, and under each the alarms like it (*Also covers #1352*). Only those analysed at that moment were listed, so redoing the verdict of a case showed none and it was not clear that its alarms had been analysed.
- **Investigations have a number** (*Investigation #1*, *#2*, from the first), the same in the Investigation tab and in *Show analysis*; a follow-up says the investigation it continues.
- **An incident is found by its number without the `#`:** searching `1441` in the queue or in the cases finds *#1441*; it found nothing before.
- **The guide is written in a professional register**, in both languages: it speaks of roles (the analyst, the SOC lead, the Tenant admin), never to "you" or of "colleagues", with procedures in the infinitive in Italian. All 35 topics were rewritten; a test keeps the register.
- **The flows of the guide say what is not automatic:** after a rejected verdict, of an alarm or a case, the analyst chooses whether a new investigation starts (from the classification) or the element is handled manually; the first investigation starts by itself only with automatic analysis. Arrows that overlapped are apart (`a ^> b` passes over the row, `a v> b` leaves from below).
- **The guide of Nexum**, from the question mark beside the user's name, as in Mentis: 35 topics in Italian and English (getting started, application flows, operations, administration, governance, platform, reference). Each person reads the topics of what they may do; the Super Admin all of them. The topics take the place of the menu, and *Back to Nexum* returns to the page it was opened from.
- **Eleven application flows drawn in the guide**: from the alarm to the closure, the life of an alarm, how a case is born, how the agent works, queries beyond the limits, the verdict and the approval of a case, updating the source, ingestion, a new customer, architecture and data. A row for each who acts; on phones a list. They are text (```` ```flow ````, `frontend/src/help/flow.ts`), so they change with the page they are in.
- A case's verdict without an outcome says that its alarms stay open; the composition said *Closes with the verdict*, which the approval never did.
- **System status no longer shows an error that is over:** a model, Mentis or an integration that answers again is *Operational* after an hour without errors (the day's errors stay in their column). A credit that ran out in the morning and was topped up showed *0 / 3* all day.
- A long queue of investigations that goes on is no longer *Degraded* or *Failing* for how long the last ones wait.
- **A verdict no longer names Nexum's own tools and codes:** the comment for the source said *related_alarms returned no alarms*, and the reason of a changed category *from identity_access to ransomware_impact*. They are written in the language of the report; commands and queries stay as they were run.
- **A scan with allowed connections is followed up:** the guidance for network threats asks for the sign-ins and the programs on the hosts it reached (tenants with a customized guidance keep theirs).
- A statement reported by the verdict check is quoted once (it was *««…».»*).
- **The investigations start in order, and the pages say in which:** beside each one waiting there is its place (*In queue 3 of 7*; 1 is the next one), in the list of a case's analyses, in the band of an alarm and on the analysis page. They started at random among those waiting; now first asked, first started, and those of a case in its order (docs/DESIGN.md, *Running, stopping, recovery*).
- **The composition of a case is one tree:** *Same attack*, *Unrelated*, *To assess* and *Linked cases*, with only the first open; each alarm is one line and says why it is there when opened. They were three tables, two boxes and a section at the bottom of the overview. *Linked cases* joins those with the same attack (found by the verdict) and those with entities in common (proposed when an alarm matched both); with no verdict yet, it is under the figures of the case.
- In the verdict of a case, the alarms that are not part of the attack are under *Unrelated* (it was *Something else*).
- The answers to the questions of an investigation no longer name steps (*(step 4) (step 15)*).
- *Chain of the case* is no longer in the *Investigation* tab of a case: its alarms are in the *Overview* and, with the reason, in the verdict.
- **The main threat of a case is chosen by the severity its investigations gave:** it was read under a wrong name, so the alarm's original severity was used, and a failed brute force (medium when it came in) went before a beacon and an audit turned off that the investigations had found critical. The case's verdict also reads that severity for each alarm now. A case already investigated keeps its verdict until it is redone.
- A reason taken from a sentence that goes through several alarms shows only the piece about each.
- A case that turned out to be legitimate no longer calls its alarms *Same attack* and *Main threat*: they are *Same activity* and *Main alarm*.
- Steps cited one after the other in a text of the verdict are taken out with their commas; they left *Program Files,,,.*
- The reasons beside the alarms of a case no longer end with the number of a step (*(step 23)*), as the other texts of a verdict.
- **The AI verdict reads the same in the alarm queue and in the cases:** the outcome first, in short (*Malicious 95%*), then where it stands; an alarm that required an analyst showed only the number of open questions. The full terms are in the tooltip.
- **An alarm that a case's verdict takes out always says why:** when the model gives no reason, the page shows that of the investigation the alarm was assessed with, or what the comment says of it.
- **The page and the list of the cases, made clear** (docs/DESIGN.md, *The page of a case*): the alarms are in the verdict, once, in three parts (*Same attack*, *Something else*, *To assess*), each with what the approval does with it, in place of repeated sentences and warnings; what happened comes before the reasons, which are in *Verdict details*; one main button; short names; in the list the outcome comes first. The details and the order are the same for the verdict of an alarm.
- **The same attack in another case** is said in the verdict, with *Merge* (`same_attack` of `GET /api/v1/cases/{id}`).
- **The upgrade to the case model starts again:** migration 0050 stopped on a system where an alarm of a case had another owner than its lead (the timeline entry it writes lacked a required field), so the API did not start. Nothing was changed in the database: it runs from the beginning.
- **A case has its own state, owner, outcome and verdict** (docs/DESIGN.md, *A case of its own*; migrations **0050** and **0051**): it borrowed them from one of its alarms, the lead, and they had to be carried along whenever that changed. The open alarms of a case always have its owner and state; its investigations are its own (`ai_runs.case_id`, `GET`/`POST /api/v1/cases/{id}/investigations`) and stay with it whichever alarm they are about. The lead is gone from the pages: the alarm the verdict is about is the *Main threat*. A new case by hand no longer asks which alarm leads it. The cases that exist keep what they had. API: `lead` of a case is replaced by `state`, `outcome`, `owner` and `investigation`; `whole_case` is sent to the address of the case.
- **The verdict of a case is decided in one place,** the page of the case; the alarm queue no longer lists it too. When the alarm it is about is taken out, that alarm leaves with its own investigation and the verdict is *Superseded*, to be redone.
- *To verify* counts every alarm of the case still to decide; it left out the lead.
- **What a case takes in** (setting `host_window_hours`, *Window for hosts*, default 6 hours): a host in common joins two alarms only when they are close in time, and an alarm joins a case for what is near it, not for what the case had days before. Servers chained unrelated alarms into cases of up to 30. The cases that exist stay as they are.
- **Actions on the whole case** (`POST /api/v1/cases/{id}/actions`): on the page of a case, *Take*, *Assign*, *Release*, the state changes and *Close* act on all its open alarms, or on none; they acted on the lead only. The closing dialog names the alarms.
- **Timeline of the case** (`GET /api/v1/cases/{id}/journal`): the entries of all its alarms, each with their numbers; it was that of the lead only.
- **Alarms that join after the approval:** the page of the case names those that the approved verdict does not decide, with *Redo the case's verdict* beside them.

- **An alarm from another public IP address is no longer a duplicate:** the same rule on the same account from two addresses was one series, so approving a legitimate sign-in (the user's VPN) closed an attack with it. Each is now an alarm of its own, investigated. Guardrail *Duplicates from another address*. The open ones already in a series are separated (migration **0049**).
- **A verdict says which alarms it does not assess:** after merging two cases, the old verdict was shown as if it were about all of them. Where the investigations start on their own, a new one starts; elsewhere the page says what to do. The warning on the attacks left out no longer names alarms that stay in the case.
- **A case keeps its owner and state** when its verdict moves to the most serious threat; it went back to *New*, not assigned.
- Guardrail ***Main threat of the case***: the rule that chooses what a case's verdict is about, which can be turned off.
- The numbers in the menu count every verdict to decide, also those that require an analyst.
- Attack graph: dates in the user's language, on the first column too. Texts of a verdict: no `(step 1, step 2)`. The list of investigations no longer shows the analysis made for the case. *Users and roles*: every column fits.
- **The verdict of a case is about its most serious threat,** not about its first alarm: a failed brute force led a case where an account was then stolen, and the verdict spoke of the brute force. Every alarm is investigated on its own first, the first one too (one analysis more in a case of different alarms, none in one of alike alarms); then the verdict moves to the worst attack found, which leads the case, and still tells the story from the first alarm. Each alarm closes with its own outcome and comment (migration **0048**).
- **Evaluation of the cases:** a sixth case, a failed brute force and then a stolen account on the same server; the report says when two attacks are taken for one.
- **Attacks that a case's verdict leaves out are no longer scattered:** a case led by a failed brute force held the two alarms of a stolen account, which an approval would have sent away one by one. Those that share an account or a host now become a case of their own, with its verdict.
- **The verdict warns when an approval leaves attacks out,** and each alarm to verify shows what its own investigation concluded.
- **A case always has at least two alarms:** one that continued a closed, old or full case could have a single one. The alarm now stays an alarm, with *related to CASE-n* on its page, until another joins it. The open ones there are become alarms again (migration **0047**).
- **Evaluation of the cases** (`eval start --cases`, `eval report --cases`): five cases of which it is known what each alarm is and which belong to the same attack. The report says how each alarm would end if the verdict were approved. See `docs/SIMULATOR.md`.
- **Alarms of different accounts on one host are not one analysis** when their detections differ: a program of one user was assessed in passing with the macro of another, because both are *Execution*. Found by the evaluation of the cases.
- **A case can be redone in two ways** (*More*): its verdict only, or every alarm and the verdict.
- **`stop-analyses`** (console): stops every investigation queued or running.
- The classification says, with a spinner, what is going on until it is there: which alarms the case waits for, then what the run does.
- **The classification of a case has one line per alarm,** made by Nexum with its number and outcome; the model gives only the reason. Asked for in words, it wrote one block of text.
- **Category *Defense evasion*** (audit, logging or protection switched off), with its guidance: such alarms were *Other* or *Policy violation*.
- **The comment names every account that did the same on the same hosts** and says whether it is one campaign; the same uncommon technique on the same host is a reason to link two alarms even when the account or the file differs. After a rejection that leaves the outcome as it was, the comment no longer speaks of the rejected verdict. Customized prompts keep their text (`rejection`, `tool.propose_verdict`, `tool.classify_alarm`, `guidance.policy_violation`).
- **One classification and one verdict for the whole case:** the case's investigation reads what its other alarms turned out to be before it classifies; the classification and the verdict's summary say of each alarm, by its number, what it is. They are no longer rows of the screening.
- **The analysis page of a case follows all its alarms:** a list on top, with the one going on shown live and any other a tap away. It said it was waiting for a free worker while it waited for the other alarms; the *Investigation* tab showed empty phases as in progress.
- **Every alarm of a case is investigated in full:** a case had one investigation, with the budget of one alarm, that looked at the other alarms in passing. Now each other threat of the case has its own investigation first (alike alarms share one), then the case's verdict reads them all and says what is linked and what is not. An alarm that leaves the case has its verdict ready to approve. Setting and guardrail *Analyses per case* (default 8, 0 turns it off). Migration 0046. A mixed case takes longer; a case of alike alarms takes the same.
- **The comment names every account and host the attack reached,** and says when the logs show another attack on the same accounts or hosts. A customized prompt `tool.propose_verdict` keeps its text: add it in `source_update.comment`.
- **Approving closes:** an approved verdict closes its alarm or, for a case, the confirmed alarms, with the verdict's outcome, in Nexum and in the source (Sentinel with its classification, SecOps, Splunk). It stayed the analyst's to do, one by one. Guardrail *Closing on approval* (`close_on_approval`: in Nexum and in the source, the default; in Nexum only; not). A verdict without an outcome closes nothing; an alarm that arrived after the investigation stays open and leads the case. The button says *Approve and close*, the line under it what is closed and where.
- **Every source cited opens its passage:** of several together (`[1][2][3]`) only the last did, and none before a colon.
- **The comment of a case tells the whole attack:** the same comment goes to every incident of the case, but it was written from the investigated alarm's side and never gave that alarm's number, which the agent was not told. It now tells the attack from the first event to the last and names every incident, the investigated one included; its first line, put by Nexum, lists the incidents it is sent to and follows the alarms chosen at the approval.
- **Why each alarm of a case is in or out:** the investigation gives a reason for each alarm, shown beside it before the approval; one left out without a reason is asked for once. A customized prompt `tool.propose_verdict` keeps its text: add the sections `chain.alarms.reason` and `chain.left_out` to it.
- **Purge** (*Settings › Data*): a tenant admin deletes all the alarms with their investigations and cases, or the cases only, of the whole tenant or of some organizations. Settings, organizations, users, sources and the audit log stay. Refused while an investigation runs; audited (`data.purged`). Migration **0045**.
- **`sim clear`:** empties the simulated tenant of its alarms, investigations and cases and imports the recent alarms again, keeping organizations, users, integrations and every setting (`sim reset` deletes them all). For alarms older than a change of the simulated data, whose addresses no longer match the logs.
- **The agent follows the threat it finds:** the guidance was chosen once, from the classification. When the logs or the related alarms show another kind of threat, the agent asks for its guidance (`threat_guidance`) and goes on with it; a verdict on a threat it was not guided for gets that guidance and goes back to the queries before it is accepted. Shown among the steps of the investigation.
- **The guidance of each threat says what tells an attack from a normal activity,** and what the logs rarely hold: that a document is missing is a doubt, never a sign of an attack.
- **Evaluation: six harder cases** (`simulator/evaluation_hard.py`), after an administrator's VPN was judged an attack because no document explained it: legitimate activities that look like an attack and attacks that look ordinary. The report counts them apart from the ten plain ones.

### Fixed
- **A verdict that the checker model did not read is no longer shown in green:** it is a warning, as only the fixed rules were applied.

## [0.9.0-alpha.1] – 2026-12-25

Release note: `docs/releases/v0.9.0-alpha.1.md`.

### Added

- **Evaluation of the investigations** (`python -m app.cli eval start | report | remove`): ten simulated alarms whose truth is known, five attacks and five legitimate activities, investigated by the real agent; the report compares each verdict with it. See `docs/SIMULATOR.md`, *Evaluation*.
- **New case** (*Cases › New case*): an analyst builds a case in three steps, data (organization, name, owner, note), alarms (at least two, open, in no other case) and review (the lead, and whether the investigation starts at once). A case can have a name of its own. `POST /api/v1/cases`. Migration **0044**.
- **Rules of an organization among its guardrails** (*Organization › Guardrails › New rule*): when (host, account, IP address or network, detection rule, severity, verdict outcome), then (an analyst always decides, severity at least, do not investigate automatically, do not treat as a duplicate). The form says how many alarms of the last 30 days the rule would have touched. A verdict left to an analyst names the rule, a raised severity is in the timeline. Migration **0042**.
- **Guardrails page:** every deterministic control on the agent and on automatic actions, in one list: *Organization › Guardrails* (value, interventions in the last 30 days, last alarms, changes), *Settings › Guardrails* and *Platform › AI analysis › Guardrails* (the defaults, and who differs). 26 can be changed, 11 are fixed and shown as such. Those that were constants in the code are now settings: the rules of the verdict check, the minimum confidence (50%), open questions, closing duplicates (also in the source, only in Nexum, or not), alarms the verdict left out of the case, agent turns, rows sent to the model, how far back related alarms and known false positives go, the share of a recurring value in the tuning. Defaults are the values they had: nothing changes until one is edited. Each value is inherited on its own. The query limits, approval policy, data protection and usage limits moved there from *AI analysis*. Catalogue `app/guardrails/`, table `guardrail_events` (kept 180 days), migration **0041**.
- **The verdict can be *Undetermined*:** the agent had to choose one of the five outcomes, so with too little data it answered "true positive, malicious" out of caution, which the verdict check then rejected. It can now say that the data does not decide, with what is missing; such a verdict always goes to an analyst. Prompts `tool.propose_verdict` (new section `outcome`) and `verdict_check`: a customized one keeps its text, add the rule to it. No migration.
- **Show analysis:** an investigation from the inside, live while it runs and whole once it is over, past ones included: a map of whom the agent talks to (source, Mentis, related alarms, integrations, verdict check), a timeline of where the time went, a log with durations and tokens, and each exchange in full. Opened by a link in the *Investigation* tab, and in the band while it runs, on the alarm and on the case (`GET /api/v1/alarms/{id}/investigations/{run}/trace`, `app/investigation/trace.py`; page `pages/alarms/analysis/`). The log of the requests to the models says what each was for (classification, verdict, check). No migration.
- Show analysis: a click on a party of the map lists all its exchanges, with those that failed or were refused counted, each opened in place (it opened only the last one); a spinner and the seconds on who is at work; refused queries are red on the timeline. The time between two requests has its row, *Nexum*.
- **Mistral** among the language model providers (La Plateforme, `https://api.mistral.ai/v1`), for the investigations and the verdict check, with its own rules (`app/ai/mistral.py`). Migration **0040**.
- The *Reasoning* field of a provider is shown for Anthropic too: it applied, but could not be set.
- **Any model for the investigations and the verdict check,** those that refuse a temperature or a forced tool included (Claude Sonnet 5.6, Opus 5.6, OpenAI reasoning models): Nexum learns from each model what it accepts (`app/ai/adapt.py`, event `ai.model.adapted`). The *Reasoning* of a provider applies to Anthropic too.

### Changed

- **The lists are faster with thousands of alarms** (load test, 14,000 alarms): queue 185 to 47 ms, the counts of its views with a search 2 s to 75 ms, list of cases 81 to 40 ms; 44 requests a second against 17. PostgreSQL's JIT is off for the application, the counts of the views are one query, names are read for the page shown only.
- **The outcome of a verdict is the most probable explanation,** with the doubt in the confidence: *Undetermined* was chosen whenever a person's confirmation was missing, so nearly always. It stays for missing logs and for evidence that weighs the same. *Benign* and *authorized* still need evidence of their own. The checker follows the same rule.
- **Questions of an investigation:** one thing each, about data that the source or the integrations hold (the classification is given the source's tables); one with several points is answered when its main one is.
- **Simulator:** suspicious sign-ins can be decided (mailbox and MFA changes after an attack, VPN and registered device of a legitimate one), table `AuditLogs`, column `DeviceDetail`; what really happened is in `simulator/truth.py`.
- **The severity of a verdict declares the related alarms that raise it:** an investigation could raise an alarm to critical for the ransomware of another alarm it did not link. Only alarms linked by the verdict, or confirmed in the case, raise it, and they are listed under the reason.
- **Shorter comment for the source:** at most about 220 words and five actions, with the linked incidents only; those assessed and not linked stay in the analysis.
- **Simulator: firewall and DNS logs** behind the port scans and the DNS beacons, whose investigations could not conclude: the alarm was their only trace. Splunk indexes `network` and `dns`, UDM events `NETWORK_CONNECTION` and `NETWORK_DNS`.
- **Automatic approval, two new guardrails, on by default:** a verdict reached without reading any log of the source, or whose check could not run, is left to an analyst. A text written in an alarm to deceive the model could get it approved as harmless. Group *Actions* of the Guardrails page; only for who has turned the automatic approval on.
- Attack graph: without the list of all entities at the bottom, which repeated those of the events. A long account name no longer runs out of its card.
- **The verdict reports the reputation that was looked up** (VirusTotal, OpenCTI), in the summary and in the comment for the source, also when nothing is reported: with the note that this is no proof that the indicator is harmless. It was only in the answer to a question. The agent is also told to look up the external indicators the assessment depends on. Prompts *Investigation* and *Verdict*: a customized one keeps its text and is marked as changed by the release.
- **Linked alarms:** the same technique against the same host and account, hours apart, is no longer left out only because the source address is another one (prompt *Verdict*).
- **Show analysis: a block for each integration** the agent can ask (VirusTotal, Microsoft Defender...), with its own row in the timeline. While the investigation runs they are all there, so one that was not asked says so; once it is over, those that were asked. Before, one block *Integrations* for all, only after the first request.
- What the integrations return (fields, dates, the reputation of VirusTotal) and the answer of their connection test are shown in the user's language.
- **A source turned off stops altogether:** it was no longer read, but investigations still queried it and approved updates were still sent. Now neither: the update is shown as not sent, with *Send again* for when the source is on.
- **An organization not active, or a suspended tenant, imports nothing and starts no investigation on its own;** before, both went on. Its alarms stay and can be handled.
- **Texts that stopped before the right edge:** the texts of a verdict run the full width of its panel (the buttons took a column down its whole height), the summary of the overview has no fixed width, and on a wide screen the page grows with it (90% of the window, at least 1560 px).
- **Linked alarms:** the verdict can link to the case also the open alarms the agent finds while investigating (the same attack on another host and account), as to verify; the comment for the source names the related incidents by number and title, and why the others were left out. Internal keys (`C1`) no longer reach the texts.
- Commands in the summary of a verdict are shown as code.
- **The verdict check reports what matters:** the checker says whether a statement could change the outcome, the severity or the actions (at most 4); the minor ones are closed in one line and do not flag the verdict.
- **The verdict is corrected before the analyst sees it,** in *Warn* mode too (setting *Correction before the analyst*, on by default): it goes back once to the model with what the check found. If the model fails meanwhile, the checked verdict stands (`ai.verdict.correction_failed`).

### Fixed

- **Answers lost from a verdict:** corrected after its check, a verdict often gave back only the answers it changed, and the others became *Not verified*. They are kept, and the questions without an answer are asked for once before the verdict is accepted.
- **The check of a verdict was skipped when the checker's report was cut:** the limit was 1,500 tokens and nothing was logged. More room, a second try, and the reason in `ai.verdict.check_unavailable`.
- **Severity raised by a doubt:** the prompt of the verdict says that what is not known lowers the confidence and never raises the severity.
- **Simulator:** a host has one internal address (each alarm gave it a new one, and investigations looked into the difference).
- **The approval of a case left out the alarms an analyst had put in it:** they are confirmed from the start, and the update went to the source only for those the approval confirmed, while the page listed them all. They get it too, unless they already had one; the page lists exactly those that get it.
- **Client's address:** a client on the private network could write another one in `X-Forwarded-For`, and the sign-in limit and the audit log believed it. Only the address the reverse proxy saw counts. With two proxies in a row see INSTALL, *Reverse proxy*.
- An analyst can start an investigation in an organization that is turned off even when an automatic one was still queued: that one waits for the organization, and every request was refused as "already running". It now gives way (ended as stopped, with its audit record).
- A choice changed and changed back at once (theme, language, the queue's view) is saved as it is on the page: the last write, the same as the first one still on its way, was not sent, and the one between them stayed.
- An import holds only the alarms its new ones may repeat (at most a few for each), not every open alarm of the same detection with a value in common: with thousands of them, an analyst who closed any waited for the page to be stored.
- An import whose new alarm repeats one of a case, and an analyst acting on that case at the same moment, no longer end in a deadlock (the analyst's action was refused): the import takes the case before its alarms.
- Creating a source with a setting that cannot be encoded (half a surrogate pair) is refused with its reason again; the fingerprint of the request, taken for its `Idempotency-Key`, made it a server error.
- **Outbound requests:** the metadata services of AWS over IPv6, Alibaba Cloud and Azure (addresses outside the link-local range) could be given as the address of a model, Mentis or, with private addresses allowed, an integration. They are refused as the others.
- **Audit log, CSV export:** a name or a title that starts with `=`, `+`, `-` or `@` was a formula for the spreadsheet that opens the file. Such a text has a quote before it.
- **An `Idempotency-Key` sent again with other content** got the first answer, as if the new content were stored; it is refused now (422, `idempotency_key_reused`). The form of a new source takes a new key when its fields change.
- **A sign-in begun with the old password could be finished after its reset:** the second factor asked for in the five minutes before still opened a session. It ends with the password now.
- **A verdict check cut at its length limit counted as passed,** whatever it had found; it now says that only the rules were applied. A reply in a shape no reply has, of the checker too, ended the investigation with an internal error: it is now the model's failure, and the checker's never fails the investigation.
- **A verdict sent back as incomplete was lost when the model went down right after:** the investigation failed. The verdict stands as it was proposed, always for an analyst to decide.
- **An integration turned off, deleted or no longer allowed during an investigation was still asked** until its end. It is read again before each lookup.
- An investigation started by a rejection, or by alarms that joined the case, whose worker stopped was in no list: it waits for an analyst, as after any other failure.
- **Automatic investigations already queued still started after their organization was turned off or their tenant suspended.** They stay queued until it is on again; those an analyst asked for run.
- A list of linked alarms, or of the checker's findings, that the model gave as a number or as *true* ended the investigation with an internal error; it is read as an empty one.
- *Show analysis:* a question to Mentis given up before its answer took the time and the result of the next one, which looked failed.
- **The same query without a period ran again on the source at every repetition** while the alarm was less than a day old, and spent the investigation's queries: the period it was given ends now, so no two were the same. The earlier answer is given back, as for a query with its period.
- **The alarms of a deleted user stayed *In charge* with no owner,** without a trace in their timeline: they go back to the queue, as when they are released.
- **A change dated in the future** (a wrong clock at the source, an event time of Splunk) **hid the alarms that followed:** the source was read from that date on and imported nothing, with no error. The position never goes past the present, and one that did comes back.
- **A very long entity in a script of three or four bytes a character** (a URL or a file name in Chinese, about 900 characters) **stopped a source's import for good:** the database cannot index it, and the page failed at every run. It is cut to what can be indexed.
- A deadlock, a lock not given in time or a request over its time was reported, and logged as critical, as *The database is not reachable*. It says that others are working on the same data and to try again.
- Deleting a source while its first alarms were being imported answered with an internal error.
- **Actions lost to a deadlock** (*The database is not reachable*) when an analyst worked on an alarm that Nexum was changing at the same moment: an import that updates a series and repeats it, the automatic release of stalled alarms, the grouping of an alarm with repetitions, taking an alarm out of a case, the approval of a case's verdict. All the alarms are locked in one order, before the first audit record.
- **A source that did not work was shown as only degraded, and its problem closed,** when the run after the *stale* mark failed too: it stays failing until a run succeeds. A source turned off or deleted during its run is read no further, opens no problem and no longer ends the run with an internal error.
- **Cases beyond the first 500** were in no view and in no count: the list stopped there before the view was applied, so a verdict to approve on a less severe case was not shown. Views and counts are computed on all the cases, and *Show more* goes on past 500.
- **The form of a source lost what was being written** (a new secret included) when a colleague had changed the source: it takes the colleague's values and keeps the fields being changed, as the AI settings do.
- While the API restarts (an upgrade), the pages showed the proxy's *Bad Gateway*, or an empty red box over HTTP/2: now *The service is temporarily unavailable*, in the user's language.
- **A double click on *Create invitation* or *Create tenant* closed the dialog with the one-time link before it was read;** on a button that opens a dialog, it opened and closed it.
- A very long name in a dialog's title pushed the close button out of the screen on phones.
- An action on a case merged or dissolved meanwhile leaves its page at once; it stayed, with the old alarms, up to half a minute.
- The verdict of a case with more than 15 alarms to verify said of the ones beyond that they *arrived after the investigation*: it says that the investigation did not assess them.
- **A fast double click sent an action twice:** a model just added answered *already exists*, an alarm just reopened *The alarm is not closed*. The same request is sent once until its answer arrives.
- **Dialogs and the keyboard:** Escape did nothing after a click on the dialog's text or a refused save, and Tab went on to the page behind (down to *Sign out*). Escape always closes the dialog in front, Tab stays inside it.
- **An organization saved while a colleague was changing it undid the colleague's change without a word:** the form took the newer version when the page behind it was read again. It is refused now, as everywhere.
- After *Someone else changed this in the meantime*, the form of a user, organization, model, integration or tenant opened again with the old values and was refused every time until the page was reloaded.
- **A refresh that failed for a moment (server restarting, network lost) replaced the alarm, case or analysis page with the error,** and what was being written in it (a closing note, a rejection's reason, an edited comment) was lost. The page stays, with the error above it.
- Source simulator: a brute force and a ransomware alarm said more events than the logs held (841 against 60), and the investigation spent its time on the difference.
- **A case closed from a selection keeps its lead:** the alarms were closed in any order and the last one led the closed case, which then showed that alarm's verdict (often none) and not its investigation's.
- Closing cases from a selection, or an alarm with its series, while another analyst acts on one of those alarms no longer fails with *The database is not reachable* (a deadlock between the alarms and the audit chain).
- The error text for an automatic release without a warning was in the translations twice, worded differently; one copy, and a test that finds doubles.
- **One odd record stopped a source's import for good:** a null character in a title or a command line, or a field of the wrong type, failed the run and every run after it. Such characters are replaced, such records go to quarantine.
- **A comment could be written twice in Splunk and Google SecOps** when the answer to the first request was lost (timeout, 5xx).
- **Only the first ten playbooks of a SOAR could be chosen;** up to 100 now.
- **Allowed tables, KQL:** a comment ended by a carriage return, zero-width spaces, `['toscalar'](T)`, `toscalar kind=nooptimization (T)`, `totable(T)` and a quote inside `long(…)` hid a table from the check.
- **Queries refused for no reason:** KQL whose first source is in parentheses, `dynamic({…})` with a date, `filter` in a subquery; SPL `foreach` on more lines, `selfjoin`; UDM event types with `nocase`. `let` is answered again with what to do.
- KQL that ends with `;` or `render` passed the check, then the source refused it.
- A Splunk search that ends with a fatal error was read as *no results*, a partial answer of Log Analytics as all the rows.
- Connector test: a credential with a character no header can hold (a token pasted with "…") answered with an internal error.
- The console address of Splunk and Google SecOps must be an `http(s)` address: it becomes a link on every alarm.
- **Investigations that ended without a reason of their own:** a reply of Claude cut before its first word (an empty message, refused); tool arguments given as an object, a list or a number; a NUL or half an emoji in a log line or in a reply; a rate limit of the provider (now waited out, 4 attempts); *cut by the server* reported when the model's own reasoning, a turn asked twice or the verdict check explained the size; a request larger than the window with a model that reasons. New `app/core/storable.py`, tests `test_model_robustness.py`.
- A conversation too long for the model was shown as *the model does not exist*.
- Automatic approval: a benign verdict on an alarm whose last verdict was undetermined goes to the analyst; a confidence given as a percentage (40) is 40%, not 100%.
- *Rows sent to the model* applies to follow-ups and to the verdict check too; the check reads the held queries an analyst ran also with raw logs off.
- A held query approved by two analysts at once is sent to the source once. A spent query budget leaves all four turns of the verdict; two verdicts in one reply: the second is not taken in place of the one sent back. The investigation in progress is shown while Redis is down.
- Two quick actions (approving with a double click, taking two alarms out of a case) ended in "changed by someone else": the second went out on the version the first had just changed. One at a time now.
- A date with a year of five digits in the time range broke the page of the list, and the menu led back to it.
- *Show analysis* of an investigation that failed or was stopped said *Completed* on the agent, and *Failed* when an analyst had stopped it.
- **Closing as a duplicate** offered an alarm of another customer when two sources had an incident with the same number, and the closure was refused; the original is searched in the alarm's organization, by its exact reference first.
- Investigation: *Stop* stays off once pressed (a second press added a second entry to the timeline); the note under a verdict said that the approval also sends tags, it sends the comment only; the buttons of a held query touched each other.
- Time range: a date chosen under *Date range* showed an empty field under *Date and time* and applied from 01:00; *Yesterday* was an hour off when the clock changes.
- Lists: emptying the search box (its cross included) left the list filtered; Ctrl or Cmd and a click on a title opened it in the same tab.
- Selection of alarms or cases and organization pools: the error of an action stayed in the dialog opened next; closing cases left the figures above the list as before for up to 30 seconds.
- **Selecting one alarm** said "Close 1 alarms"; entity types of the sources without a label (DNS domain, registry key, e-mail...) showed their internal name.
- **Account on a phone:** labels and fields overlapped and the page ran past the screen. **Case list** in a narrow window: the name keeps a readable width. **Case tree** in English: the time overlapped *Take out*; narrow windows leave room for the titles.
- **Search of the case list:** an address, a host with its domain, a hash or an alarm's reference found nothing, the digits of a host name matched the case with that number (`DC01` listed CASE-1), `_` and `%` were wildcards, and a hash made of many digits gave an internal error.
- The problem of a failing connector stayed open for ever in the service status when the connector was turned off, turned off and on again, or deleted.
- After a large import the grouping held the scheduler for minutes: connectors were not read and updates to the sources not sent meanwhile. It now stops after 15 seconds and goes on at the next pass.
- **Slow import and grouping with thousands of alarms:** for each new alarm the keys of every entity of the period were computed again. They are stored and indexed (10,000 alarms: 7 times faster duplicates, 3 times faster grouping). Migration **0043**, which writes the entities table again: seconds on a small installation.
- The band above the cases counted fewer cases *to verify* than the list: those confirmed that new alarms joined were missing.
- The severity, the number of alarms and the name of a case did not change when one of its alarms was closed as a duplicate, reopened from it or separated from its series.
- Detection tuning: a detection with a title over 300 characters failed at every hourly scan, after asking the model for its proposal each time.
- The agent never got the analysts' closing notes of the known false positives of a rule: they were read from the wrong place.
- The severity and the time window of a case did not follow its alarms when the source changed them: a case stayed *Low* with a critical alarm in it.
- **Two analysts acting on selections with alarms in common, or one while the source updated the same alarms,** could block each other: one got "The database is not reachable" and lost the whole action, or the import failed. They wait in turn now.
- **A detection that repeats more than 15 times was no longer one series:** its own occurrences made its account or host a "hub", and every further one became an alarm to investigate. A series counts once.
- **A reopened alarm was *Stalled* at once,** and released from its owner within 5 minutes where the automatic release is on: the time it was closed counted. The same for an alarm that takes the owner of its case.
- A case changed by an analyst (an alarm taken out or added, a merge) was not marked *manual*: the change was lost before it was saved.
- **Cases missing from every view to decide:** a closed case with an alarm reopened, added or merged into it kept its closed lead, so it was in *Open* only, with no action possible. An open alarm leads it now. A case whose last alarm is closed keeps its lead, and so its verdict.
- Audit log: a change to an organization's AI analysis settings said *organization*, not which one.
- Audit log on a narrow window: the object was cut in pieces of a few letters.
- Guardrails on a narrow window: the header of the interventions covered the one of the state.
- *Settings › General*: the two stalled ownership fields had no space between them.
- *Settings › General*: turning the stalled warning off with an automatic release set was refused, on a field that could not be changed, and the error was in English.
- A user's own name changed in *Users* stayed the old one in the sidebar; the state of an organization is worded the same in its form.
- Clearing a number field of *Settings › General* (stalled ownership) or of a source (*First import*) saved 0, which turned the control off or read nothing back; the context window of a model showed 0. A cleared field shows its value again, as in the other settings.
- An organization's address with a tab the user may not open (or that does not exist) showed an error or an empty page: it opens the overview.
- Platform status: the database's migration was always in English.
- Audit log: the action was wrapped on up to three lines beside an empty column.
- In Italian, a limit of whole millions of tokens was written in English (*1.000.000 tokens*).
- The hours after which ownership is stalled or released changed without an audit record.
- Guardrails of the platform: a default lowered by an enforced maximum was shown as changed there, with a *Restore default* that did nothing, and a tenant's value the platform's rules override was listed as different.
- A prompt being written was shown to the next user who signed in in the same tab, also of another tenant.
- **AI analysis settings being written were lost** when the same level was changed elsewhere (the Guardrails page in another tab, another administrator): the page takes the new values and keeps the fields being changed, also after a conflict.
- An open guardrail showed the old value in its field, next to the new one in the row, after a change at the level above.
- **Guardrails of the cases fixed by the AI analysis page:** customizing *Duplicates and cases* also stored *Alarms per case* and *Shared values* at that level, which then no longer followed the tenant or the platform and could not be restored from that page.
- **Allowed tables could still be got around** in KQL (nested parentheses, `partition … { }`, `make-graph … with`, quoted names with spaces, `arg("")`), SPL (`tstats append=t`, `union datamodel`, `startdaysago=`) and UDM (backtick strings). KQL sources are now read with their parentheses matched, SPL commands come from a list of allowed ones; what cannot be named is held.
- **Investigations that never ended:** with automatic approval and a case alarm the verdict did not link, each approval started another investigation. An investigation is no longer asked again about alarms it was already given; a case with more alarms than the limit is assessed a part at a time.
- The verdict's page told Nexum to take out of the case also the alarms the analyst had not touched, so the guardrail *Alarms the verdict left out* had no effect when off.
- Automatic investigations: many alarms left out (automatic analysis off, a rule) no longer keep those of other organizations waiting.
- A number field cleared and confirmed kept its last digit.
- Guardrails: two people changing the same one no longer overwrite each other in silence; platform changes are audited with their real values; a value above the platform's own maximum is refused.
- The journal of a duplicate said "within 24 hours" whatever the duplicate window set.
- **The list of allowed tables could be got around** by a second KQL statement, `in (Table)`, a quoted table name, a UDM search without an event type or with `OR`, an SPL search with `index=a OR ...` or a command in brackets; and a time written in an SPL search replaced the period checked against the limit. These forms are now refused, or held for an analyst when a list is set. Without a list, UDM and SPL searches run as before.
- **Two sentences written without the space ("...shown.The...") were reported as an invented domain** by the verdict check: a domain is one only with a real top-level domain (`app/investigation/tlds.txt`) or an internal ending.
- **Tens of seconds lost before the verdict check:** its fixed rules also made a comparison whose result is not used, on every row of the investigation (33 s to 0.4 s on 27 steps), and kept the worker from its other runs meanwhile. Same results.
- **The verdict check reported statements that its own reason confirmed:** the checker now closes each with a finding, and Nexum discards those the data shows. The two times of an alarm (first event, when it was raised) are not an error, and a long reason is no longer cut in the middle of a word.
- **A model missing from the provider's list can be used:** *Another model…* takes its name (Mistral 5 Nano and Flash, in preview), the connection test asks the model instead of the list, and Mistral's list no longer hides models it does not mark as calling tools.
- **Verdicts without the comment for the source,** and so without the correction after the check: a comment given as plain text, with line breaks or outside `source_update` was thrown away and asked for again until the verdict's turns ran out. It is read in any of these forms, and a verdict sent back (a missing part, the issues of the check) keeps what it already had.
- **The timeline of an alarm did not show the decisions on its investigation:** verdict approved or rejected (with the reason), investigation or follow-up requested, stopped, held query authorized or dismissed and update sent again were in the audit log only. They are entries now, those already made included (migration **0039**).
- **Empty rows in the timeline:** update sent or not sent to the source, repetition, separation from the series, owner taken from the case and return to the queue had no text.
- **The verdict check reported what an alarm itself says** (hosts, ports, source address) because no query repeated it, and interpretations worded as such: its prompt now counts both as supported.
- **The verdict check did not see what the agent had read,** and reported true values as absent: a query keeps 50 rows (were 20) and the checker gets them all, the steps the verdict cites always come first, and a step is no longer cut in the middle. Without raw logs, it gets the frequent values the agent was given (it had nothing).
- **Server errors on values that cannot be stored:** a null character in a pasted log, a number out of range, a tampered page cursor or a provider that is not an id answered 500; each is now refused with its reason.
- **A model, Mentis or source address with a mistake in the port, or a key with a character that cannot be sent,** gave a server error in the connection test and ended the investigations with an internal error; the address is now checked when it is saved and the test says what is wrong.
- A double click on *Add note* or *Create source* could answer with a server error, though nothing was written twice: the second request now waits and gets the first one's answer.
- An alarm with a long reference and title could not be taken, closed or investigated (its audit record did not fit).
- A withdrawn invitation left a user that could neither be enabled nor invited again, with the e-mail taken: *Enable* now puts the user back among the invited, for a new link (the old one stays dead).
- Six errors had no text of their own and showed in English in the Italian interface.
- **The token of an invitation was in the web server's access log** (the page asked who is invited with the token in the address): it goes in the body of the request, as for the password reset.
- Database: the unique constraint of `case_exclusions` has the same name in the models and in the migrations (a test compares them now); going back before migration 0042 gives the alarms raised by a rule their source's severity again.
- A held query that an analyst authorized and that then failed at the source left no audit record.

### Fixed

- **Pieces of the model's call format in an investigation** (a question that began with `<parameter name="question_1">`), and the questions lost with it: a list given one item at a time, or an argument written inside another one, is now read where it belongs, for every tool (`ai/tool_args.py`).

### Changed

- **Headings of the alarm and case tables:** a closed row, lower and slightly lighter than the rows, with lines between the columns that meet the ones above and below; more space under the search bar.

### Added

- **Selection in the case list**, as in the alarm queue: investigate (the lead alarms), assign or close several cases at once (all their open alarms; `POST /api/v1/cases/bulk`). A case is acted on whole or skipped. The headings of the two lists are *Alarm name* and *Case name*.

### Fixed

- An analyst who may not assign to others could not assign a selection to themself: every alarm was skipped. It now takes them.

### Changed

- **The comment for the source is a short report:** outcome, reconstruction, assessment and recommended actions, in prose with bold titles, instead of one block of text. The structure is in the prompt `tool.propose_verdict`, so it can be edited; a tenant that customized that prompt keeps its own text. What a verdict lacks is asked for again in the words of the prompt too. Splunk and Google SecOps get the comment without Markdown signs.
- **Verdict card:** more space between the category and severity and the reasons under them; a taller box to edit the comment.

### Fixed

- Texts of a verdict with a piece of the tool call at the end (`", "steps": [6, 13]}`), and the severity's reason cut in the middle of a word.

### Fixed

- **Correlation in an investigation (`related_alarms`) missed alarms:** it compared names letter by letter, so `p.bianchi` did not find `p.bianchi@acme.it`, nor `WS-12` `ws-12.corp.local`, and the agent read *no other alarm*. It now matches the short and the full name, as the cases do (`cases/keys.py`, `written_as`); an alarm with the value twice is listed once.
- **A correlation step that found nothing opened empty:** it now says what was looked for and over how many days; one that found alarms lists them with severity, state, time and link.

### Added

- **View *Investigation failed*** (alarms and cases, `view=failed`): the open ones whose latest investigation failed or was stopped. *Requires analyst* now lists only investigations that ended with a verdict.

### Fixed

- **Counts of the views:** the *View* menu follows every filter (severity, source, period, search), not the organization only, in both lists; *All* has its count in the alarm queue too. The severity menu of *Stalled* no longer shows 0.
- *Investigation in progress* no longer lists closed alarms and cases.

### Changed

- **Alarm and case lists:** every heading is centred, the title's too (titles stay on the left); a taller search bar.
- **The case's alarms and entities are trees** (dashed branches, opened by a click): phase of the attack › alarms, the same ones together › role and duplicates, with how many are to verify on every phase; type › entity › its alarms. An alarm is in its first tactic's phase only, the others are written beside it. On a phone, state, place in the case and *Take out* are under the alarm. *On approval* names the first six references; *Window* is no longer cut. (`Tree`, `CaseAlarmTree`, `CaseEntityTree`, `chain.ts`)
- **Sorting by the column headings** in the alarm queue and the case list (a click sorts, another one reverses); the *Sort by* menu is gone. `sort` takes a column (`title`, `-title`; default `-severity`) in `GET /api/v1/alarms` and `/cases`, with one shared order (`services/list_order.py`, `SortHeader`). Empty values are last in both directions. *Age* sorts by the time shown (the source's, else the arrival). Saved queues with the former orders are read as `-severity` and `age`.
- **The alarm queue and the case list are one interface:** same band of figures (the cases opened per hour now too), filters (source for the cases), sort order (priority or newest), counts in the menus, row with the filtered total and *Clear filters*, time of the last refresh and footer with *Load more*. The parts are shared components (`ListTrend`, `ListParts`).
- **Lists more compact:** narrower columns with a thin line between their headings; short columns centred, titles from the left.
- **Case column in the alarm queue:** the case an alarm is in (link; a dash when none) has its own column, no longer in the small text under the title. On a laptop the queues use the side margins.
- **The case in an alarm's verdict:** beside the category and the severity, the case the alarm is in (link, number of alarms); the note under the verdict lists the incidents the approval updates (`#1199, #1198, #1218`), on the case page too, following the alarms chosen there.
- **Comment for the source without the investigation's reference numbers** (`[1, 2]`): nobody can look them up in the source.
- **A rejection starts a new investigation, led by its reason** (*Investigation 3 of 3* in the selector; the rejected one stays as it was)**:** new classification with the reason and what was rejected in it (each point becomes a question), Mentis asked about the reason first and again before the verdict, the full number of queries spent on it point by point, and a verdict that says what was found for each point. New prompts *Rejected verdict: new classification* and *Rejected verdict* (questions to Mentis), editable as the others.
- **Queries of its own for every run:** a rejection or a request on an investigation that had used its queries could not look at anything (every query was held, `query_budget_spent`) and wrote the verdict again in other words. A rejection now has the investigation's number, a request its own setting *Queries per follow-up request* (default 10).

### Fixed

- **Back to the list with its filters:** the breadcrumb of an alarm or a case and the menu opened the list without the organization, pool and other filters chosen. They return to the list as it was left in that tab (view, filters, search), or, for the alarms, as saved on the account.
- **Alarms on a busy host not grouped at arrival:** the hub threshold (15 alarms) counted the alarms of `max_age_days` (7 days), so a server with a few alarms a day never formed a case until an investigation linked them. It counts those within `idle_hours` (24) of the alarm.
- **No verdict from nothing:** a request or a rejection whose queries were all refused or failed ends as *Follow-up not carried out* (`no_new_data`), and a request leaves the verdict before it standing. A verdict whose queries all wait for an analyst says so.
- **Verdict check:** the pieces of evidence that cite no step with data are one line, not one each.

### Fixed

- **Queries on the wrong period:** a query with a time that counts from now (`ago()`, `now()`, SPL's `earliest=-4h`) read the last hours instead of the alarm's, found nothing, and the verdict said nothing had happened. It is now refused (`relative_time`) and the agent sends it again with its period in `start` and `end`; the connectors say what is relative in their language (`relative_time`). A verdict says nothing was found only of the period its queries covered.
- **Verdict check: alarms reported as not existing.** The checker did not get the other alarms the investigation knows from the start (chain candidates, the case, known false positives), nor the period of each query, nor the steps left out for length: it gets them now. It no longer reports the confidence's number or statements that are only incomplete.
- **Wrong intervals between alarms** ("6 hours and 37 minutes" for 6 h 47 min): Nexum computes how long before or after the alarm each other alarm happened (`from_this_alarm`) and the agent quotes it. Related alarms carry the time of their events, not only the time they were imported.

### Fixed

- **Models could not be added, edited or switched off in Settings › AI analysis:** *Save* in the model's dialog reloaded the page on the *General* tab and saved nothing. The dialog's form was inside the form of the settings, and browsers never hand such a submission to the page. Dialogs are now placed outside the page's content (`Modal`), and what they submit never reaches the form behind.
- **A default model that is switched off is shown by its name** (*inactive*) instead of *Model no longer available*, which stays for a deleted one.

### Fixed

- **Every follow-up request failed with a server error in Docker:** recognising the language of the request unpacks a 68 MB model in `/tmp`, and the worker had 64 MB there ("No space left on device"). The worker now has 256 MB (`NEXUM_WORKER_TMP_SIZE`) and loads the model once, one load at a time. If the recognition ever fails, the request goes on in the analyst's own language and `ai.language.failed` is logged. CI runs the recognition inside the worker container.
- **Server errors of a run name the error:** the notice and the request in the screening give its type and the run, to look up in the log. On a phone the details of a step fit the screen instead of being cut by the table.

### Changed

- **An analyst always approves after a request:** with automatic approval on, the verdict that answers an analyst's follow-up or rejection is never approved on its own, nor is any new verdict whose outcome differs from the one the alarm had before.

### Fixed

- **A follow-up that fails no longer hides the verdict:** the verdict it was to continue stays in the band, with its answers, and can still be approved or rejected; a notice says why the follow-up failed, with the request and *Try again*. The request is listed in the screening from the moment it is sent (waiting, in progress, error), and *Ask the agent* stays available. Queues and counters follow the verdict that stands (`app/ai/standing.py`); a request sent again after it failed is one question. Migration **0038** (stored follow-ups).

### Added

- **The passage behind each Mentis source:** a source number in the classification, the verdict, the answers and the source lists opens a card (pointer over it, click or tap to keep it open) with the document, its version, page and section, and the text Mentis answered from. The passages are stored on the investigation's steps (`citations`), for the analyst only: what the model reads does not change. Investigations from before show the number only.

### Changed

- **Steps and sources told apart:** the prompts *Investigation agent* and *Verdict proposal* ask for steps in words (step 3) and keep [1] for the sources of the organization's knowledge.

### Fixed

- **One numbering of the sources per investigation:** a follow-up started again from [1], so a number could stand for two documents; it now goes on from the earlier runs. Page labels as Mentis writes them (*Page 4*, *Sheet Hosts*) are no longer shown as "p. Page 4".

### Added

- **Prompts editable by the administrators, with versions** (*AI analysis › Prompts*, platform and tenant): every text sent to the language models and to Mentis (classification, investigation agent, follow-up, rejected verdict, verdict check, guidance by category, questions to Mentis, descriptions of the agent's tools) is data, no longer code. Versions with author, date and note; word-by-word comparison; restore; full preview; a notice when the text a customization started from has changed. The security rules are shown and always added; tool names and fields stay in the code. The originals ship as text files (`app/ai/prompts/defaults`) and are the texts used until now. Each run records the customized prompts it used (`ai_runs.prompts`), shown under the model. Table `prompt_versions`, append-only for the application (migration **0037**); audit `ai.prompt.saved`, `ai.prompt.activated`.
- **Time of the analysis in the verdict:** the verdict card (alarm and case) shows when the investigation was completed and how long it took; before, the time was only in the *Investigation* and *Attack graph* tabs.

### Changed

- **Organization filter:** search on top, pools before the organizations, *New pool* always in view; the pool dialog has a search, *Select all* and a counter. In `components/OrganizationFilter.tsx`.
- **Counters follow the organization filter:** the bands above Alarms and Cases and the counts in the *View* menu count only the selected organization or pool (`organization_id` on `/alarms/counts`, `/alarms/trend`, `/cases/counts`, `/cases/trend`). The badges in the side menu stay the total.

### Fixed

- **Bulk assign to a colleague:** the dialog called an endpoint that does not exist and listed only *me*; the right one was unreachable too (read as an alarm's id). It now uses `GET /api/v1/alarms/assignable`, with the organization of the selected alarms (no organization filter needed).

### Fixed

- **Organization pools:** with a pool selected, opening or reloading a queue asked for every organization until the pools were loaded, and kept showing them under the pool's name; the queues now wait for the pool. Editing a pool always failed (its `version` was not sent). An edited pool reloads the queue; a pool that no longer exists is dropped from the filter and from the saved queue state; deleting asks for confirmation, confirms with a message and leaves another active filter alone; *Clear filters* and the filtered count include the pool. Pool rows in the menu look like the other rows, and the filter button is short again (*All*), so the toolbar stays on one line. Shared code in `components/pools.ts`.
- **Dialogs:** the focus goes to the first field, not to the close button, and no longer moves when the page behind refreshes.
- **Saved queue state:** the *Stalled* view is saved like the others (it was refused).

### Added

- **Organization pools:** an analyst can save a personal, named set of organizations in the organization filter (alarms and cases) and view them at once. Per-user, stored server-side (`organization_pools`, migration **0036**; CRUD under `/api/v1/account/pools`); the queues accept several `organization_id`, and the alarm queue keeps the chosen pool in its saved state.

### Added

- **Cases page aligned with the alarm queue:** a widgets band (open cases by severity, to verify, opened and confirmed in 24 h, `GET /api/v1/cases/trend`), severity and organization filters, and a full-width search (case number, subjects, organization) with the time range. `GET /api/v1/cases` now accepts `severity`, `organization_id`, `q`, `from`/`to`.
- **Bulk actions on the alarm queue:** with alarms selected, *Investigate*, *Assign* and *Close* act on all at once (`POST /api/v1/alarms/bulk`, up to 100; `{done, skipped}` with a per-alarm reason). Bulk close takes one outcome and note; bulk assign lists the organization's handlers (`GET /api/v1/alarms/assignable`).
- **Stalled ownership:** a *Stalled* queue view and a quiet "idle Nh" marker for alarms taken in charge but left untouched past the tenant's `stalled_warn_hours` (default 4; 0 = off), tracked by `owner_active_at`. Optional automatic release back to the queue after `stalled_release_hours` (default 0 = never) via the scheduler job `release_stalled_alarms`. Tenant settings page gains a *Stalled ownership* group. Migration **0035**.

### Added

- **Investigations in parallel** (Platform › AI analysis › Enforced rules, default 2): AI investigations running at once on the whole platform, whatever the number of workers; the others wait in the queue.
- **Time range in the alarm queue**, as in a SIEM: at the end of the search row, presets, relative (last n minutes/hours/days), date range, date and time range. Filters on the source's creation time, else the arrival (`from`/`to` on the queue and severity counts, migration **0034** index `ix_alarms_detected`); relative ranges are kept with the saved queue state.

### Changed

- **No daily token limit by default:** `tokens_per_day` and the platform maximum default to 0, which means no limit (the model is the organization's own). A level with an explicit value keeps it; a platform maximum other than 0 caps every level.
- **Account page rebuilt** as one column of setting rows (Profile, Interface, Security, Active sessions); the password form opens in its row, compact, with the rules checked as typed and the mismatch shown under the field. Split into `pages/account/`.
- **Alarm queue toolbar:** the search has its own row under the filters, as wide as the queue; the filter rows fit on one line.
- **Filter menus:** the selected item is bold, without the accent bar on the left.

### Fixed (review round 3)

- **Verdict checker and raw logs:** the checker model gets log rows only when the organization allows raw logs (before, rows reached it anyway); alarm, verdict and evidence are framed as data, not instructions, for the checker and the investigation model (alarm context and Mentis answers too).
- **Investigation agent:** query rows are cut to fit one tool result as valid JSON, with `rows_shown` and a note (before, the JSON was cut mid-text); the default window follows the alarm's events (a day around them, never past now) and the context gives the current UTC time; `window_too_long` tells the model to narrow and retry; identical queries (same text and window) are answered from the earlier step, not run again; refused queries count as failures; when the turns run out after a verdict was proposed, that verdict is kept (no `no_result`); at the verdict, the Mentis answers still due share one deadline (10 min) and the whole-picture answer comes first. Splunk error text (`messages[].text`) shown.
- **System status:** without a model AI is *off* unless automatic investigations need one (it no longer degraded the tenant forever); AI usage within the user's organizations; tokens today in the AI header; *Unreachable* for failing platform components; sources tile without disabled sources; only work waiting too long degrades the overall state; outbound failures dated by `failed_at` (migration **0033**, with an index on integration and status).
- **AI settings:** only changed sections are saved (limits checked on those); *Restore* shows the inherited values; a gone or disabled provider is shown as unavailable, not *No provider*; the Mentis key is sent only when Mentis is customized; numbers can be cleared while typing (`IntInput`); keyboard navigation of the sub-tabs.
- **Cases:** *To verify* count excludes the lead and the view is not AI-gated; closing a case's lead re-leads the case; a dissolved case page goes to the former lead; *Take out* works on the lead; lists refresh after alarm actions.
- **Alarm page:** Enter in the duplicate field runs the lookup; resend of a source update or playbook needs the permission (and not while pending); follow-up only when the alarm can be acted on; the selection clears after a bulk update; one idempotency key per journal text.
- **Admin:** confirmation on reset MFA, disable user, suspend tenant; *Withdraw invitation* for invited users; tenants list refreshes after inviting an admin; connector field errors name the field; organization names trimmed (at least 2 characters, `invalid_organization_name`); Sentinel `cloud` and `tenant_id` bind the stored secret; audit labels for every audited event (test).
- **Plugins:** SOAR webhook and SecOps SOAR take a 2xx with an empty or non-JSON body as a success (never "Send again" on a playbook that started); changing a URL field's path asks for the secret again; Splunk SOAR `source_data_identifier` is unique per alarm; queued playbooks are not sent through a plugin type that was turned off; Defender filters open alerts at the source; Entra ID risky users marks a cut list.
- **UI:** step table scrolls on narrow screens with striped rows; summary grid 6/3/2 columns; side panel padding; sub-tabs scroll under 900 px; focus rings outside the hover media query.
- **Simulator:** KQL emulator rewritten as a package (`simulator/kql/`): lexer and parser, the operators and functions the agent uses, schema-aware errors (400 instead of 500); shared quote-aware pipe splitter for KQL and SPL; 91 tests (`tests/test_kql_emulator.py`).

### Security

- **Secrets go only to the address they were saved with.** A Mentis API key applies only to the URL stored with it: a tenant or organization that sets another Mentis URL without its own key gets no key (before, the platform's key was sent to that URL, every investigation and on *Test*), the Mentis test never pairs a typed address with a stored key, and saving a new URL over a stored key asks for the key again (`mentis_key_required`). A language model provider's stored key is used only with its own kind and endpoint: *Load models* with another endpoint gets no stored key, and changing the endpoint asks for the key again (`provider_key_required`).
- **Outbound requests to administrator-typed addresses are checked** (`app.core.outbound`): model servers, Mentis and connector REST addresses (Splunk) are resolved once, refused when they point to loopback, link-local (cloud metadata), multicast, reserved addresses or Nexum's own services, and called on the checked address (DNS rebinding cannot swap it). Private networks stay allowed (self-hosted models, on-premise SIEMs).
- **KQL read-only guard reads the query as KQL does** (`connectors/sentinel/kql.py`): string literals (all forms) are blanked and comments removed before the checks, so `"//"` in a string no longer hides `union workspace(...)`; subqueries (`in (T | …)`, `toscalar(T | …)`), `join hint.*` and union operands are counted as tables (the organization's allowed tables apply); `union *` and wildcard tables are refused; `search`/`find` refused. SPL: macros are refused (a macro can expand to any search).
- **Integrations follow the organization scope:** a user limited to some organizations can no longer list or act on another organization's integrations (404).
- **A series of duplicates stays within one organization and one level:** closing as a duplicate of another organization's alarm, of an occurrence, or closing a series' original as a duplicate is refused; occurrences and their counts are read within the alarm's organization, and the original's reference only within the user's scope.
- **The client address cannot be chosen by the client:** the web container believes `X-Forwarded-For` only from a proxy on the host or a private network and sends the API exactly one address (before, a spoofed header bypassed the sign-in rate limit and was written to the audit log).

### Added
- **Design: case model for 0.9** (`docs/DESIGN.md`, *Cases: grouped at arrival, confirmed by the analyst*): grouping by entity at arrival with time windows on the event time and caps, investigation on the case, one verdict per case applied only to the alarms the analyst confirmed, merge proposals, new settings. Approved by the owner; not implemented yet.
- **Google Security Operations (Chronicle) as a source** (`connectors/secops/`): cases imported through the Chronicle API with the involved entities of their alerts, UDM search for the investigation (*not a UDM search* for other languages; event types as tables), schema of event types and fields, approved comments (once) and closing of duplicates. Service account JSON key, token by signed JWT (no Google client library). Emulated in the source simulator (`simulator/secops.py`, UDM search subset `simulator/udm.py`); `mssp-multi` gains Energia Nord on SecOps. The connector contract gains `simulator_placeholders`.
- **Splunk Enterprise Security as a source** (`connectors/splunk/`): notables imported with their review state and entities, SPL queries for the investigation (read-only guard: named indexes, no writing or external commands; *not an SPL query* for other languages), schema of indexes and fields, approved comments (once) and closing of duplicates through `notable_update`. Emulated in the source simulator (`simulator/splunk.py`, SPL subset `simulator/spl.py`), new scenario `mssp-multi` (Sentinel and Splunk). The connector contract gains `simulator_key` (the setting naming the scenario source), so `sim load` no longer has Sentinel settings hard-coded.
- **Reasoning setting of a provider** (OpenAI, Azure OpenAI, OpenAI-compatible): *Model default* (nothing sent, as before), *Off*, *Low*, *Medium*, *High*, sent as `reasoning_effort` (`none` for Off), the field OpenAI, Ollama, llama.cpp and vLLM read. A local reasoning model (Qwen3.5 on Ollama) set to Off answers at once instead of writing thousands of tokens of thinking first (which slowed every step and could use up the reply's tokens). Migration 0025.
- **Verdict check** (as Mentis's answer check): rules without a model (addresses, e-mails, hashes, URLs, domains and paths in the verdict that are in no step or alarm, read by Mentis's value check copied unchanged; a verdict naming none of the main alarm's entities) and a checker model (does the verdict assess the main alarm, which statements no step supports). Setting *AI analysis › Verdict check*: *Warn* (default), *Block* (sent back to the model once, then approving needs an acknowledgement), *Off*; checker model selectable. A flagged verdict is never approved automatically. Shown under the verdict.
- **The model that answered**, under what it wrote: *Model: provider · model* under the verdict in the AI band, under the classification and under the screening (each model once when follow-ups used another). Recorded on the run when the investigation starts (`provider_name`, `model`); migration 0024 fills existing runs from their language model requests.
- **Context window of the model.** Nexum keeps each turn within the provider's *context window*: when the conversation would not fit, the oldest results are summarised (the AI band and the screening name the steps: the verdict rests on the summaries); when even that is not enough, the investigation stops with `context_exceeded` instead of the model reading a conversation cut short by its server. A reply that used the whole window is flagged too. Events `ai.context.shortened|exceeded|truncated`.
- **Context window read from the provider** when the model is chosen (as in Mentis): from the model list (Anthropic, vLLM, SGLang) or from Ollama (`/api/show`: the context set on the model, or the model's maximum with a warning to enter the value Ollama uses); otherwise the default stays and the form says to check it.
- **Investigation duration:** the *Investigation* tab shows how long the investigation worked, after its date (each run from start to end, follow-ups added; time in the queue and between requests not counted).
- **Investigation tab:** a green check next to *Classification* and *Screening* when they are done, and a warning triangle with *Provisional* while the classification is the first reading (the icons of Mentis's chat).
- **Severity in the verdict.** The verdict says whether the alarm's severity is confirmed, raised or lowered, and why; shown with the category in the AI band (the alarm's severity does not change). The classification no longer proposes a severity.
- **Attack graph.** A tab between *Investigation* and *Timeline*: what happened, hour by hour, as events of the verdict (confirmed, suspected, hypotheses ruled out), each linking to the step that shows it, with arrows between events that share an account, host or address. Events must cite a step; *confirmed* only with data. When there is nothing to draw, the tab says why.
- **Cases as attack chains**: the investigation links the alarms of one threat (the steps of one chain, like Sentinel's multistage incidents) among candidates Nexum prepares by rules (open alarms of the same organization within the window, not duplicates, sharing an account, a host or a public address; hub values excluded): the verdict tool gets `chain` (the linked candidates and the role of each) and the case is created or extended when the investigation ends. A case is named after its entities (*Alarms correlated on a.ferri@… and BO-WS-0114*, reference `CASE-n`), with the MITRE tactics in time order; its verdict, state and owner are those of its lead alarm (the one whose investigation built it). Migration 0018 removes the cases formed at import by the previous version.
- **Duplicates** by a fixed rule at import (same detection, same entity, within 24 hours): the alarm shows *Duplicate of #n*, joins the case of the alarm it repeats, is not investigated on its own, and is closed as a duplicate when the verdict of that alarm is approved, on the source too (Sentinel: closed as *Undetermined* with the reason; capability `push_close`, emulated by the simulator). `python -m app.cli find-duplicates` marks the duplicates among alarms imported before. Events `alarm.duplicate.detected|failed|closed`, `case.chain.failed`.
- Settings section *Correlation*: duplicates on or off, chains on or off, window of the chain candidates, verdict to the whole case.
- **Detection tuning** (backend): detections with repeated false positives get a proposal (values in common, exclusion for the rule drafted by the language model or from the values); the investigation sees the recent confirmed false positives of the same detection. Settings section *Detection tuning* (minimum false positives, window). The page is not in the menu for now: proposals will be shown in a future *Reports* section (API `GET /api/v1/tuning`).
- **SOAR playbooks** (type `soar`, Nexum only): Microsoft Sentinel playbooks, Splunk SOAR, Cortex XSOAR, Google SecOps SOAR and a generic webhook. In the *Verdict* tab the analyst picks a playbook, confirms and follows its start (link to the run, *Start again* after a failure). Through the outbox (kind `playbook_run`, migration 0016), started once and never retried on its own; permission `playbook.run`; setting *SOAR playbooks* (on by default) turns starts off per platform, tenant or organization; audit, journal and platform event. The contract gains actions (`act`, `write_posts`) for SOAR plugins only. Plugin config fields can be multi-line.
- **Threat intelligence integrations** (type `threat_intel`, Nexum only): **VirusTotal** (reputation of an IP, domain, file hash or URL) and **OpenCTI** (observable with score, labels, source, indicators and reports; indicators matching a value). Read only, configured like the other integrations; the investigation uses them through `integration_lookup` and is told never to send internal addresses or names. No simulator emulation yet (as for the other integration plugins).
- Alarm queue: an **AI verdict** column (where the latest investigation stands, with the outcome or the open questions; — when never investigated) and an **ID** column (the alarm's id in its source) between severity and alarm, and a selection to **start the investigation** of several alarms at once (up to 100; `POST /api/v1/investigations/bulk`; alarms with an AI run already going on are skipped and counted).
- **Integrations** of an organization (ticketing, EDR, identity), ported from Mentis with the same code: the contract, guarded HTTP client, discovery and configuration schema, and the same plugins (ServiceNow, Jira, CrowdStrike, Microsoft Defender for Endpoint, Trend Vision One, Microsoft Entra ID) in `plugins/`. *Organizations › Integrations*: add, edit, Test, Try a lookup, turn off, delete; *Platform › Integrations*: the types Tenant Admins may use, private network addresses. The investigation reads them with the tool `integration_lookup`; each read is a `lookup` step in the trace with the records and their links. Migration `0015`.
- Investigations: **Stop** on the run in progress (a queued run ends at once, a running one within seconds; audited `investigation.stopped`), and what the run is doing now with the time elapsed (*model*, *waiting for Mentis*, *query on the source*). After a failure, stop or interruption the trace offers *Start again*.
- Model and Mentis text in the trace and the detailed analysis is rendered as markdown (headings, lists, tables).
- Trace: what Mentis said is shown inside the step it belongs to (closed by default, with question and sources): in the classification, in the screening step that raised the question, and the enrichment of what emerged inside the verdict.

### Changed
- AI analysis settings (tenant, organization, platform) reorganized: groups as sub-tabs, every section a list of rows (setting | control) with its source on the right, one save bar for all changes.
- System status covers the whole stack: Nexum platform, sources, every AI model in use (a missing model shows as not configured instead of disappearing) and Mentis, integrations, processing (investigations, grouping, updates to the sources, playbooks, quarantine). New endpoint `GET /api/v1/status`, replacing `GET /api/v1/ai/usage`.
- Sidebar 30 px wider; the page keeps side margins (100 px from 1200 px wide, less on narrower windows).
- Mentis is each tenant's own connection: the platform Mentis (address and key) is no longer inherited by tenants, and is removed (migration 0031). A tenant without its own Mentis runs without it.
- The chain role in the verdict is a short kill chain stage label (1–4 words).
- **Case working screens for the 0.9 model:** *Cases* view *To verify* and *Composition* column; case page header with status and *Continues CASE-n*, alarms to verify in the properties bar; in the verdict band the **case alarms to verify** with the investigation's assessment and a checkbox each (approval confirms the checked ones, `case_alarms`); merge proposals on the overview (*Dismiss*, *Merge into CASE-n*); *In the case* column; *Take out* replaces *Detach*. Backend: an alarm the run did not assess stays to verify at approval unless the analyst checks it; merge proposals carry the other case's subjects.
- **Settings › AI analysis › Duplicates and cases** rebuilt for the 0.9 case model: full width, three groups (duplicates with their window; grouping into cases with entities, idle time, maximum age, IP window, alarms per case, hub threshold, candidates, closed case; case verdict on confirmed alarms); one field per row on phones. The retired *chain candidates window* and *the investigation links alarms into a case* are gone.
- **Cases grouped at arrival and confirmed by the analyst** (migration 0028; docs/DESIGN.md, *Cases: grouped at arrival*): a scheduler job (`group_alarms`, 15 s) groups each new alarm that shares an account, host or public IP (any form) with an open case or with open alarms of its organization into a case **to verify**, on the event time (24 h idle, 7 days max, 6 h for IPs, 30 alarms max, hubs excluded); a closed, old or full case is continued by a linked case (or reopened, setting); an alarm matching two cases joins one and merging is proposed, never done; a joining alarm takes the case owner. The case's investigation runs on its lead: a new alarm starts it (with automatic investigations), alarms arriving during a run are assessed together in one follow-up afterwards; automatic investigations skip alarms that are in a case and not its lead. The chain at the end of an investigation is now a proposal (alarms to verify, no longer a confirmed case); approving the lead's verdict confirms the case, confirms the linked alarms, takes out (and excludes) the assessed ones it left out, and sends the update only to the alarms it confirmed. New settings in `correlation` (`grouping`, `group_entities`, `idle_hours`, `max_age_days`, `ip_window_hours`, `max_alarms`, `hub_threshold`, `max_candidates`, `closed_case`, `duplicate_window_hours`); `chains` and `window_hours` retired. API: case `status`, `to_verify`, `continues`, `merge_proposals`, alarm `case_status`, view `to_verify`, `case_alarms` on approve, merge-proposal dismiss. New events `case.grouped`, `case.merge.proposed`, `case.merge.dismissed`, `case.confirmed`, `case.grouping.failed`.
- **Ask the agent** (*Chiedi all'agente*): the follow-up request box is now a panel with its header, like *Classification* and *Screening* (was *Request a follow-up*); shorter placeholder; on phones the field takes the full width and the button goes under it.
- **Sign-in takes you back to the queue as you left it.** The alarm queue's view, sort and filters are saved on the user's account on every change (`PUT /api/v1/account/alarm-queue`, `alarm_queue_state` in `/auth/me`, migration 0027) and sign-in opens the queue that way; first sign-in: the *Open* view. With AI use, sign-in no longer opens *Awaiting approval*, which looked like an empty queue when nothing awaited approval. A sign-in after the session ended on a page still stays on that page.
- **Investigation tab: classification and screening as separate panels.** Each phase has its own panel with a header bar (name at 13 px, no longer small capitals; date or step count on the right); the investigation's line above them is plain text; the screening table runs from edge to edge of its panel. The alarm page uses the page width of the other pages (up to 1560 px, was 1090 px), so the objective of a step is no longer cut short; screening columns rebalanced (*Source* 260 px for long table names, *Action* 120, *Result* 110, *In the verdict* 100).
- **Alarm state *In series*** (`in_series`, migration 0026): an occurrence of a series no longer shows *New*. It is not worked on its own and follows the series' first alarm; separated, it goes back to *New* (or *In charge* with an owner).
- **Investigation band phases:** a phase already passed is grey with its check (no longer green, which read as "confirmed" while the classification is still under check); the current phase stands out, the next ones are faded.
- **Screening table: *In the verdict* column** (was *Questions*): the questions a step answers and its evidence on one line (*Q1, Q4 · E2*), plain text; the *Result* column says only how the step went (the *evidence* tag under it is gone).

### Fixed
- Touch screens: a tapped row or button no longer stays highlighted (hover styles only where the pointer hovers); the filter "only" action is always visible on touch screens.
- Screening: striped rows (an open step's detail takes its row's shade), so steps open next to each other stay apart; any row lightens on hover.
- Last points of the review:
  - One lock order for cases and alarms (cases first, then alarms; `app/cases/locks.py`): grouping, chains, merge and approval can no longer deadlock each other.
  - Stale connectors: no successful run for three poll intervals marks the connector failing with a platform event (`check_stale_connectors`); an abandoned run counts as a failure.
  - Quarantine keeps a bad record once per connector, counting how many times it was read (migration 0032); a record read again no longer makes the run partial.
  - Settings errors name the section and field ("Where: Duplicates and cases › IP address window").
  - An unhandled error is answered by the request middleware: the 500 carries `X-Request-ID` and its log line the request context.
- Second review round (12 agents, every finding verified in the code):
  - AI runs: refused runs no longer count against the hourly limit (a steady load above it locked the tenant out); a Redis error no longer loses a finished run's result; a late result never overwrites a run ended as interrupted (`ai.run.result_discarded`); internal errors are logged with their stack (`ai.run.failed`); automatic runs are audited.
  - Investigation: an older verdict left open no longer blocks the case's assessment; a policy approval triggers the case follow-up; one answer can no longer close two questions; malformed list fields no longer crash the verdict; confidence exactly at the threshold is approved.
  - Cases: merge keeps the merged case's exclusions and open proposals.
  - Alarms: no hidden open occurrence when the series' first is closed during an import; duplicate detection only on new alarms, guarded; journal entries keep their order (migration 0030); release refused on a closed alarm.
  - Outbound: a playbook is never started twice after a worker crash (`unknown_outcome`); an unexpected error no longer leaves an update in sending forever; claimed-item writes are guarded; Splunk notables are paged by key (an offset could skip one reviewed meanwhile).
  - Settings: connector secrets must be entered again when the address they go to changes; SecOps region validated; integration saves have an atomic version check; the verdict-check provider is checked at save.
  - Accounts: wrong current passwords count toward the lockout and are rate limited; an admin cannot reset their own password or second factor; a locked account answers like a wrong password unless the password is right; reset links stop working after a password change or a disable; a user without a password cannot be made active.
  - Logging: unhandled errors are logged with the request context; database errors no longer write parameter values to the log; audited case events are logged once; `case.grouped` is not an audit event.
  - Simulator: Splunk comment markers are matched literally.
  - Frontend: queue and sidebar counts refresh after an approval or a start; the step list no longer scrolls back on every poll; 409 on approve/reject/stop/resend refreshes the run; dialog errors no longer carry over; case detach/merge refresh on a version conflict; correlation fields keep their constraints; a raw-logs value stored before the platform rule can be turned off; missing error translations.
- Bugfix round on the 0.9 case model (agent review): no follow-up loop when the model omits the chain; one active AI run per alarm (migration 0029); `min_severity` respected by case runs; an awaiting verdict is no longer replaced by an automatic follow-up (follow-up after the decision); an auto-approval failure no longer loses the verdict (`ai.auto_approval.failed`); approving a non-lead alarm no longer closes the case's duplicates; a case gets a new lead when its lead leaves or is closed (`case.lead.changed`); adding an alarm by hand can no longer steal it from another case; merge locks in order (no deadlock); grouping commits per alarm and locks the case; a chain no longer creates a one-alarm case; the owner journal records the real previous owner and the alarm is acknowledged; settings validation for empty grouping entities and the IP window; the saved queue state drops organizations and connectors outside the user's scope; index for alarms pending grouping.
- Frontend: the case alarms chosen at approval follow the verdict unless the analyst changed them (no stale choice), and the explicit take-out list is sent (`case_alarms_out`); case, cases and counts refresh when a run ends or a verdict is approved; translated case error codes, durations and plurals; whole-number settings fields no longer send 0 when cleared or decimals; a late queue-state save no longer overwrites a newer one.
- **Case page on phones:** the alarms and entities tables of the overview no longer squeeze the title into a column of single letters; on phones each row is stacked (time, ID, severity and state; title and role; tactic, *In the case* and *Take out*). Desktop unchanged.
- **Duplicates and cases use the event time, not the import time:** alarms fetched late (a backlog, a connector that was down) no longer look simultaneous; the duplicate window is a setting (`duplicate_window_hours`, default 24 h).
- **Correlation engine fixes** (`app/cases/keys.py`, `chains.py`, `duplicates.py`):
  - Accounts and hosts now match in any form: UPN, `DOMAIN\\name` and bare name; FQDN and short host name. Before, `adm.marino@org.it` and `ORG\\adm.marino` (or `srv01.corp.local` and `SRV01`) were different values, so related alarms were missed both as chain candidates and as duplicates. Case subjects count the forms of one account or host once.
  - Hub values are counted on every matching alarm. Before, the rows were cut at 500 (candidates) or 300 (duplicates) before counting, so a hub could pass and genuine candidates could be dropped at random.
  - With more than 15 candidates, those sharing more values and then the closest in time are kept; before, the 15 earliest, dropping the alarms nearest to the investigated one.
  - Turning the chain into a case locks and re-reads the alarms: an alarm closed, made a duplicate or joined to another case while the investigation ran is no longer pulled in, and two investigations ending together cannot form two cases for the same alarms or move an alarm between cases (conditional join, `version` bumped).
- **Closing the series' first alarm closes its occurrences** (as its duplicates, with journal and audit); before, only an approved verdict did.
- **Alarms imported together no longer repeat themselves:** among alarms created at the same instant the duplicate rule could pick the alarm itself, so the series' first ended up as its own duplicate and vanished from the queue. The first is now the earliest by creation then id, and a series stays one level deep. Migration 0026 repairs existing series.
- **A step that showed nothing is not evidence:** evidence and answers no longer cite refused, failed or held steps (dropped as unknown steps are); evidence left with no step is flagged by the verdict check (*Evidence E1 cites no step that showed data*).

- **Verdict band without *Details*.** The band holds what the decision needs (outcome, confidence, category and severity with their reasons, summary, verdict check, update for the source, who decided, playbooks). Each answer now sits under its question in the classification (an analyst's request: on its row of the screening), each piece of evidence on its screening step (*evidence* in the table, the finding at the top of the step's detail). The detailed analysis, the recommended actions (already in the comment) and the verdict's sources (already in the classification and on the Mentis steps) are no longer repeated.
- **Classification mark follows the screening:** *Under check* (clock) while the screening or a follow-up runs, *Done* (green check) once the verdict has answered its questions.
- **Classification: what Mentis gave is always visible.** Under *Sources*: its sources, or *Mentis answered without citing any document* when it cited none (before, nothing showed and Mentis looked silent); *Show Mentis's answer* opens its answer. A failed consultation keeps the notice at the top.
- **Mentis without an answer says why**: a notice at the top of the classification (the classification rests on the model alone) and in a failed consultation, with Mentis's own reason; codes `mentis_answer_failed` (Mentis could not generate the answer) and `mentis_unavailable` (server error); the request log records the real duration; event `ai.mentis.failed`.
- **Model replies streamed**: a long reply from a self-hosted model behind a proxy (nginx, Caddy, Cloudflare) no longer ends in *HTTP 504* (the connection was silent until the reply ended); Nexum's 120 s timeout now counts from the last data received. A server or connection error is asked again once before the investigation fails; a proxy's HTML error page is recorded as its title.
- **AI band, no investigation yet:** the text and a short *Start* button (magnifying glass) on one line, on phones too, instead of a large button with an icon that looked like a loading indicator.
- Professional wording in the model form (shared with tenants, stored key, provider descriptions).
- **AI band:** whether the comment was sent to the source (sent and when, not sent and why, or nothing sent yet) is shown under the comment, where the analyst reads it, instead of on the band's title line.
- **Classification:** each section's name above its text (more room on phones); category and severity moved to the verdict.
- **One investigation, not versions.** An analyst's follow-up request (and a rejection investigated again) continues the investigation instead of appearing as a new version: the *Investigation* tab shows the classification and one screening table, the request a row like the others, marked, opening on the text and the verdict at that point; step numbers run across the investigation. The band says when a follow-up changed the verdict and what it was. The selector lists only investigations begun by starting again, and a new investigation no longer sees the earlier one. Each run records its investigation (migration 0023).
- **Rejecting a verdict opens a dialog** (as *Close with outcome*): the reason, required, and *Start a new investigation considering this reason*, on by default. With it, the investigation continues with the reason, which the AI verifies in the logs and with Mentis (a claim, not a fact) before proposing the verdict again; the trace shows *Verdict rejected by …*. Nothing goes to the source.
- **Comment for the source, formatted.** The band shows *Comment for Microsoft Sentinel* as Sentinel shows it (bold, lists), the first lines of a long comment with *Show all*; *Edit* keeps the plain text.
- **Alarm page:** the properties (state, owner, severity, outcome…) right under the title, then the AI band; a band with a verdict has a faint accent border and background.
- **Investigation tab:** *Classification* and *Screening* headed by a thin accent bar instead of numbers; the classification's labels narrower and on the first line of their text (*Severity* instead of *Proposed severity*); hypothesis and rationale formatted (no more literal asterisks).
- **Asking the AI is in one place: *Request a follow-up* in the *Investigation* tab.** With Mentis the request also goes to Mentis (procedures, owners, assets of the organization), while the model works on the logs; the answer joins the reasoning and is a step *The analyst's request* in the trace.
- **Investigations cost far less.** Prompt caching with Anthropic (instructions and conversation read from the cache at later turns); tool results in the conversation capped at 8,000 characters; a failed query gives the model the source's reason, and after two failures on the same table it is told to change course; *Max queries per investigation* defaults to 10 (still a setting). `cached_tokens` in `ai.analysis.completed`.
- **Mentis one question at a time**, waiting out and retrying a refusal for too many requests (it no longer uses up a consultation); its sources are numbered from [1] across the whole investigation, classification included.
- **Investigation tab while it runs:** the spinner and elapsed time only in the AI band; *In progress* / *Provisional* tags and plain *In progress* / *Error* in the trace (a failed step no longer reads *Refused*). Starting an investigation or a follow-up opens the *Investigation* tab.
- **Classification visible while it runs.** With Mentis, the model's first reading is shown at once as *Provisional* (*Waiting for Mentis…*) and replaced by the final classification; before it, *First reading of the alarm in progress…*. The screening says *Starts after the classification* instead of *No steps yet*, and the AI band no longer marks the classification done while it is provisional.
- **Mentis follows the screening.** The model no longer asks Mentis itself (no more repeated questions at the end): each query that brings up accounts, hosts or addresses not asked about before starts a question to Mentis in the background, at most *Consultations during the screening* per run (new AI setting `mentis.max_consultations`, default 5); answers reach the model as they come. Before the verdict is final, Nexum waits for them and asks once more on the whole picture; the final verdict is one reasoning with logs and Mentis, citing the sources [n], listed in its details (`verdict.sources`). The screening's Mentis rows say what they are about (*New elements that emerged at step N*, *The whole picture before the verdict*).
- **Mentis inside the classification's reasoning.** The final classification uses what Mentis said in its hypothesis, severity and rationale, citing the sources as [1], [2], and asks only what the logs must verify (never what Mentis answered). The trace's classification shows the rationale and the sources cited; the separate Mentis block is gone (`MentisBlock` removed).
- **Mentis consultations visible while they wait.** A consultation in the screening is a step as soon as it is asked (`running`, *In progress*, *Question to Mentis*), completed with the answer; a run that ends meanwhile closes it as failed. Migration 0021 (step status `running`); the model's constraint of step kinds now includes `lookup` as the database does. The model's markdown in the trace no longer renders as huge headings and wraps on phones.
- **Original event in a side panel.** The overview's last section *Original event* is gone: *Original event* in *Detection* opens the event as the source sent it in a panel on the right, in the assistant's place (one at a time), with *Copy* and *Open in <source>*; Escape or × closes it. `RawSection` becomes `RawPanel`.
- **Analyses removed.** The analyst's assessment is the review of the AI verdict, the closing outcome and note, and the timeline's notes. *New analysis* and the overview's *Assessment* are gone (a case overview keeps *On approval* in its summary); the assistant's *Use in the analysis* becomes *Add as a note* (fills the timeline's note field). Migration 0020 writes each analysis to its alarm's timeline as a note (same author and time) and drops the `analyses` table; `GET/POST /api/v1/alarms/{id}/analysis` and the event `analysis.saved` are gone.
- **Timeline: a note and the timeline, nothing else.** One field *Add a note…* with *Add note*, then one timeline (author, time, what happened). Entry types (*Action performed*, *Communication to the organization*), the *Visible in the organization's report* box and the *All / Analysts / System* filters are gone from the page; earlier entries of those types read as notes (the API keeps types and flag for the organization reports, 0.8). The analyses leave the *Timeline*: *New analysis* opens the form in the overview's *Assessment* (also from the assistant's *Use in the analysis*), where *N earlier* shows the earlier analyses. `AnalysisTab` becomes `Analyses` (`AnalysisForm`, `AnalysisHistory`).
- **Occurrences handled with their series.** On an open occurrence the API refuses take, assign, state changes and closing (`alarm_is_duplicate`); its page has only *Open the series* and *More › Not part of the series*. The AI band's *N new occurrences after the verdict* moves to its own line under the verdict. Queue marker shortened to *×N · last … ago* (the count in words in the tooltip).
- **Duplicates become series.** Alarms of the same rule on the same entity queue up under the first one: the queue shows one row per series with *×N occurrences, last … ago* (occurrences are no longer rows or counted in the views; searching an occurrence's reference finds its series). The first alarm's overview lists the **Occurrences** (time, reference, link to the source incident, state). One investigation per series: the AI band notes the occurrences that came after the verdict. An occurrence's page shows *Occurrence of #n* with the first alarm's state and verdict and *Open the series* in place of the AI band, has no *Investigation* tab, and the API refuses to investigate it (`alarm_is_duplicate`). *More › Not part of the series* separates an occurrence (`POST /api/v1/alarms/{id}/separate`, event `alarm.duplicate.separated`). The alarm detail now carries its latest investigation summary.
- **States: *In progress* merged into *In charge*.** Taking an alarm and working on it are one state (`acknowledged`, *In charge*); states are *New*, *In charge*, *Waiting for the organization*, *Escalated*, *Closed*. A reopened alarm goes back in charge of its owner (or *New*). Migration 0019.
- **Alarm header actions harmonized.** The *State* menu and *Start again* leave the header: *AI*, *More*, one primary action (*Take*, *Close with outcome*, *Reopen*). *More* groups state changes, assignment, *Start the investigation again* and *Not part of the series* under small headings.
- **Alarm page: AI band and three tabs.** The verdict is no longer a tab: an **AI band** under the header, on every tab, shows where the investigation stands (phases *Classification › Screening › Verdict* with one spinner, time, *Stop*; after a failure why and *Start again*; *Start investigation* when there is none) or the verdict to decide on (outcome, confidence, questions answered, summary, *Reject*, *Edit*, *Approve*). *Details* opens inside the band, one column: detailed analysis, answers to the questions, evidence, recommended actions, the update for the source, SOAR playbooks. Neutral frame, colour only on the outcome. Tabs: *Overview*, *Investigation* (one run: 1 · Classification, 2 · Screening, the case chain on a case page, the follow-up), *Timeline*. The classification moves from *Overview* to *Investigation*; the AI verdict line leaves the overview's assessment (it is in the band). *Start again* in the header once a verdict exists. Case pages: the band carries the case and its alarm count. Old links `?tab=verdict|screening` open *Investigation*. Components `investigation/InvestigationBand.tsx`, `investigation/InvestigationTab.tsx`; `VerdictTab`, `ScreeningTab`, `RunCard`, `OverviewClassification` removed.
- **Two zones for the analyst: Alarms and Cases.** The *Review* page is gone: its queues (*To approve*, *Needs an analyst*, *Investigation in progress*) are views of the *View* menu of Alarms (`view=awaiting|needs_analyst|running`) and of Cases. The queue marks the alarms of a case (*in CASE-n*) and the duplicates (*Duplicate of #n*). The case page is its lead alarm's page (same tabs and actions) with the case's name, *Alarms* and *Window* in the properties bar, and an overview with the chain (alarms in time order with their role, duplicates under the alarm they repeat, *Take out*), the entities of all its alarms and what the approval does. Merging cases stays in the API only. Views can be grouped in the toolbar menus. Home with AI use: *To approve*.
- Alarm page content up to 1090 px wide (was 1040 px).
- **Alarm page in four tabs** (*Overview*, *Verdict*, *Screening*, *Timeline*), each thing in one place. *Overview* adds the AI classification (category, proposed severity, one description, Mentis), the AI verdict of the latest investigation in the assessment, and the original event (closed by default; the *Original event* tab is gone). *Verdict*: the proposed verdict with the questions numbered Q1, Q2, …; while a run goes on, what it is doing with *Stop*, the questions being verified and the previous verdict; after a failure, *Start again*. *Screening*: one run at a time with a selector; columns action, source, objective, result, questions answered, time; the model's plan text is the *reason* inside the step it led to, not a row. *Timeline*: the journal and the activity in one list with a filter (*All*, *Analysts*, *System*); investigation verdicts now have their line. Links with the old tab names still work.
- **Investigation trace** by phase: each run shows *1 · Classification* (category, severity, questions and Mentis at a glance, the hypothesis, the rationale, questions and organization knowledge on demand), *2 · Screening* as a table of steps (type, objective, outcome, time; the detail opens under the row; held queries open by themselves) and *3 · Verdict* in one line with the Mentis enrichment. An evidence link in the verdict opens and scrolls to its step. Replaces the timeline of cards.
- Investigation stages: one classification with the organization's knowledge in it. The model reads the alarm first; with Mentis, it asks Mentis about the alarm and its entities (in plain words, no alarm payload) and gives the final classification with that answer in it; the Mentis answer and sources show inside the classification. What the analyst writes decides the language of the answer, as in Mentis (same language module, `py3langid`): a question or a follow-up in Italian is answered in Italian, in English in English, whatever the profile; without text (button, automatic run) the analyst's *Account* language, else the tenant's default; the questions to Mentis are written in that language (Mentis answers in the language it is asked in), and the suggested severity takes the organization's knowledge into account (how critical the asset or account is). The enrichment through Mentis belongs to the classification and to the screening: no separate *Enrichment* stage (three stages: classification, screening, verdict).
- AI runs have their own queue (`ai.runs`) and worker slots (`NEXUM_WORKER_AI_CONCURRENCY`, default 8): long investigations no longer hold up the ingestion, and ingestion jobs no longer delay the investigations.
- Alarm page: *Overview* is the first tab; related alarms are no longer shown under the overview.
- AI models: the endpoint starts with the provider's default address and the model is chosen from the list the provider gives for the key (Azure: the deployments), as in Mentis; a text field remains when the provider lists none. *Test connection* names a model the key does not offer (`llm_model_not_found`) instead of a generic rejection.

### Removed
- **Tags on the source incident.** The AI no longer proposes them, Nexum no longer sends them (the comment only), and *Edit* has no tag field. They may come back as an option.
- **The AI assistant panel and the old AI engine.** The *AI* button and the side panel of the alarm page are gone, with the engine behind them (pre-0.4 analyses and questions, `/alarms/{id}/ai-runs`), the feedback on replies (table `ai_run_feedback`, migration 0022; event `ai.feedback.saved`), the AI mode setting and the kind / iterations of automatic runs. Every AI run is an investigation; automatic investigations by severity are unchanged; earlier analyses stay in the *Timeline*. A run of an old kind still queued ends as *retired*.

### Fixed
- **The verdict's turns ran tools the model was not offered.** Ollama does not enforce the forced tool (`tool_choice`), and a small model kept calling `query_source` on the closing turns, which Nexum ran: the four turns went by without a verdict ("no result"). On the closing turns only `propose_verdict` runs now; any other call gets *not run, call propose_verdict now*, and a reply without a tool call is asked for the verdict (not to continue with the tools).
- **Redis did not start again after its container was recreated** (`find: ./appendonlydir: Permission denied`, then every service waiting on it). Started as root, the image's entrypoint walks `/data` to change its owner, which the hardening (no `DAC_OVERRIDE`) forbids once `appendonlydir` exists. Redis now runs as the image's `redis` user from the start (`user: "999:1000"`), so no ownership change is needed; `SETGID`/`SETUID` are no longer added.
- **Mentis refused as "not reachable (DestinationRefused)" when Nexum shares a Docker network with it.** The outbound guard (and the integrations' client) recognised Nexum's own services by their plain names (`web`, `api`, `postgres`…), which on a network shared with Mentis also resolve to Mentis's containers (same service names), so `http://mentis-web:8080` was refused. Nexum's services now have their own aliases in docker-compose.yml (`nexum-web`, `nexum-api`, `nexum-worker`, `nexum-scheduler`, `nexum-postgres`, `nexum-redis`) and the guard uses those; the addresses are read again every minute (a recreated container gets a new one).
- **Investigations ended with "no result" when few queries were allowed.** The turns to close the verdict came out of the screening's turns (`max_queries + 6`), so with a small query limit, or a model that wasted turns on failing queries, the draft, its revision with Mentis and the completion of a missing part did not fit; a complete verdict arriving on the last extra turn was even sent to Mentis and then thrown away. The verdict now has its own 4 forced turns, starting when the model proposes a verdict, the screening turns run out or the query budget is spent; on the last one the verdict is taken as it is.
- **Some AI settings refused valid numbers.** *Rows per query* stepped by 100 from 1 (only 1, 101, 201… were accepted, so 300 was "not a valid value"), *tokens per day* and the platform's maximum by 1,000. The fields now take any whole number; the query limits also show their bounds (window 1–2,160 hours, rows 1–50,000, queries 1–200), the same the server checks.
- **A query in SQL was refused as an unknown table.** Sentinel read the first word of `SELECT … FROM DeviceLogonEvents` as a table and answered "Not in this source: select", so the model kept rewriting the columns in SQL (15 refused queries). Text that is not KQL (a table name, then operators after `|`) is now refused as *not a KQL query*, with that reason.
- **The verdict check showed the same issue several times.** The checker model (Qwen3.5 4B) reported one statement four times; identical reports (same statement and reason, case and spaces aside) are now shown once.
- **A model wrote its queries in SQL for Sentinel.** The instructions said only "query it in KQL"; Qwen3.5 4B wrote `SELECT … FROM DeviceLogonEvents`, every query was refused and the screening ran empty. The instructions and the query tool now state that the source has its own query language (KQL, SPL, …), that every query must be written in it, and that SQL or any other language is refused.
- **Classification questions shown one character per line.** Qwen3.5 on Ollama sent the list of questions as text (`"[\"…\", …]"`), and each character became a question. A tool call's arguments are now read as the tool's schema says, for every tool and provider: a list or object sent as its JSON text, or a list one item per line, is read as such.
- **Earlier verdict drafts no longer fill the model's context.** A verdict sent back (before Mentis's whole picture, incomplete, or failing the check) is proposed again whole; every earlier draft stayed in the conversation (about 2,000 tokens each), and with a 24,576-token model the run stopped with *context exceeded* at the fourth. Earlier drafts are now reduced to the start of their summary; the latest is kept whole.
- **An investigation stopped with *context exceeded* while the model still had room.** The conversation's size was estimated at three characters a token, on the safe side: with Qwen3.5 on Ollama the run stopped at 14,700 tokens actually read out of 24,576. After the model's first answer the estimate is now corrected by the tokens the model reports it read (any provider; within half and twice the estimate, so a server that cuts the conversation is still caught).
- **A model server with a smaller context than set** (Ollama without `OLLAMA_CONTEXT_LENGTH` reads 4,096 tokens) cut the start of the conversation, the instructions and the tools: the model answered without tools until the step limit (*The model did not conclude within the step limit* after 10 minutes, no steps). Nexum now sees it, for any provider that reports its usage (the tokens read stop growing while the conversation grows), and stops the run with `context_cut_by_server` and what to set. Event `ai.context.cut_by_server`.
- *Screening* shows the done mark only when the investigation reached its verdict (it showed it on a failed run with no steps).
- **AI band:** the *Verdict* phase showed its translation key (`investigation.phase_verdict`), removed by mistake with the placeholder section; the phase labels are now literal keys the i18n check verifies.
- **Incomplete verdicts.** When an investigation ran out of turns, the verdict forced at the end could lack the comment for the source, the severity and the events (empty attack graph), and was accepted. Now they are required: a verdict lacking one is sent back, also at the end, with two turns kept to complete it.
- **Investigation tab:** the *Verdict* placeholder shown while the investigation runs is gone (the AI band shows the progress and the verdict).
- **A new investigation started with its query budget already spent**: queries of earlier investigations of the alarm were counted. The budget is now per investigation (a follow-up shares the one it continues).
- **The verdict was cut at the model's reply limit** (2,000 tokens), losing the comment for the source and making the model try again over and over, each time sending the whole conversation. Replies may now be up to 8,000 tokens, a reply cut at the limit is asked again shorter, and the comment comes first in the verdict's schema.
- **An investigation that stopped before its first step** (no credit, provider down) no longer shows an empty *Screening, 0 steps* in the *Investigation* tab: one line points to the band with the reason and *Start again*; a failed investigation offers no follow-up request.
- **Approving failed with "the comment for the source is required"**: the model could propose a verdict with an empty comment, and the comment was visible only under *Details*. A verdict without it is now sent back to the model; the band shows the update for the source (comment and tags) before the buttons, and with no comment *Approve* opens the edit.
- **Text enlarged by Safari on iPhone** in the investigation's steps (blocks wider than the screen): text size adjustment is off for the app.
- **Investigations failing with "the model did not conclude within the iteration limit"**: the closing turn offered only the verdict but did not force it (a reply in text ended the run), and a verdict sent to Mentis on the closing turn had no turn left to be proposed again. The closing turn now forces `propose_verdict` (`tool_choice`), with one more turn after the Mentis enrichment; the classification forces `classify_alarm`, the legacy analysis and the assistant their closing tool.
- **Alarm page broke on the *Investigation* tab of an investigation that ended without a verdict** (failed, e.g. iteration limit, or stopped): it read the verdict's questions of a result that has none. The result type now says a verdict exists only on a succeeded run, so the compiler checks every use.
- *Test connection* of a model shows the provider's own error text under the result, and an account without credit or quota is named as such (`llm_no_credit`) instead of a generic rejection.
- An AI run whose worker stopped mid-run (restart, upgrade) stayed *running* for ever; it now ends as *interrupted* within two minutes (scheduler job `recover_runs`, event `ai.run.interrupted`).
- Upgrade instructions: the simulator (profile `sim`) is built and restarted with its own command.

## [0.4.0-alpha.1] – 2026-12-09

### Changed
- Investigation in progress shown with a spinner (trace, *Review*). Verdict: no pills; the review state is plain text; the questions are a checklist (status icon, question, result in words, *Confirmed* · *Ruled out* · *Inconclusive* · *Not verified*, answer, step).
- Verdict: headed sections *Evidence* (each finding with its step) and *Recommended actions*; before, the evidence list and the recommendations had no heading and read as part of the detailed analysis.
- Verdict card divided into titled sections on a light header strip with a count: *Evidence*, *Investigation questions*, *Recommended actions*, *Update for <source>* (comment and tags). Recommended actions are a list (the verdict tool returns one action per item; verdicts stored earlier as one text still show).
- The analyst's follow-up requests join the verdict's questions (marked *Analyst* with the name) and are answered in each later verdict; unanswered, they send the alarm to an analyst.
- The investigation tab also refreshes every 15 s when nothing is running, so an investigation started elsewhere (automatically, by a colleague) appears without a reload.
- Verdict card in one column: the verdict, then the proposed comment for the source with the tags to add, then the actions; *Approve* (the note says what it sends); the *Excluded* block is gone (the note says closure stays with the analyst).

### Added
- **Verdict: questions and revised classification.** The verdict answers each question of the classification (confirmed, ruled out, inconclusive, with the steps; a question left out is *not verified*) and gives the final category, with the reason when it differs from the classification's. A question not verified sends the investigation to *Requires an analyst* (no automatic approval). Verdict card: the questions with their state and *Classification revised*; *Review*: "2/3 verified" and the revised category.
- **Investigation in four stages.** (1) Classification: Mentis first (what the organization knows of the alarm and its entities), then the model classifies the alarm from it and the original event (category, hypothesis, suggested severity, questions), shown in the trace and in *Review* (column *Classification*); (2) screening: the model's queries in cascade on the source's schema, guided by the questions, per-category guidance and the new *Investigation instructions* setting (tenant, organization); (3) enrichment: accounts, addresses and hosts that emerged from the results go to Mentis before the verdict is final; (4) verdict with the *Detailed analysis*. The trace is divided by stage. Step kind `triage` (migration 0014).
- **Source schema.** The tables, columns and tables with data of each queryable source are read once a day (scheduler, worker; Sentinel: metadata API and `Usage`) and stored (`source_schemas`, migration 0013). Connector tab *Schema* with *Read again*. The agent gets the tables with data and the tool `describe_table`; a query on a table the source does not have is refused before reaching it.
- **Automatic investigations.** *What starts on its own*: the agent's investigation (default) or the analysis only, for new alarms at or above the threshold severity. The trace separates the runs of an alarm (started by, automatic, follow-up).
- **Source updates (0.5).** Approving an investigation's verdict sends the approved comment and tags to the Sentinel incident through a transactional outbox (migration 0012): written with the approval, relayed by the scheduler, delivered by a worker with a conditional claim, retried with backoff and jitter (10 attempts), dead letter with a journal entry, a platform event and *Send again*; updates of one alarm go in order. Sentinel connector: comments (idempotent, under the outbox id) and labels (with the etag); new HTTP error code `conflict` (409/412). Simulator: comments and labels on the emulated incidents.
- **Approval policy** (*Settings › AI analysis*, tenant and organization): source updates after approval, automatic for benign and false-positive verdicts above a confidence threshold, or never; every query on approval. Closure stays with the analyst. Verdict card: *Approve and send to <source>*, sending state, *Send again*.

### Fixed
- Timeline styles applied to lists nested in a timeline entry (now direct children only).
- `test_queue_trend_counts_received_and_open` failed in the first minutes of each hour (the 2-minute-old alarm is in the previous hour's bucket).

### Documentation
- DESIGN (schema, investigation stages, automatic investigations), SIMULATOR (metadata API, `Usage`), LOGGING (`source.schema.*`).
- RELIABILITY (outbox as implemented), DESIGN (approval policy, data model), INSTALL (*Microsoft Sentinel Responder*), SIMULATOR (writes), LOGGING (`source.update.*`, `conflict`).

### Added
- **Source queries (0.4, step 1).** Connector capability `query` (`QueryResult`, `InvalidQuery` in `app/connectors/base.py`). Sentinel: KQL through the Log Analytics query API (new optional setting *Workspace ID*; token per resource; `take` cap with truncation flag; *Open in Azure portal* link), read-only guard (no control commands, `evaluate`, `externaldata`, other workspaces). Service `app/investigation/source_query.py`: runs a query inside the organization's limits, holds it for approval outside them, refuses what is not a plain read; audit record `source.query.run`, events `source.query.held/refused/failed`.
- **Investigation agent (0.4, step 2).** A language model investigates an alarm by function calling: `query_source` on the organization's source (inside its limits; beyond them the query is held for approval), `organization_context` (Mentis), `related_alarms`, then `propose_verdict` (outcome, confidence, summary, evidence citing steps, proposed comment and tags for the source incident). Runs are AI runs of kind `investigation`; the trace is stored step by step in the new table `investigation_steps` (migration 0010). Without *raw logs* the model gets only the most frequent values of each column. API `POST/GET /api/v1/alarms/{id}/investigations`; the verdict goes to the journal. Review in the user interface: next step.
- **Review (0.4, step 3).** New start page *Review* with views *Awaiting approval*, *Requires an analyst*, *Investigation in progress*, *Approved today*, *All*, and its count in the sidebar. Alarm tab *Investigation*: proposed verdict (outcome, confidence, summary, evidence linked to the steps, proposed comment and tags, closure excluded) with *Reject* (reason), *Edit*, *Approve*; the trace of every run (requests, plans, queries with rows and *Open in source*, held queries to *Run*, edit or *Dismiss*, Mentis context, related alarms, verdicts); *Request a follow-up*. Review state, reviewer and approved update on the run, optimistic locking (migration 0011). Audit events `investigation.verdict.approved`, `investigation.verdict.rejected`, `investigation.query.dismissed`. Sending the approved update to the source: 0.5.
- **AI settings › Source queries:** allowed tables, maximum window, rows per query, queries per investigation, on platform, tenant and organization levels.
- **Simulator:** Log Analytics query API with a KQL subset over simulated tables (`SigninLogs`, `DeviceProcessEvents`, `DeviceFileEvents`, `DeviceLogonEvents`, `OfficeActivity`, `SecurityAlert`) consistent with the incidents.

### Documentation
- DESIGN.md: integration ownership (Nexum: live access to SIEM, EDR, ticketing; Mentis: knowledge), ticketing connectors in the roadmap (0.7), query limits as implemented. INSTALL.md: *Log Analytics Reader* role, workspace ID, `api.loganalytics.io`. SIMULATOR.md: query emulation.

## [0.3.0-alpha.13] – 2026-12-08

### Documentation
- **New direction: investigation gateway.** DESIGN.md: overview, glossary (investigation, agent, query tool, evidence, review, source update, approval policy), *Direction* section (flow, investigation agent, query limits, approval policy, review UI, security, what stays and changes, measures), roadmap from 0.4, open points, planned tables. README updated. Mockups in `docs/mockups/investigation/` (review queue, investigation page, follow-up request, approval policy).

### Changed
- **Alarm overview as one card:** three sections, one per question of the analyst: *Detection* (description, then rule, products, MITRE tactics and techniques as chips, event window as rows), *Involved entities*, *Assessment*. Same heading and the same label | value rows in every section; the loose line of facts under the description is gone. Components `AlarmSections`, `AssessmentSection`.
- **Sidebar:** *System status* moves to *Control*, above *Audit log*.
- **Alarm properties bar:** cells split by thin lines, as the summary above the queue; always full rows (six, three by two, or two by three by the page width).

### Fixed
- **Alarm queue on narrower screens:** the alarm's title got about 150 px while state and owner kept fixed widths; state and owner now scale with the table, the title takes the rest.
- **AI in *Mentis* mode without a Mentis customer for the organization:** every analysis was counted as a failed Mentis request (status page: requests = errors, latency 0.0 s). The missing customer is now a setting error found before any request, and it is not counted.
- **Settings › AI:** panel headers with actions wrapped the title over two lines; the actions now move to a second line.
- Related alarms use the full width; Italian *Ultima lettura* also in the sources table.
- **Menus (State, More):** when the buttons sit at the start of a line (narrower windows), the list opened to the left under the sidebar and could not be clicked; it now opens to the right of the button when there is no room on the left.
- After adding an analysis the message says *Analysis added* (analyses are not saved over).

## [0.3.0-alpha.12] – 2026-12-08

### Changed
- **Alarm › Activity:** only the timeline; the "Change log" section is gone. The audit records stay in the *Audit log*; the endpoint `GET /api/v1/alarms/{id}/audit`, readable with *alarm read* alone, is removed. The assignment audit record now also stores the assignee's name.
- **Audit log:** actions in words (the code stays as tooltip), filter by a list of actions, the system as author shown as *System*.
- **Entities:** source details with readable field names; a detail equal to the entity value is not repeated.
- Italian: roles (*Super amministratore*, *Amministratore tenant*, *Responsabile SOC*), organizations *Attiva*, status *Ultima lettura* instead of *Ultimo polling*.
- **Account › Active sessions:** the browser as "Chrome on Linux" (full user agent as tooltip).

### Fixed
- **Alarm queue:** opened from *Show in queue* (related alarms), the *View* filter showed no value: *All* is now one of the views.
- **Close with outcome:** the closing note is required but did not say so; the button stayed disabled without a reason. The label says *(required)* and a hint says what to write.
- **Properties bar on phones:** a long outcome ran out of the panel; values now wrap (dates stay on one line).

## [0.3.0-alpha.11] – 2026-12-08

### Changed
- **Alarm page actions, compact:** the state changes move into a *State* menu and *Ask AI* becomes *AI*, so the actions fit on the title's line (*State*, *AI*, *More*, primary).

### Added
- **AI assistant: message actions as in Mentis.** Under a question: copy, edit (back into the box), time. Under a reply: helpful / not helpful (green or red thumb), copy, time; *Retry* on a failed reply; mode, model and duration inside the reply card. Feedback is saved per analyst (migration `0009_ai_run_feedback`, `PUT …/ai-runs/{run_id}/feedback`, event `ai.feedback.saved`). Components `AssistantMessages`, shared `copyText`.
- **Alarm › Activity as a timeline:** every event hangs on a vertical line, newest at the top, in a light card whose tail at the top left points at its dot; the dot says the kind (analyst change, source, AI analysis, AI failure, closed).

## [0.3.0-alpha.10] – 2026-12-08

Note: the tag was created before the version files were updated, so an installation of this tag reports *0.3.0-alpha.9*.

### Changed
- **Alarm page redesign:** header with organization · source and reference link · opened ago; tabs Overview, Journal, Original event, Activity (the Entities tab is now part of the overview). Overview with two panels, *Alarm* (description, rule, products, MITRE, interval, entities with copy) and *Assessment* (analyst, note, AI state, hypothesis, impact, evidence, recommendations). A properties bar under the header (state, owner, severity, outcome, source status, imported), the same on every tab; one column at most 1040 px wide, no side column, so no content repeats and no empty space. Components `AlarmPanel`, `AssessmentPanel`, `AlarmProperties`, `RelatedAlarms`.
- **Analyses are append-only:** no versions and no edits; a new analysis with an optional note takes the place of the previous one, which stays visible. Migration `0008_analyses_append_only` (adds `note`, drops `version`). `POST /alarms/{id}/analyses` without `base_version`; error `analysis_empty`.
- Softer lines: new `--divider` token for structural lines; `--row-border` lighter in the dark and grey themes.

### Added
- **Related alarms:** same organization, last 30 days, shared entity value; `GET /api/v1/alarms/{id}/related`, queue filter `related_to`. Footer tree on the overview. Test `test_related_alarms_share_an_entity_in_the_same_organization`.
- i18n check accepts plural keys (`_one`/`_other`).

### Fixed
- **Alarm queue: horizontal scroll bar on desktop.** The *Age* column (90 px) was narrower than some of its values ("l’altro ieri", "3 gg fa"): in a fixed-layout table the text drew past the table's right edge and the table box scrolled. *State* (150 px) was too narrow for "In attesa dell’organizzazione", which overlapped *Assigned to*. Root cause: column widths smaller than the longest value and cells that did not clip. Columns are now State 210 px and Age 112 px; every queue cell clips its content with an ellipsis (state and owner have the full value as tooltip, age already had it), so no value can widen the table again. The table keeps a 720 px minimum and scrolls inside its panel only when the panel is narrower (phones, narrow windows with the sidebar open).
- **Alarm page:** opening another alarm (a related one) kept the previous alarm's tab, dialogs and AI draft; the AI draft of one alarm could fill the analysis form of the next. The page is now keyed by the alarm id.
- **Copy buttons** failed silently on plain HTTP (no Clipboard API outside a secure context): shared `copyText` with a selection-based fallback, and an error message when copying is not possible.
- The Activity tab refreshes after an analysis is added.
- Related alarms: "open first" uses the list of open states instead of comparing with `closed`.

## [0.3.0-alpha.9] – 2026-12-07

### Fixed
- **Alarm › Details:** labels took half of the panel and values broke inside words ("Acknowledge-d"), dates were cut. The panel's rule (`.side-props`, 104 px labels) was less specific than the generic `dl.props` rule (160 px labels) and never applied. It is now `dl.props.side-props`; values wrap between words only, dates stay on one line.

## [0.3.0-alpha.8] – 2026-12-07

### Changed
- **Alarm tabs:** Overview, Journal (the analyst's analysis, then the notes, actions and communications analysts write), Entities, Original event, **Activity** last (what the system records: import, source status, state and owner changes, AI analyses; then the change log). `JournalTab` takes `mode` (`journal` | `activity`).
- Sidebar 270 px.
- With the AI assistant open, the page makes room for it from 901 px (before: from 1201 px, the panel covered the page on smaller windows).

### Fixed
- **Alarm queue:** horizontal scroll bar under the list. The table had a 760 px minimum width; with fixed columns it now fits its panel (minimum width on phones only).
- **Alarm overview › Involved entities:** type and value were on top of each other (the row wrapper was a grid cell); values wrap.
- **Alarm details** went out of their column: the side column is 300 px with a 112 px label column, values wrap; it stays beside the tabs down to 1000 px windows.

## [0.3.0-alpha.7] – 2026-12-07

### Added
- **Trend above the alarm queue:** one compact band with open alarms (bar by severity), unassigned, received in the last 24 hours (hourly bars) and closed in the last 24 hours. `GET /api/v1/alarms/trend` (scoped like the queue). Test `test_queue_trend_counts_received_and_open`.
- **Link to the alarm in its source** at the top of the alarm overview (*Open in <source>*). The source simulator now returns `incidentUrl` like Sentinel, so simulated alarms have the link too (existing ones get it at their next change in the source).
- **Spinner** while the AI is working (assistant panel, AI line of the overview).

### Changed
- **Queue rows:** one alarm per row with severity marked on the left edge, the title in evidence and its origin under it (organization · source · reference); columns Severity, Alarm, State, Assigned to, Age.
- **Alarm overview:** origin strip with the source link; headed sections with an accent mark; assessment as verdict lines (analyst, AI with a confidence meter) and the hypothesis quoted.
- **Analysis and journal in one tab** (*Analysis and journal*): the analyst's analysis first, then the journal, the change log last.
- **One header per box:** a table that opens its panel (Users and roles, Organizations…) has its column header as the panel's raised title bar; after a toolbar, a title or tabs it stays flat.
- Sidebar 260 px.

## [0.3.0-alpha.6] – 2026-12-07

### Changed
- **Console density:** Mentis's look with the density of a SOC console: type 13 px, titles 18/14 px, buttons and fields 32 px, table rows 36 px, column headers 32 px, page margins 20/24 px, sidebar 240 px (brand and account bars 56 px), assistant panel 380 px. Phones keep finger-sized controls (44 px fields, 16 px text).
- **One header per box:** column headers are muted text with a line under them, without the raised background; only the panel title or the tab bar is raised. No more two stacked grey bars (system status, alarm entities).

### Fixed
- **Alarm › Entities:** the value column broke one character per line (e-mail addresses, hashes) because the details column never wrapped. The value keeps 240 px and wraps where needed; details wrap as text.

## [0.3.0-alpha.5] – 2026-12-07

### Added
- **AI assistant on the alarm** (*Ask AI*, one button in the alarm header): a panel on the right of the page (over it on phones), as in Equalizer. It shows the alarm's analyses and the analysts' questions as one conversation; the analyst asks for an analysis or asks questions about the alarm, answered with the alarm, the conversation so far and the same tools as the analysis (related alarms, Mentis). *Use in the analysis* copies an AI analysis into the analyst's analysis as a draft. Migration `0007`: `ai_runs.kind` (`analysis` | `question`) and `ai_runs.question`; `POST /api/v1/alarms/{id}/ai-runs` takes an optional `question`. Questions are a conversation, not facts of the case: they stay out of the journal.
- **Collapsible sidebar** on desktop: the button in the brand bar folds it into a rail of icons (labels as tooltips); remembered in the browser.

### Changed
- **Visual system as in Mentis:** type 14 px, titles 20/15 px; buttons and fields 40 px with 8 px corners; panels with 12 px corners and raised 40 px titles; table headers in the raised tone, 40 px, rows 50 px; sidebar with 72 px brand bar, Mentis navigation and 64 px account bar; pages 32/40 px margins, centered up to 1560 px. Dark theme on the Mentis slate surfaces.
- **Alarm page:** title with one line of facts (severity, state, assignee, organization); tabs read as a document (headed sections, no boxes, no tables inside tabs); details and recent activity on the right. *Overview*: description, assessment in two lines (analyst, AI) with the hypothesis, involved entities by type, MITRE ATT&CK. *Analysis*: the analyst's analysis read as a document, *Edit* opens the form. The AI controls are gone from the tabs: with automatic analysis on, the pipeline analyses new alarms and writes the whole analysis in the journal; otherwise the analyst uses *Ask AI*.
- Journal: an AI analysis entry carries the whole analysis (hypothesis, evidence, impact, next steps).

## [0.3.0-alpha.4] – 2026-12-07

### Changed
- **Mentis: Wait for an answer is a setting** (*AI analysis › Mentis*, platform and tenant level, 1–15 minutes, default 10) instead of a fixed 4 minutes: a slow Mentis answer (7 minutes on a long triage question) no longer fails the analysis while Mentis is still writing it. 15 is Mentis's own limit for an answer in progress. The `mentis_timeout` message points to the setting. DESIGN.md, INSTALL.md; tests in `test_ai.py`.
- **Alarm page reworked around the analysis.** Under the title, one band with the key facts (severity, state, assignee, organization, source with its link, last event, outcome). The default tab is *Overview*: description, assessment side by side (the analyst's latest analysis and the AI assessment with proposed outcome and confidence, *Analyze again*), involved entities grouped by type, MITRE ATT&CK tactics and techniques. Tabs: Overview, Analysis, Entities, Journal, Original event. The side column shows the origin in the source and the recent activity (last five journal entries). The audit trail is no longer a tab: it is the collapsible *Change log* at the bottom of the journal, loaded only when opened. New components `pages/alarms/Overview.tsx`, `RecentActivity.tsx`.
- **Sidebar and layout as in Mentis:** full-height sidebar with the wordmark and version, the context (tenant, or platform console for the Super Admin), navigation with the active entry marked by a left accent bar, the account at the bottom. Inter 14 px, page margins 28/36 px, headings 22 px. Below 900 px: top bar with the menu button, the sidebar opens as a drawer.
- **Dark theme lighter** (slate-navy surfaces as in Mentis: page `#0b1220`, sidebar and fields `#0f172a`, panels `#111a2e`, field borders `#3a4760`): fields, including the sign-in password, stand out from the page.
- **Stored secrets shown masked in their field** (`••••••••3f9a`): Mentis key, model keys, source secrets. The API returns `mentis_key_hint`, `key_hint` (providers; not for platform models seen by a tenant), `secret_hints` (connectors) from `crypto.hint`: last four characters only for secrets of 16 characters or more. Typing replaces the secret; an empty field keeps it. Component `components/SecretInput.tsx`.
- **Key figures** (system status) in one band divided into cells, instead of loose cards that left an orphan on the last row.
- **Tables:** identifiers, addresses and times (`td.mono`) never break inside a cell; the table scrolls sideways instead (users, audit log, queue).

### Fixed
- **AI settings: an empty *Wait for an answer* field.** A section saved before a field existed (`mentis` before `answer_minutes`) was returned as stored. Stored sections are now read through `_stored` (known keys only, missing keys at their default) in both the level's own values and the effective values. Test `test_section_saved_before_a_new_field_reads_with_its_default`.
- *Analyze again* no longer wraps or underlines on phones.

## [0.3.0-alpha.3] – 2026-12-06

### Fixed
- **Tabs missing on phones** (organization page, settings): the page column let its blocks shrink when the content was taller than the screen, and the tab bar, which scrolls sideways on narrow screens, shrank to nothing. The page's blocks now keep their height (`.main > * { flex-shrink: 0 }`).

## [0.3.0-alpha.2] – 2026-12-06

### Added
- **AI analysis** (`backend/app/ai/`, migration `0006`): modes Mentis, language model and hybrid; analysis engine with tools (`related_alarms`, `organization_context` on Mentis, `submit_analysis`) run by the worker; proposal in the alarm's Analysis tab with *Copy into the analysis*; journal entry per run; automatic analysis of new alarms from a minimum severity (scheduler, 30 s), queued runs handed out again after 2 minutes.
- **AI settings on three levels:** *Platform › AI analysis* (shared models, defaults, enforced rules), *Settings › AI analysis* (tenant models and defaults), *Organization › AI analysis* (mode, model, Mentis customer, automatic analysis, exclusion from the language model, limits). Inherited or customized per section; optimistic locking; audit `ai.settings.updated`, `ai.provider.*`, `ai.analysis.requested`.
- **Models:** Anthropic, OpenAI, Azure OpenAI, OpenAI-compatible endpoints (vLLM, Ollama); keys encrypted and write-only; *Test connection*.
- **Mentis** through its public API (Mentis 0.11, API key with *Ask questions*): test, list of Mentis customers to map each organization, questions with `Prefer: respond-async` and polling.
- **Data protection:** raw logs off by default, exclusion per organization, limits per hour and per day, request log `ai_requests` (append-only). Models are private: no pseudonymization.
- **Organization page** (Overview, Sources, AI analysis): sources are added and configured inside their organization; the Connectors menu entry is gone (old links redirect).
- **System status** under Operations for every tenant role except viewers (read only for analysts, scoped to their organizations): sources by organization and AI services (requests, p95 latency, tokens against the limit, errors). *Platform › System status* for the Super Admin: database, Redis, workers and scheduler (heartbeats), job queue, running instances with version, sources by tenant.
- **Phone layout:** below 900 px the sidebar is a drawer opened from the top bar, fields are finger-sized, tabs and tables scroll sideways.
- **Simulator:** emulates the sources only; simulated alarms are analysed by the real AI configured (the simulated tenant inherits the platform's AI settings).
- Tests: `tests/test_ai.py` (levels and enforced rules, hybrid and Mentis runs end to end against a fake model and Mentis, failures, automatic queueing, platform status, organization scope).

### Changed
- Permission `mentis.use` is now `ai.use`; events `mentis.request.*` replaced by `ai.*`.
- **Sign-in pages:** fields and buttons 40 px high with 8 px corners and full-width primary button, as in Mentis. No language links under the forms: before sign-in the language is the browser's (or the last one chosen in that browser); the invitation form has a *Language* field, saved for the user.
- One list of interface languages (`components/LanguageOptions.tsx`) for every language field (account, settings, tenants, invitation).

### Fixed
- The version reported in logs, health and the interface was still `0.2.0`. It is now `0.3.0-alpha.2`, and `tests/test_version.py` fails when `backend/pyproject.toml`, `app/core/config.py` and `frontend/package.json` disagree.

## [0.3.0-alpha.1] – 2026-12-06

### Fixed
- **Sign out left the app on screen:** the session was closed on the server but the page stayed until reloaded, with the queue polling and answering 401. The cache was cleared before "no user" was set, detaching the session query; now "no user" comes first, then the rest of the cache is dropped (also when the session expires).
- **Connectors ignored the customer scope:** an analyst limited to some customers could list and open the connectors of the others, with their health, runs, errors and quarantine. Connector reads now apply the same scope as alarms; outside it a connector looks absent (404).
- **Taking an alarm you already own** (double click, second tab) answered "another analyst took it first" naming yourself; it is now a no-op.
- Alarm audit tab: changes in words ("state: In progress → Waiting for customer") instead of raw JSON (the audit page keeps the full record).
- Normal states (active user, active customer, successful run, two-factor on, successful audit outcome) are no longer green: colour is kept for what needs attention.

### Added
- Release note `docs/releases/v0.3.0-alpha.1.md`.
- **Design (DESIGN.md):** AI analysis with three modes (Mentis, language model, hybrid), Nexum's analysis engine, data protection (pseudonymization, raw logs, exclusions, limits, audit) and configuration levels (platform, tenant, organization); organization page with its sources instead of the Connectors page; System status page, read only for analysts; *Organization* as the UI name of a tenant's client *Tenant* for the SOC operator; formal wording rule; roadmap (0.3 organization page and System status, 0.5 AI analysis).
- **Themes** dark, grey and light (surfaces and text from the Mentis palettes, Nexum accent and severity colours). Every colour of the interface is now a CSS token; the theme is the user's choice (Account → Theme, saved on the server) or else the tenant default, applied before the first paint (`public/theme-init.js`).
- **Settings** page for Tenant Admins (permission `settings.manage`): default language and default theme of the organisation (`GET/PATCH /api/v1/settings`, optimistic locking).
- Migration `0004`: `users.theme`, `tenants.default_theme`.
- Alarm queue: view **Escalated**; `GET /api/v1/alarms/severity-counts` (per severity, with the other queue filters applied).

### Changed
- **Customers are now organizations** everywhere: UI (*Organizations*, *Waiting for organization*, *Organization communication*), API (`/api/v1/organizations`, `organization_id`, `organization_ids`, `all_organizations`, `organization_visible`), permissions (`organization.read`, `organization.manage`), events (`organization.created|updated|deleted`), database and simulator scenarios (`organizations:`). Migration `0005` renames tables, columns, keys and indexes, and the values `waiting_customer` → `waiting_organization` and `customer_communication` → `organization_communication`; it is reversible. The audit log keeps earlier records unchanged (`customer.*`), as its hash chain requires.
- The SOC operator is called **tenant** in the UI (account page, settings, invitations, suspension message), no longer *organisation*.
- **Account card at the bottom of the sidebar** (as in Mentis): initials, name and role open the account page, sign out beside them. The top bar keeps only the logo and the organisation; the sidebar keeps the window's height and only the content scrolls.
- **Language:** chosen on the account page (with the theme, panel *Interface*); before sign-in, *English · Italiano* under the sign-in, first-access and password-reset forms. The language chosen when accepting an invitation is saved for the user (`language` in `POST /api/v1/auth/invitations/accept`).
- **Accent colour navy** (`#3D62B0`) instead of the bright blue, in the three themes, the logo, the favicon and the app icon.
- **Alarm queue toolbar:** one row of identical menus instead of view tabs and severity buttons: *View* (with counts), search, *Severity* (check boxes with counts, *Only this*, *All*), *Customer*, *Source*, *Order*; a line with the filtered count and *Clear filters* appears only when a filter is active.
- `tenant.updated` by a Tenant Admin is recorded in the tenant's own audit chain (by a Super Admin, in the platform chain as before).

## [0.2.0] – 2026-12-06

### Added
- **Source simulator** (`docs/SIMULATOR.md`, part of 0.2.0): use Nexum without real SIEMs.
  - `simulator/`: emulation of the Entra ID token endpoint and the Sentinel incidents API (paging, `$filter`, entities, error responses); deterministic scenarios in YAML with customers, sources, twelve alarm templates with entities and MITRE data, evolution in the source (active, severity raised, closed), faults (429, 500, 503, 401, malformed records).
  - Scenarios `mssp-demo` (three customers, about 60 incidents a day, faults) and `load` (about 5,000 a day, for load tests).
  - Compose service `simulator` (profile `sim`), setting `NEXUM_SIMULATOR_ENABLED` (off by default).
  - `python -m app.cli sim list | load | status | reset`: a simulated tenant with customers, three demo users and simulated connectors; reset deletes only simulated tenants.
  - Migration `0003`: `tenants.simulated`, `connectors.simulated`. Connector contract: `ConnectorType.endpoints` and `Connector.endpoints` (base URLs replaced for simulated connectors only); Sentinel declares `login` and `management`.
  - A simulated connector never runs with the setting off (hard failure `simulator_disabled`) and never reaches a vendor.
  - Log events `simulator.loaded`, `simulator.reset` (audited). The interface shows *Simulated* next to the source type and in the tenant list.
  - Tests (`tests/test_simulator.py`) and a CI step that loads `mssp-demo` in the Compose stack, waits for alarms and resets.
- **0.2 alarm core** (`docs/releases/v0.2.0.md`):
  - Migration `0002`: connectors and their state, integration log (runs, errors, quarantine), alarms with entities, append-only journal and analysis versions, idempotency keys; row-level security on all of them.
  - Connector contract (`backend/app/connectors/base.py`), plugin registry, resilient HTTP layer (timeouts, retries with backoff and jitter, `Retry-After`, normalised error codes); Microsoft Sentinel plugin (`connectors/sentinel/`).
  - Ingestion: `worker` service on Redis Streams (consumer group, reclaim of abandoned jobs, one run per connector at a time), scheduler queueing due connectors and closing abandoned runs; idempotent upsert with the cursor committed per page, overlap window, quarantine, minimum severity and closed-incident filters, health states, circuit breaker, platform events.
  - Alarm handling API and UI: queue with views, filters, search and keyset pagination; detail with journal, analysis, entities, original event and audit; take, release, assign, state machine, close with outcome, reopen; idempotent journal entries.
  - Connectors API and UI: types and fields from the plugin, write-only secrets, test connection, runs, errors, quarantine.
  - Tests: Sentinel contract (fake Azure endpoint), ingestion guarantees, alarm handling including the take-ownership race and append-only journal.

### Changed
- Command-line tools (`python -m app.cli`) write their logs to stderr, so their output on stdout stays readable.
- **Interface without badges or row buttons:** states, journal types and tags are plain text, colour only for severity and escalation; the alarm detail has a severity mark beside the title, two lines of metadata and no progress bar; one primary action (take ownership, or close with outcome), the others in a *More* menu; journal entries as rows with author, type and visibility in one line; list rows open their item (alarm queue, users, customers, tenants), with no take/edit/manage buttons; queue without the refresh button (it refreshes every 30 s), severity filter as one segmented control.
- DESIGN: extracted fields, observables and source events (0.3); Mentis as the mind and Nexum as the hands (triage with queries to the sources through Nexum, parameters sent per request, maximums set by the Mentis API key); themes (dark, light, grey); interface rules; roadmap reordered (0.3 fields and themes, 0.4 real time and sync, 0.5 Mentis).
- Customers with connectors or alarms cannot be deleted (`customer_in_use`); deactivate them instead.
- Backend image built from the repository root (it now contains `connectors/`).
- Journal entries and analyses show the author's display name.
- Worker blocking queue reads use a dedicated Redis connection (timeout longer than the block time); the shared client keeps its 2 s fail-fast timeout.
- New log event `connector.state.recovered` (info) for a connector back to healthy; `connector.state.changed` is now only for degradation.

### Added
- **0.1 foundations** (`docs/releases/v0.1.0.md`):
  - Docker Compose stack (`web`, `api`, `scheduler`, `postgres`, `redis`) with hardened containers and an internal data network; `.env.example`, `INSTALL.md`.
  - Backend: FastAPI, async SQLAlchemy 2 on PostgreSQL 16, Alembic migration `0001` with the application role, grants and row-level security on every tenant-owned table; Redis client; scheduler with leader lock (purge of expired sessions and links, daily audit chain verification).
  - Authentication: password + mandatory TOTP (QR enrolment at first sign-in, replay protection), lockout, server-side sessions in an HttpOnly cookie, one-time invitation and reset links, CSRF header check, rate limits shared through Redis.
  - Roles and permissions in one module; tenants, customers, users with customer scope; optimistic locking on every edit.
  - Logging: structured JSON with request ids, event catalogue identical to `docs/LOGGING.md` (test), redaction; hash-chained append-only audit log with CSV export; health endpoints and Prometheus metrics; frontend error reports.
  - Frontend: React + TypeScript, English and Italian with a build check for missing keys, bundled fonts, strict Content-Security-Policy; sign-in with TOTP enrolment, invitation and reset pages, Tenants, Super admins, Customers, Users and roles, Audit log, Account.
  - CI: lint and tests against real PostgreSQL and Redis, frontend build and tests, full Compose stack smoke test (it caught the metrics directory missing on the API's tmpfs: the entrypoint now creates it at every start).

### Changed
- `docs/LOGGING.md`: the event reference now lists one event per row, generated from the catalogue; added the events of authentication links, HTTP requests, scheduler and rate limiter.
- `docs/DESIGN.md`: implementation notes for 0.1 (sessions and CSRF, database roles and scopes, language precedence, links handed over by admins until e-mail exists).

### Added
- Project design document (`docs/DESIGN.md`): scope, roles and permissions, tenancy, alarm lifecycle, connectors, ingestion pipeline, Mentis integration, UI and i18n, authentication, performance targets, architecture, roadmap.
- Development conventions (`CLAUDE.md`), README, logo (`assets/logo/`).
- Logging and observability specification (`docs/LOGGING.md`): application log, audit log with hash chain, integration log, platform events, correlation ids, redaction, metrics, health endpoints, forwarding, retention, event reference.
- Reliability specification (`docs/RELIABILITY.md`): guarantees, exactly-once ingestion effect, reconciliation, quarantine, cross-source linking, transactional outbox and dead letter, connector resilience and health, UI resilience, backups, test levels, SLOs.
- EDR/XDR sources in the connector plan: CrowdStrike Falcon, Microsoft Defender XDR, Trend Vision One, SentinelOne, Palo Alto Cortex XDR; roadmap updated.
