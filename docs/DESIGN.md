# Nexum – Project Design Document

_Last updated: 2026-12-25. Source of truth for scope and decisions. Status: 0.9.0-alpha.1 — alarms, cases, investigations with analyst approval on Microsoft Sentinel, Splunk and Google SecOps, guardrails, integrations. The agent and its prompts change only against the evaluation (`docs/SIMULATOR.md`, *Evaluation*): a change that lowers its result is not merged until the reason is known._

## Overview

Nexum is a multi-tenant **investigation gateway** for managed SOCs: it reads the alarms of every organization's SIEM and EDR, lets an AI investigation agent query those sources to investigate each alarm, and writes the outcome back to the source **only after an analyst approves it**.

- **Problem:** a managed SOC serves many organizations, each with its own SIEM (Microsoft Sentinel, Google SecOps, Splunk ES, …) and EDR/XDR. The logs stay in each source; an analyst spends most of the time running the same queries in different consoles, collecting evidence and writing the outcome back by hand.
- **Answer:** an investigation agent that runs those queries through Nexum on the organization's own source, within limits set per organization, adds the organization's procedures and context from [Mentis](https://github.com/thevidocq/mentis), and proposes a verdict with its evidence and the exact update for the source incident. The analyst reviews, asks for follow-ups, approves or rejects.
- **Principle:** the source stays the system of record for detections, raw events and the incident; Nexum is the system of record for the **investigation** (plan, queries run, evidence, verdict) and the **human decision** (who approved what, when). Nexum does not copy the logs: it keeps references, the queries it ran and summaries of their results.
- **Human in the loop:** the agent proposes; nothing is written to a source, and no incident is closed, without an analyst's approval, unless the organization's approval policy explicitly allows it for a narrow case (see *Approval policy*).
- **Positioning:** SIEM vendors ship assistants for their own product. Nexum works across SIEMs and across the organizations of a SOC, follows each organization's procedures (Mentis), lets the SOC choose the model (including self-hosted ones) and keeps approvals, query budgets and a complete audit trail.
- **Reliability first:** no alarm lost, none duplicated, no silent failure. See [`RELIABILITY.md`](RELIABILITY.md) and [`LOGGING.md`](LOGGING.md).
- **Style:** modular code, Docker Compose first, React frontend, professional dense UI (see *User interface*).

## Glossary

| Term | Meaning |
| --- | --- |
| Platform | One Nexum installation |
| Tenant | A company operating a SOC on the platform (e.g. an MSSP). Fully isolated from other tenants. Called **Tenant** in the UI (never *organization*, which names its clients) |
| Organization | A client of the tenant's SOC. Owns sources and alarms. Same name in the UI, code, API and database (`organizations`, `organization_id`) |
| Connector | A configured link to one source (SIEM or EDR/XDR instance) of one organization. Shown as *Source* in the UI |
| Source | The SIEM or EDR/XDR platform a connector reads from |
| Alarm | A detection imported from a SIEM, normalized to the Nexum schema |
| Incident | A group of related alarms handled as one case, with its own lifecycle |
| Journal | The ordered, append-only record of everything done on an alarm or incident |
| LLM provider | A configured language model connection (Anthropic, OpenAI, Mistral, Azure OpenAI, OpenAI-compatible endpoint such as vLLM or Ollama) |
| Analysis mode | Who conducts an AI analysis: Mentis, language model, or hybrid |
| Investigation | The work on one alarm: plan, queries on the source, organization context, evidence, proposed verdict, analyst decision |
| Investigation agent | The AI component that conducts an investigation through Nexum's tools; it proposes, it does not decide |
| Query tool | A read-only query on an organization's source (KQL, SPL, UDM search, advanced hunting) run by Nexum within the organization's query limits |
| Evidence | A numbered finding of an investigation, tied to the query or document it comes from, with a link to the source |
| Review | The analyst's decision on a proposed verdict: approve, edit, reject, or request a follow-up |
| Source update | The comment proposed for the source incident (and, where allowed, its state and owner); sent only once approved. No labels: the AI proposes none (0.7; an option for later) |
| Approval policy | Per-organization rules for what needs an analyst's approval: source updates, closure, queries beyond the limits |

## Direction: investigation gateway (from 0.4)

Mockups: [`docs/mockups/investigation/`](mockups/investigation/) — review queue, investigation page, follow-up request, approval policy.

### Flow

```
alarm (source) ─▶ investigation agent ─▶ plan
                         │
                         ├─▶ query tools on the organization's source (read only, within limits)
                         ├─▶ organization context (Mentis: procedures, assets, tickets)
                         ▼
                 proposed verdict + evidence + source update
                         │
                analyst review ── follow-up request ──▶ agent (new steps)
                         │
             approve ─▶ outbox ─▶ source incident updated (comment, state, owner)
             reject  ─▶ recorded with reason; nothing sent
```

### Investigation agent

- **Severity in the verdict (0.7):** the classification no longer proposes a severity; the verdict gives the severity the alarm should have (`severity`: the model's value and reason; Nexum works out `from` the alarm's, `to`, and `change` confirmed / raised / lowered). It is this alarm's severity: only **related incidents** (linked in `chain`, or confirmed in its case) can raise it, and the verdict declares them (`severity.incidents`, shown under the reason as *Raised by related alarms* with their links, and named in the comment); what is not known never raises it (a doubt lowers the confidence; asked of the model, in the prompt); raised by incidents it does not link, the verdict is sent back once, to link them or to give the severity without them. Shown in the AI band with the category (*Category* | *Severity*, a thin line between; *Alta → Bassa · ridotta*), the reasons in one small line under them (0.8). It does not change the alarm's severity and is not sent to the source (an option for later: the source's sync would overwrite it, and Sentinel has no *critical*).
- **A complete verdict (0.7):** `severity`, `events` and `source_update.comment` are required. A proposed verdict lacking one (no comment, no valid severity, no events list, no events for a true positive, or events none of which cites a step) is sent back with what is missing while a closing turn is left; on the last one it is kept as it is. Asked to shorten a reply cut at the length limit, the model keeps the events and the severity. The **answers to the questions** (`app/investigation/questions.py`): those missing are asked for once, by their text; a verdict given again keeps the answers of the earlier one to the questions it does not answer this time; still missing, a question is *unverified* and the alarm goes to an analyst.
- **Attack graph (0.7):** the verdict lists `events`: what happened (title, time from the logs, entities, a MITRE ATT&CK tactic as a label, status confirmed / suspected / ruled_out, the steps that show it). Nexum keeps an event only when it cites a step of the investigation, and *confirmed* only when one of those steps holds data (a query with rows, an answer of Mentis), else *suspected*; ruled-out hypotheses carry no time. The *Attack graph* tab (always shown, between *Investigation* and *Timeline*; the name in English in both languages) draws the latest verdict of the current investigation hour by hour (a run of empty hours is one narrow column), each event with its entities, and the hypotheses ruled out apart; the arrows are drawn by Nexum, not by the AI: each event comes from the latest earlier event sharing an entity. On phones the hours stack without arrows. When there is nothing to draw the tab says why (no investigation, in progress, no verdict, a verdict from before 0.7, no suspicious or confirmed event).
- **One investigation, several runs (0.7):** an investigation is its first run and the runs that continue it: each analyst's follow-up request, and a rejected verdict investigated again. Each run records the investigation it belongs to (`ai_runs.investigation_id`, the first run's id; migration 0023). The runs of one investigation share the query budget, the analyst's questions and what the model sees of the work so far (`_so_far`, with step numbers); a follow-up numbers its steps after those before it, so a step number means one step across the investigation and the verdict may cite earlier steps. Starting again (*Start the investigation again*) begins a new investigation, which sees nothing of the earlier one. When a follow-up changes the verdict, the comment for the source says first what it was, what it is now and why.
- **A follow-up that fails** (stopped, a limit, a worker restarted) takes nothing away from the verdict it was to continue: the run that stands is the newest one, leaving out the failed follow-ups (`backend/app/ai/standing.py`). That verdict is shown and decided on, with a notice (why, the request, *Try again*). A failed follow-up waits for an analyst (`needs_analyst`) only when nobody would know otherwise: started by the platform, or after a rejected verdict.
- Runs on the worker (job `kind=investigation`), one run per alarm and per follow-up request; a run is taken once and ends in a final state with an error code, like today's AI analysis.
- Receives the alarm, the organization's approval policy and query limits, the investigation so far, and these tools: `query_source` (one read-only query on the organization's source), `describe_table`, `integration_lookup`, `related_alarms` (the organization's other alarms of the last 30 days with a value; an account or a host matches by its short or full name, as for cases, `cases/keys.py`; the step lists them, or says that there are none), `propose_verdict`. Mentis is not a tool of the model (0.6): Nexum asks it (see *Mentis follows the screening*).
- Each step is stored as it happens: plan, query (text, source, row count, duration, a bounded summary of the result, link to open the same query in the source), context consulted, verdict. The analyst sees the trace live.
- The verdict carries the outcome (one of the closing outcomes, or *undetermined*: stored without an outcome, always for an analyst), a confidence from 0 to 1, a short summary, numbered evidence (each linked to its step) and the proposed source update. **The outcome is the most probable explanation** of what the logs show, and the doubt is in the confidence (prompt `tool.propose_verdict`): several signs of an attack without a legitimate cause are enough for a true positive; authorized and benign need evidence of their own; *undetermined* only when the logs of the activity are missing or two outcomes weigh the same, never because a person's confirmation is not in the logs. **The questions** of the classification ask one thing each (at most 8), about data that the source's tables or the integrations hold.
- **First source:** Microsoft Sentinel (KQL through the Log Analytics query API, or Microsoft's Sentinel MCP server where available). Then Splunk ES (SPL), Google SecOps (UDM search), Defender XDR and CrowdStrike (advanced hunting).
- **Splunk Enterprise Security (0.7):** connector `connectors/splunk/` (REST API on the management port, authentication token): notables read with the `notable` macro through oneshot searches (changed since the cursor: the later of `_time` and the last review, last 30 days), paged with `offset`; urgency as source severity; entities from the notable's fields (`user`, `src`, `dest`, `src_ip`, `dest_ip`, `file_hash`, `url`, `process`, `query`); closed when the status ends the review. Investigation queries in SPL (`query_language: spl`): a search of named indexes (no wildcards, no subsearches), with commands that write, send data out, run code or read configuration refused (`delete`, `collect`, `outputlookup`, `sendemail`, `script`, `rest`, `map`, `inputlookup`, …); text that is not SPL is refused as *not an SPL query*. Schema: the event indexes (`/services/data/indexes`), those with data in 30 days (`tstats`), their fields from a sample (`fieldsummary`). Approved updates through `/services/notable_update`: the comment (ending with its Nexum reference; the review history is read first, so a repeated delivery adds none) and, for a duplicate, status 5 (*Closed*); notables have no tags. The REST address must be HTTPS.
- **Google Security Operations (0.7):** connector `connectors/secops/` (Chronicle API v1, service account JSON key: a JWT signed with the key is exchanged for an access token, RFC 7523, without Google's client libraries). Cases (SOAR on a customer-managed project): the API lists them newest created first and cannot filter by change time, so the cases created in the last 30 days are read, those changed since the cursor (`updateTime`) kept, oldest change first; priority as source severity; entities from the involved entities of all the case's alerts (`caseAlerts/-/involvedEntities`; a case whose entities cannot be read is imported without them); closed when its status is `CLOSED`. Investigation queries in UDM search (`query_language: udm`): a condition on UDM fields; its "tables" are the event types it names (`metadata.event_type = "…"`); text that is not a UDM search (SQL, KQL, SPL) is refused as *not a UDM search*. Results: the events flattened to dotted fields, the most frequent first (at most 40 columns). Schema: one search over the last day, the event types with data and their fields. Approved updates: a case comment (ending with its Nexum reference; the comments are read first, so a repeated delivery adds none) and, for a duplicate, `cases:executeBulkClose` with reason *Not malicious* and the reason as root cause; tags are not written. Simulated connectors get a throw-away service account key (`ConnectorType.simulator_placeholders`).
- **Implementation (0.4):** `backend/app/investigation/agent.py`. An investigation is an AI run of kind `investigation` (same queue, limits, request log and requeue as the analyses), executed by the language model with function calling; it needs a model even in *Mentis* mode, and Mentis is consulted when the organization has a knowledge base. Steps in `investigation_steps` (`plan`, `query`, `context`, `related`, `verdict`; status `ok`, `held`, `refused`, `failed`), each committed as it happens. A query step keeps the text, purpose, window, tables, row count, the first 50 rows, as many as the agent is given (cells cut at 300 characters; where raw logs stay out of the model, also the most frequent values it was given) and the link to the source. The verdict: outcome, confidence, summary, numbered evidence citing step numbers (unknown steps dropped, and steps that showed nothing: refused, failed or held, 0.8; evidence left with no step is flagged by the verdict check, `evidence_without_step`), recommendations (a list of actions since 0.5; earlier verdicts hold one text), proposed source update (comment, tags); confidence below 0.5 or no outcome marks it *needs an analyst*. The verdict is also written to the journal. API: `POST/GET /api/v1/alarms/{id}/investigations`.
- **Source schema (0.5):** each queryable source's tables, columns and whether they received data in the last 30 days are read once a day (Sentinel: the Log Analytics metadata API and the `Usage` table) and stored (`source_schemas`; `backend/app/investigation/schema.py`; *Organization › source › Schema*, with *Read again*). The agent is given the tables with data and the tool `describe_table` (columns, from the stored schema); a query on a table the schema does not have is refused (`table_not_in_source`) without reaching the source. Without a stored schema the agent works from the source's standard tables (note `schema_unknown`).
- **Running, stopping, recovery (0.5):** AI runs have their own queue (`ai.runs`) and worker slots (`NEXUM_WORKER_AI_CONCURRENCY`, default 8), apart from the short jobs (`ingest.jobs`: fetches, source updates, schema reads), so a long investigation never holds up the ingestion. On top of the worker slots, the platform setting **Investigations in parallel** (*Platform › AI analysis › Enforced rules*, `enforced.max_parallel_runs`, default 2, 1–100) caps the runs running at once on the whole platform: a run starts only while fewer are running (counted and claimed under one advisory lock, so two workers never take the same free slot); the others stay *queued* and their worker retries every few seconds. Set it to what the model server handles. While a run goes on, its worker keeps a lease and its current activity in Redis (`app/ai/run_control.py`): the trace shows what it is doing (*model*, *waiting for Mentis*, *query*) and for how long, with **Stop**. Stop ends a queued run at once and cancels a running one within seconds (a model call or a wait on Mentis in flight ends); the run ends `failed` with `stopped` and who stopped it, no review state, an audit record `investigation.stopped`. A run whose lease is gone for two minutes (the worker was stopped or restarted mid-run) ends `failed` with `interrupted` (scheduler job `recover_runs`, event `ai.run.interrupted`). After any failure the trace offers *Start again*.
- **Language of a run (0.5):** like Mentis, the prompts are written once (English) and the model is told the language to write in. What the analyst writes decides: a follow-up request is answered in the language it is written in, whatever the profile (identified in code with py3langid, `app/ai/language.py`, the Mentis module; a text too short to tell is read with the analyst's earlier requests on the alarm). Without text (an investigation started with the button, an automatic run): the analyst's own language (*Account*), else the tenant's default. The questions to Mentis are written in that language (Mentis answers in the language it is asked in).
- **Stages of an investigation (0.5):** each step records its stage. (1) **Classification** (triage): the model classifies the alarm from the alarm and its original event (when raw logs may be shared), before any query or consultation: category (identity and access, phishing and email, malware execution, ransomware and impact, lateral movement, exfiltration, network threat, policy violation, other), working hypothesis, the severity it would give, why, and the questions to verify (step `triage`; shown in *Review* as soon as it exists; a model that does not classify twice gets *other*). With Mentis the classification is one, with the organization's knowledge in it: the model's first reading of the alarm (not stored) gives the question to Mentis, in plain words and in the run's language (category, hypothesis, entities; no payload; `app/investigation/mentis_questions.py`), about the asset, owners, procedures and past tickets; the first reading is stored at once as the `triage` step in state `running` and shown as *Provisional* (with *Waiting for Mentis*) while Mentis is asked; the model then gives the final classification with that answer in it, which takes its place (`ok`) (hypothesis, severity, rationale and questions use it), stored as the one `triage` step with the Mentis question, answer and sources under `context` (shown inside the classification). If Mentis does not answer, the first reading is the classification, with the reason. (2) **Screening**: the model's queries on the source in cascade, by function calling, each result deciding the next. There are no fixed queries: the model writes them on the source's stored schema (tables and columns, in the source's language: KQL, later SPL; the instructions and the query tool state that the source has its own query language and that SQL or any other language is refused), guided by the classification's questions, the guidance for the category (the prompts `guidance.*`: what to verify, not how, the signs of an attack, those of a normal activity and what the logs rarely hold; see *Prompts*; **it follows the investigation**: when the queries or the related alarms show another kind of threat, the model asks for its guidance with `threat_guidance`, more than one can apply, and a first verdict on a threat it was not guided for gets that guidance and goes back to the queries once before it is accepted; each guidance given on the way is a step, `plan` with `guidance`) and the organization's *Investigation instructions* (AI settings section `investigation`, free text up to 4,000 characters; the most specific level wins). With Mentis, **Mentis follows the screening** (0.6): each query that brings up accounts, addresses or hosts not asked about before (the alarm's own were asked in the classification) starts one question to Mentis on them, in the background (`app/investigation/mentis_questions.py`, `enrichment`), at most `mentis.max_consultations` per run (AI settings, 0–20, default 5); the model goes on with its queries and gets each answer as a message as soon as it comes. When the model proposes its verdict, Nexum waits for the answers still on their way and asks Mentis once more on the **whole picture** (what the logs show, from the draft's summary, and every element that emerged: `final`); the model gets them all and gives the final verdict as one reasoning with the logs and this knowledge, citing Mentis's sources by number. Sources are numbered across the run's screening (a document already cited keeps its number); the answers' own [n] are renumbered; the verdict keeps them as `sources` (not shown again: they are in the classification and on the Mentis steps, 0.8). A run that ends cancels the questions still waiting. The numbering goes on in the follow-ups: one number, one document in the whole investigation. Each step keeps its sources' passages under `citations` (document, version, page, section and up to 5 passages of 4,000 characters per source), shown when the analyst points at or clicks a number (`frontend/src/components/Citations.tsx`); they are not given to the model, which reads Mentis's answer and the sources' names. Steps are cited in words (step 3), so [n] is always a source. Without Mentis, the first proposal is final. Each thing is shown in one place (0.6, `frontend/src/pages/alarms/investigation/`): the verdict in the **AI band** above the tabs; the classification (category, proposed severity, hypothesis, questions, the Mentis consultation) and the steps in the *Investigation* tab; the questions, numbered Q1, Q2, …, in the classification, each with its outcome and answer under it once the verdict is in (an analyst's request: on its request row of the screening) (0.8); the steps as a table (#, action: query, lookup, Mentis consultation, correlation; source: table or product; objective; result; the questions it answers; time) whose detail opens under the row with the *reason* (the model's plan text before the step, not a row of its own); held queries open by themselves, and a step linked from the verdict opens and scrolls into view (a context step marked `enrichment`). The enrichment through Mentis is part of the classification and of the screening, not a stage of its own (runs before 0.5 show a separate *Enrichment* stage). (3) **Verdict** with the summary, the **detailed analysis** (what happened in order, with the steps that show it, what was ruled out, what remains unverified), the evidence, **each of the classification's questions** with its answer (*confirmed*, *ruled out*, *inconclusive*, with the steps that show it; a question the model leaves out is marked *not verified* by Nexum), the **final category** (when it differs from the classification's: *classification revised*, with the reason; the first classification stays in the trace) and the proposed source update. A question not verified, or inconclusive, makes the investigation *Requires an analyst* (no automatic approval). A follow-up starts at the screening; the analyst's request joins the questions (marked *Analyst* with the name, and kept in the following verdicts), so each verdict answers the classification's questions and every request made so far.
- **Automatic investigations (0.5):** with automatic runs on (`automatic.enabled`, `automatic.min_severity`), new alarms at or above the threshold severity get an investigation by the agent and are in *Review* when the analyst opens it.
- **Cost of an investigation (0.6):** every turn sends the whole conversation again, so it is kept cheap without changing what the model sees: with Anthropic the instructions and the conversation so far carry a cache breakpoint (prompt caching: later turns read them at a fraction; OpenAI caches by itself); a tool result in the conversation is at most 8,000 characters; a failed query returns the source's own reason (`error.message` and inner errors, e.g. an unknown column) and, after two failures on the same table, a note to change course; `queries.max_queries` defaults to 10, for a new investigation and for one started again by a rejection; an analyst's request has its own (`queries.max_queries_follow_up`, default 10), whatever the investigation used before it. A model reply may be up to 8,000 tokens (billed as used), so a full verdict fits; a reply cut at the limit is asked again, shorter, and the verdict's comment for the source comes first in its schema. Cached input is counted in the run's input tokens and reported as `cached_tokens` in `ai.analysis.completed`.
- **Mentis one question at a time (0.6):** the questions of one investigation (classification, the screening's new elements, the whole picture) go to Mentis one after another; a refusal for too many requests is waited out and asked again (4 attempts, 15 s more each time) and does not use up a consultation. Mentis's sources are numbered from [1] for the whole investigation, classification included (a document already cited keeps its number; the answers' own [n] are rewritten).
- **The comment for the source (0.6):** a short report in prose: the outcome with what happened, then the reconstruction, the assessment (with what remains to be verified) and the recommended actions, the only part with bullets; one or two paragraphs for a simple alarm. This structure is the text of the prompt `tool.propose_verdict` (`[source_update.comment]`), editable like every prompt, not code. Splunk and Google SecOps get it without the signs of bold and code (`plain_text`). The texts of a verdict are cleaned of leftovers of the tool call and shortened at a sentence (`verdict_text.py`). A proposed verdict with an empty `source_update.comment` is sent back to the model to complete (while turns remain). The AI band shows *Comment for <source>* under the summary, before *Reject / Edit / Approve*, formatted as the source shows it (Markdown: Sentinel renders it in incident comments); a long comment shows its first lines, faded, with *Show all*. When it is still empty it says so, and *Approve* opens the edit (plain text) instead of failing. The AI proposes no labels (0.7): `source_update` holds the comment only and no labels are sent.
- **Mentis in the classification (0.7):** under *Sources* the classification shows the sources Mentis cited, or that it answered without citing any document; *Show Mentis's answer* opens the answer itself. A consultation that failed shows the notice at the top of the classification with Mentis's reason.
- **Classification while it runs (0.6):** the *Investigation* tab shows the classification section from the start (tagged *In progress*, then the provisional reading tagged *Provisional*; what is going on now and since when is said once, in the AI band, never with a second spinner in the tab; a step that failed reads *Error*, a query not allowed *Refused*); starting an investigation or a follow-up opens the *Investigation* tab. A run that ended before its first step (no credit, provider down) shows one line pointing to the band (its reason and *Start again*), no empty sections; a failed latest run offers no follow-up request, the screening says *Starts after the classification* until it is final, and the AI band stays on *Classification* until then.
- **Mentis in the reasoning (0.6):** the final classification is one reasoning that already uses what Mentis said: hypothesis, severity and **rationale** cite Mentis's sources by number ([1], [2]); the questions are only what the logs and data must verify, never what Mentis answered or a question to Mentis. The trace shows the classification's category, severity, hypothesis, rationale, questions and the **sources** cited, with no separate Mentis block. In the screening, a consultation of Mentis is a step from the moment it is asked (`running`, *In progress*, its question as the reason; the model's text before it is not shown), completed with the answer and its sources (`ok`) or the error (`failed`); a run that ends meanwhile (stopped, failed, worker lost) closes it as `failed` with the run's reason (migration 0021). The model's markdown in the trace keeps the text's size and wraps.
- **Parts of a verdict** given in another shape (the comment as plain text, with line breaks, or beside `source_update`) are read where they belong (`app/ai/tool_args.py`); a verdict sent back (a missing part, the issues of the check) keeps the parts it had.
- **Turns of the model (0.6):** the screening has at most `max_queries + 6` turns (40 at most), a guard against loops (the queries have their own budget). The verdict has its own turns, which never depend on the query limit: once the model proposes a verdict, the screening turns run out or the query budget is spent, `VERDICT_TURNS` (4) turns offer only `propose_verdict` and force it (`tool_choice`, OpenAI and Anthropic): the draft, its revision with Mentis's whole picture, the completion of a missing part. On the last of them the verdict is taken as it is (no further Mentis question, not sent back). On these turns no other tool runs, even if the model calls one (Ollama does not enforce the forced tool): the call is answered *not run, call propose_verdict now*. So a run out of turns still ends with a verdict (low confidence, *Requires an analyst* when questions are open) instead of failing with `no_result`. The classification forces `classify_alarm` the same way.
- **Query results to the model:** with *raw logs* allowed (*Data protection*), up to 50 rows; otherwise the column names, the row count and the five most frequent values of each column. The analyst always sees the sample in the trace.
- **Start narrow:** query templates for the most frequent alarm types (sign-in from an unusual address, impossible travel, new privileged account, mailbox rules, suspicious process on a host); free-form queries only within the limits below.

### Query limits (per organization)

- Allowed tables or indexes, maximum time window, maximum rows per query, maximum queries per investigation (maximum query cost per day: 0.6).
- Stored as the section `queries` of the AI settings (`backend/app/ai/settings.py`), on the three levels platform → tenant → organization; defaults: any table, 168 hours, 5,000 rows, 10 queries. Edited on the *Guardrails* page.
- What a query reads is taken from its text, so the forms that hide it are refused or count as outside the allowed tables. KQL: every place that can hold a table is read with its parentheses matched (`join`, `lookup`, `union`, `toscalar`, `materialize`, any parenthesis with a pipe), and a source that cannot be named counts as *any* (`*`): in doubt a query is held, never let through. The text is read as KQL's own lexer reads it (what ends a comment, zero-width white space, literals such as `long(…)` that take everything up to the first parenthesis). The first source may be in parentheses. One statement; no `table()`, `arg()`, `search` or `find` in a subquery, no quoted table or function names, no braces, no graphs, `in (T)` only as `in (T | project c)`; a function a subquery starts from (`_GetWatchlist()`) is never an allowed table. SPL and UDM name an index or an event type in a condition: a search not bound to them (`index=a OR host=b`, no event type) reads *any* (`*`, `app/connectors/scope.py`). SPL: only the commands that work on the events found (`ALLOWED` in `connectors/splunk/spl.py`: not `tstats`, `union`, `inputlookup`), no brackets that hold another search, no time modifier in the text (`earliest`, `startdaysago`), which would replace the period checked, no quote outside a string.
- A query outside the limits is not run: it is *held* with the reason (`table_not_allowed`, `window_too_long`, `query_budget_spent`), shown to the analyst as *Approval required*, and runs only after *Run*.
- Queries are read only by construction: Nexum uses read-only credentials and refuses text that is not a plain read of the source's own tables (KQL: control commands, `evaluate` plugins, `externaldata`, other workspaces or clusters). A text that is not KQL (a table name, then operators after `|`; SQL's `SELECT … FROM` for instance) is refused as *not a KQL query*, with that reason for the model, not as an unknown table. The checks run on the query as KQL reads it (string literals blanked, comments removed; `connectors/sentinel/kql.py`); tables include subqueries and union operands, and wildcards in union are refused.
- The period of a query is its window (`start`, `end`), never its text: a time that counts from now (KQL `ago()`, `now()`; SPL `earliest=-4h`, `relative_time()`; UDM `timestamp.current_seconds()`) is refused as `relative_time`, because on an alarm of days ago it reads the wrong hours and finds nothing. Each connector recognises its language's (`relative_time(text)`); the refusal does not count as a failure of the table.
- How long before or after the alarm the other alarms happened (`from_this_alarm`, `app/services/timespan.py`) is computed by Nexum, never by the model.
- Implemented in `backend/app/investigation/source_query.py` (`run_query`: outcome *ok*, *held*, *refused* or *failed*) on the connector capability `query` (`backend/app/connectors/base.py`). Each query that runs has an audit record (`source.query.run`: tables, window, rows, whether approved); the query text and the rows are never logged.

### After a rejection

Rejecting a verdict with *Start a new investigation with this reason* starts a **new investigation**, led by the reason (in the selector as *Investigation 3 of 3*; its steps and sources are numbered from 1, and the rejected one stays readable as it was). The rejected investigation is given to the model as what was already looked at, never as evidence. If the new one fails, *Start again* starts it again with the same reason:

1. **Classification:** done again, by the model, with the reason, the rejected verdict, the earlier classification and what Mentis had said (prompt `rejection_classification`); each point of the reason becomes a question.
2. **Mentis:** asked about the points of the reason before the classification is final (`mentis.rejection.<it|en>`), and again with the whole picture before the verdict (`[[if rejected]]` in `mentis.final.<it|en>`).
3. **Screening:** the full number of queries, spent on the reason point by point (prompt `rejection`).
4. **Verdict:** says for each point what was found and at which step, or why it could not be verified; always an analyst's to approve.

A request (*Ask the agent*) goes on from the screening with its own queries. A request or a rejection whose queries were all refused or failed ends as `no_new_data` after the model was told once to correct them: a request leaves the verdict before it standing, a rejection waits for an analyst. When its queries all wait for an analyst's approval, the verdict carries the issue `queries_waiting`.

### Show analysis (0.4)

An investigation from the inside, for the analyst who wants to know what happens behind the verdict. A page of its own (`/alarms/{id}/analysis`, permission `ai.use`), opened by a text link: on the line of the investigation (date, duration) in the *Investigation* tab, for the one selected there, and in the band while it runs; from a case it goes back to the case. The sidebar folds to icons while it is open.

- **Trace** (`app/investigation/trace.py`, `GET /api/v1/alarms/{id}/investigations/{run}/trace`): the exchanges of one run in order, each with the other party (`alarm` for the classification, `model`, `check`, `source`, `integration`, `related`, `knowledge`), start, end, status, tokens and step number. It is built from what every run already stores (`ai_requests`, the steps, what the run is doing now), so past investigations have it. An exchange with an integration says which one (`integration`), and `integrations` lists those the agent can ask: the ones in use now while the run goes on (never the SOARs, whose playbooks are the analyst's), then those it asked; each is a party of its own on the page. It carries no content: the page takes it from the steps, which it can already read. A query, a lookup or a correlation starts when the reply that asked for it ends, or the step before it does. `ai_requests.purpose` says what a request to a model was for (`classification`, `model`, `verdict`, `check`; `analysis` in earlier rows).
- **Page** (`frontend/src/pages/alarms/analysis/`): *Map* (the agent at the centre; a line is lit while the two talk, more than one at a time since Mentis answers while the model goes on) with the timeline (a row for each party, a block for each exchange), or *Log* (every exchange with result, duration and tokens). Who is at work has a spinner in place of its icon and the seconds passing; the agent says whom it waits for. Below, the exchange shown: the one going on, or the one selected on the timeline. A click on a party with more than one exchange lists them all (`PartyList.tsx`), with how many failed or were refused, each opened in place; those are red on the timeline. The time that no exchange covers (a second or more) is Nexum's own, on a row of its own (`ownWork` in `trace.ts`): no part of an investigation is nobody's. While it runs the page follows the present on the server's clock; once over it shows the whole investigation.
- The model's reasoning is not stored, so it is not shown: only what it read, asked for and concluded.

### Verdict check (0.7)

As Mentis's answer check, a proposed verdict is checked before an analyst reads it (`app/investigation/verdict_check.py`):

- **Level 1, rules without a model**, always: an address (IP, MAC, URL, domain), an e-mail, a hash or a Windows path or registry key in the verdict that is in neither the alarm, the chain candidates nor the investigation's steps (`unknown_value`). Values are read and compared by Mentis's level-1 value check, copied unchanged (`check_values.py`, `check_units.py`): normalised, so a defanged address or an address with its port matches; a domain is one only with a top-level domain in use (`tlds.txt`, from the Public Suffix List) or an internal ending; times, dates, numbers and codes are not checked (written in many forms; a MITRE technique is the model's reading); a verdict that names none of the main alarm's entities, by full or short form (`main_alarm_absent`).
- **Level 2, the checker model** (a report that is cut or cannot be read is asked for once more with more room, then the check is *unavailable*, with the reason in `ai.verdict.check_unavailable`: `reply_truncated`, `no_report` or the model's error): it reads the main alarm, the other alarms the investigation knew from the start (chain candidates, case, known false positives), the verdict without its confidence, and the steps (each query with its period and the rows the agent was given; within 40% of the checker's context window, 24,000 to 90,000 characters: the steps the verdict cites stay first, then the latest, and of the others it gets the purpose and the number of rows), and reports whether the verdict assesses the main alarm (`not_main_alarm`, e.g. a verdict on a chained sign-in alarm when the main alarm is a file execution) and which statements no step supports (`unsupported`) (what an alarm says and an interpretation worded as such count as supported; a deduction stated as a fact does not); after its reason the checker gives its finding on each (`contradicted`, `not_shown`, `shown`) and Nexum discards those found `shown`; each is *important* (it could change the outcome, the severity or the actions; at most 4) or *minor* (at most 4, kept in `minor`: shown closed in one line, they neither flag the verdict nor send it back). Its failure never fails the investigation (`judge: "unavailable"`, the rules still apply). The same report given more than once (same statement and reason) is shown once.
- **Setting** *AI analysis › Verdict check* (section `verdict_check`, every level): mode *Warn* (default: the verdict is shown with the issues that remain; `correct`, on by default: it first goes back to the model once with them, told that the check can be wrong and to keep, with its step, what a step shows), *Block* (a verdict with issues goes back to the model once with them; if issues remain, approving needs the analyst's acknowledgement, `acknowledge_check`, recorded in the audit record), *Off* (rules only); the checker model, by default the investigation's.
- A verdict with issues is never approved automatically, in any mode. The result is stored in the verdict as `check` and shown under it (*Verdict check passed* or the issues, with *Checked by*). If the model fails while correcting, the checked verdict stands with its issues. If it fails while completing a verdict that was sent back, that verdict stands as it was proposed, always `needs_analyst`. A report cut at its length limit is not read (`judge: "unavailable"`). Events `ai.verdict.checked`, `ai.verdict.correction_failed`, `ai.verdict.check_unavailable`; the run's activity reads *Checking the verdict*.

### Guardrails

The **guardrails** are the deterministic controls on what the agent and Nexum do on their own: code, no model. The page lists all of them, so no control is hidden in the code.

- **Catalogue** (`backend/app/guardrails/catalog.py`): one entry for each, by group (verdict, queries and data, actions, cases, usage). A kind: *switch*, *number*, *choice*, *tables*, or *fixed*, for those that make the agent safe to run (read-only queries, the organization's own data, times tied to the alarm, the scope of the automatic approval, playbooks run by a person, and the like): shown, never turned off. **A new control in the code gets its entry in the catalogue**; a test fails when a value of the sections it covers, or a text, is missing.
- **Values** are in the AI settings: sections `queries`, `approval`, `data`, `limits`, two values of `correlation` (`hub_threshold`, `max_alarms`, `ON_GUARDRAILS`), and `guardrails` for those that were constants (rules of the verdict check, minimum confidence, open questions, closing duplicates, alarms the verdict left out, agent turns, rows for the model, days looked back, share of a recurring value). Each value is **inherited on its own**: a level stores only the ones it changes (`save_fields`), the others follow the level above; a section stored whole by an earlier version keeps all its values.
- **Pages:** *Organization › Guardrails* (value, interventions in 30 days with their trend, state), *Settings › Guardrails* and *Platform › AI analysis › Guardrails* (the defaults, with how many organizations or tenants differ, and which). A row opens in place: the setting, *Restore default*, the last interventions or who differs, the last changes. The platform's enforced rules stay on its AI analysis page.
- **Interventions** (`guardrail_events`, RLS, migration 0041; `app/guardrails/events.py`): which guardrail stopped or flagged something, on which alarm, and what; a rule of the verdict counts once per run. Kept 180 days (`retention.purge`). A guardrail that only shapes what the agent receives (rows, days, turns) is not counted.
- **Rules of an organization** (`guardrail_rules`, migration 0042; `app/guardrails/rules.py`, `matching.py`): *when* every condition holds (host, account, IP address or network, detection rule, severity, verdict outcome; *is one of*, *starts with*, *contains*), *then* one or more actions. An action only makes Nexum more cautious; none approves, closes or sends.
  - *An analyst always decides*: the verdict is `needs_analyst` and names the rule (`verdict.rules`). It looks at the alarm, those that repeat it and those of its case, because an approval acts on them too; looked at again before an automatic approval, when the verdict has linked its alarms.
  - *Severity at least*: applied at the import, before the source's minimum severity (a raised alarm is never left out), and again at each update from the source; in Nexum only.
  - *Do not investigate automatically*: an analyst can still start one. In a case, only when every open alarm of the case is held.
  - *Do not treat as a duplicate*: the alarm never joins a series.
  - The severity a condition reads is the source's (`alarms.base_severity` when a rule raised it), so a rule never stops applying because of itself.
  - A condition on the outcome goes only with the first action (the others come before the verdict). Hosts and accounts match by the keys of `app/cases/keys.py`. A rule applies from when it is saved: alarms already imported keep their severity and series.
  - Before it is created, the form says how many alarms of the last 30 days it would have touched (`POST …/guardrail-rules/preview`; the newest 20,000 are read). At most 100 rules an organization. API `POST`, `GET`, `PATCH`, `DELETE /api/v1/organizations/{id}/guardrail-rules`; audit `guardrail.rule.created|updated|deleted`; deleting a rule deletes its interventions.
- **API:** `GET …/guardrails`, `GET` and `PATCH …/guardrails/{key}` (`version`; `active`, `value` or `reset`) under `/api/v1` (tenant), `/api/v1/organizations/{id}` and `/api/v1/platform`; permissions `settings.manage` and `platform.manage`. Audit `guardrail.changed`, with the state before and after.

### Approval policy (per organization)

| Rule | Options | Default |
| --- | --- | --- |
| Source update (comment, state, owner) | Always after an analyst's approval · Automatic for *benign* verdicts with confidence ≥ a threshold · Never (the analyst updates the source manually) | Always after approval |
| Incident closure | Always decided by an analyst | Always (not changeable) |
| Queries | Automatic within the limits, beyond them on approval · Every query on approval | Automatic within the limits |

- An approval records who approved, when, and the exact text and changes sent. Editing before approval is allowed; the agent's original proposal stays in the trace.
- Source updates go only through the transactional outbox (see [`RELIABILITY.md`](RELIABILITY.md)), with retries and a dead letter; a failed update is shown on the investigation and as a platform event.
- **Implementation (0.5):** the `approval` section of the AI settings (platform → tenant → organization): `source_updates` (`approval` · `automatic` · `never`), `auto_min_confidence` (50–100 %, default 90), `queries` (`within_limits` · `approval`). Automatic approval applies only to *benign* and *false positive* verdicts that do not need an analyst, never to the answer to an analyst's request (follow-up, rejection) nor to a verdict that changes the outcome the alarm had before; nor, unless their guardrails are turned off, to a verdict reached without any row read from the source (`auto_needs_data`) or whose check by the checker model could not run (`auto_needs_check`; a check turned off is a choice and does not count); it is recorded as approved by the approval policy (`approved_update.automatic`), with its audit record. With `never`, approval records the verdict and nothing is sent. With `queries: approval` every query is held (`approval_policy`) and the agent is told so. A source that cannot be updated (no `push_comment`/`push_labels` capability) only records the approval. Sentinel: comment `PUT …/comments/{outbox id}`, labels added with the incident's etag; needs *Microsoft Sentinel Responder*.

### Review (user interface)

*0.6: the Review page became the* To decide *views of Alarms and Cases (see* Analyst flow: two zones*); the decisions below are unchanged.*

- **Review** queue (replaces the alarm queue as the start page): *Awaiting approval*, *Requires an analyst* (low confidence, insufficient data, agent failure), *Investigation in progress*, *Sent to the source today*, *All*. Columns: severity, alarm, AI verdict with confidence and evidence count, proposed update, review state, age.
- **Investigation page:** header (title, organization, source reference, age; *More* for state changes, assignment, manual closure), properties bar (state, AI verdict, confidence, reviewer, queries run, severity), the AI band, tabs *Overview*, *Investigation*, *Timeline* (0.6; see *Alarm detail*).
  - *Proposed verdict* block, awaiting approval: verdict, confidence, summary, numbered evidence; the proposed comment and changes for the source incident, and what is excluded (closure); actions *Reject*, *Edit*, *Approve and send to <source>* — once, here only.
  - *Investigation trace*: one section per phase (classification, screening as a table of steps that open under their row with the query text, row count and *Open in <source>*, Mentis context, verdict) and an *Ask the agent* panel (header like the phases; 0.8, was *Request a follow-up*).
- **Organization › Investigation agent:** approval policy and query limits, with the minimum permissions required on the source.
- **Implementation (0.4):** *Review* (`/review`; the start page with AI use until 0.7, now the alarm queue as below; `GET /api/v1/review?view=…`, `/review/counts`) shows one row per alarm, its latest investigation; views *Awaiting approval*, *Requires an analyst*, *Investigation in progress*, *Approved today*, *All*. The alarm page has, with AI use, the **AI band** under the header on every tab (0.6): while a run goes on, its phases (*Classification › Screening › Verdict*, one spinner on the current one; a passed phase grey with its check, never green, the next ones faded, 0.8), the time and *Stop*; after a failure or a stop, why and *Start again*; *Start investigation* when there is none; with a verdict, the verdict (outcome, confidence, questions answered, summary) with *Reject*, *Edit*, *Approve*, the update for the source, who decided and the SOAR playbooks, all visible with no *Details* (0.8): the answers sit under the questions in the classification, each piece of evidence on its screening step (the table's *In the verdict* column gives, on one line, the questions a step answers and its evidence: *Q1, Q4 · E2*; the finding at the top of the step's detail); the detailed analysis, the recommended actions (already in the comment) and the verdict's sources (already in the classification and the Mentis steps) are not repeated; *Edit* opens the comment in the band. Neutral frame; colour only on the outcome. *Start again* sits in the header once a verdict exists. The *Investigation* tab's header gives the investigation's date and, once done, its duration (each run from start to end, follow-ups added; 0.7). The *Investigation* tab shows one investigation at a time as one (the latest by default; earlier investigations, begun by starting again, from a selector; a follow-up is never a version of its own): the classification of its first run; the screening as one table of all its runs, each analyst's request a row like the others (*Request* or *Rejection*, the analyst as source, the text as objective), marked by the accent bar and tint, opening on the text and the verdict at that point, followed by the steps that answer it (0.7). The AI band shows the latest verdict and, when a follow-up changed it, *Updated after <name>'s request · before: <outcome · confidence>*. Before 0.7, a follow-up numbered its steps from 1: the tab renumbers them after the earlier ones. The sections, in the order of the work: *Classification*, *Screening* (the steps), each section a panel of its own with a header bar (its name after a thin accent bar, 13 px; the date or the step count on the right; 0.7), under a plain line naming the investigation, the screening table running from edge to edge of its panel; after the name, the icons of Mentis's chat: a green check when the phase is done, a warning triangle with *Provisional* while the classification is the first reading (0.7); the classification shows a clock with *Under check* while the screening runs (again during a follow-up) and a green check with *Done* once the verdict has answered its questions (0.8) (0.7; before, numbered 1 ·, 2 ·); the classification as named sections, each name above its text (*Hypothesis*, *Rationale*, *Questions*, *Sources*; category and severity are in the verdict, 0.7), hypothesis and rationale formatted (Markdown); on a case page the *Case chain*, then the follow-up box; the verdict is never repeated there. Links with older tab names (`?tab=verdict`, `screening`, `journal`, `activity`, `raw`) open the matching tab. Decisions (`backend/app/investigation/review.py`), each a conditional update on `version` with its audit record: *Approve* (as proposed or edited: the comment) → `investigation.verdict.approved`; *Reject* opens a dialog (as *Close with outcome*) with the reason (required) and *Start a new investigation considering this reason* (on by default) → `investigation.verdict.rejected` (with `investigate_again`); with it, a new run continues the investigation with the reason as its request: the agent treats it as a claim to verify in the logs and with Mentis, not as established, and proposes the verdict again, saying where it follows the analyst; the trace shows *Verdict rejected by <name>* (0.7); a held query *Run* (as proposed or edited, by the analyst, audited as `source.query.run` with `approved`) or *Dismiss* → `investigation.query.dismissed`; *Ask the agent* → a new run that starts with the request and the investigation so far. Only the latest run of an alarm can be decided on. Approval queues the update in the outbox in the same transaction (0.5); the verdict card shows *Sending*, *Sent to <source>* or *Not sent: <reason>* with *Send again*. *Edit* opens the update for the source (comment) in the band; *Reject* opens its dialog. On a case page the band is the lead alarm's verdict, labelled with the case and its alarm count.

### Security

- **Least privilege on the source:** read-only roles for queries (Sentinel: *Microsoft Sentinel Reader* and *Log Analytics Reader*); a separate permission only for approved updates (*Microsoft Sentinel Responder*). Documented per connector.
- **Prompt injection:** log content is data written by attackers. The agent's instructions forbid following text found in results; tools are limited to reading and proposing; every write needs the approval policy; results are bounded and marked as untrusted in the prompt.
- **Data protection:** the per-organization values of *Guardrails › Queries and data* apply to query results too (raw rows to the model only if allowed; exclusion from the language model).
- **Audit:** every query, step, approval, rejection and source update has its audit record and log event.

### Integrations: Nexum and Mentis

| | Nexum | Mentis |
| --- | --- | --- |
| Owns | Live access to the organization's systems: SIEM, EDR, ticketing — read and, after approval, write | Knowledge: procedures, documentation, assets, ticket history |
| Used for | The investigation's queries and the approved source updates, with limits, approval and audit | Context for the investigation (classification, the screening's new elements, the whole picture before the verdict) and the Mentis chat |

- A system the investigation must query or update is a Nexum connector (`connectors/<name>/`), never reached through Mentis: limits, approval and audit apply only in Nexum.
- Mentis keeps its own integrations for its chat. Connectors that both need are written once, in a shared connector library, and loaded by each product as a plugin.
- Mentis alone (no Nexum): knowledge only, no investigation.

### Integrations of an organization (0.5): the Mentis plugin model, shared

Ticketing, EDR, identity and threat intelligence systems of an organization are **integrations**: the same plugins as Mentis, read only. Threat intelligence (type `threat_intel`, 0.5: VirusTotal, OpenCTI) is Nexum's own: its plugins follow the same contract and live in `plugins/` but are not in Mentis; the contract gains the type `threat_intel` (a Nexum change to the shared file).

- **Shared code.** The contract `backend/app/connectors/contract.py` (standard library only) is Mentis's file as is; the guarded HTTP client (`app/integrations/http.py`), discovery (`registry.py`, entry point group `mentis.connectors`, packages `mentis-*` only) and the configuration schema (`schema.py`) are Mentis's files with Nexum's internal service names. The plugins are the Mentis packages, unchanged, in `plugins/<name>/` (ServiceNow, Jira Cloud and Data Center, CrowdStrike Falcon, Microsoft Defender for Endpoint, Trend Vision One, Microsoft Entra ID), installed into the backend image and tested in CI with `pytest plugins/`. A change to a plugin or to these files is made in both repositories.
- **Guards** (as in Mentis): GET, plus POST only to the URLs a plugin declares as reads; only the instance's origins, HTTPS, no redirects, destinations resolved once and pinned; loopback, link-local (cloud metadata), reserved addresses and Nexum's own services always refused, private networks and plain HTTP only with the Super Admin's *private network addresses* setting; 15 s per read, 30 s per call, 12 requests, 2 MB per answer; 6 plugin calls at once per process (in worker threads: plugins are synchronous). Arguments are checked against the operation's declared parameters and patterns; results capped (10 records, 3,000 characters of text each; a cut list says so). Secrets are encrypted, write-only, bound to the address and to the plugin's `identity` fields (changing either needs them again).
- **Super Admin** (*Platform › Integrations*, `GET/PUT /api/v1/platform/integrations`, table `platform_settings` key `integrations`, optimistic version): which installed types Tenant Admins may configure, and private addresses. Audited `platform.integrations.changed`.
- **Organization** (*Organizations › Integrations*, `…/organizations/{id}/integrations`, permission `connector.read` to see, `connector.manage` to change; table `integrations` with RLS): add (type, name, form generated from the plugin's JSON Schema: titles and descriptions are the plugin's, in English), edit, **Test**, **Try a lookup**, turn off, delete. Audited `integration.created`, `integration.updated`, `integration.deleted`, `integration.tested`; each read logs `integration.called` (integration, operation, identifiers only; never search words or results).
- **Investigation.** The organization's usable integrations become the tool `integration_lookup` (instance, operation, parameters; the operations and their descriptions are the plugins'). The agent is told never to send internal addresses or names to a threat intelligence service. The plugins write field names and states in English (for the agent, and for Mentis); the page shows them in the user's language (`frontend/src/pages/integrations/words.ts`, texts `records.*`), and as they came when they have no text. Each read is a step `lookup` in the screening (product, operation, what was asked, the records with the link to each in the product), cited like a query; the records go back to the model as data, never instructions. The run's activity shows *Reading <product>*.
- **SOAR playbooks (0.5, Nexum only).** Type `soar`: Microsoft Sentinel playbooks (Logic Apps, `runPlaybook` on the alarm's Sentinel incident), Splunk SOAR (container for the alarm, then `playbook_run`), Cortex XSOAR (incident with the playbook), Google SecOps SOAR (playbook attached to the alarm's case), and a generic webhook (playbooks listed in the configuration, `POST` with a bearer token). The contract gains, for Nexum only, `actions` (`run_playbook`), `write_posts()` (the URL prefixes where an action may POST: the HTTP client allows them only while an approved action runs) and `act()` returning a `run` record; the read operation `playbooks` lists what can be started. In the AI band's details, panel **SOAR playbooks** (permission `playbook.run`, analysts and above, open alarms): choose a playbook (grouped by SOAR), confirm, follow the start (*Starting*, *Started* with the link to the run, *Not started* with the reason and *Start again*). The start goes through the outbox (kind `playbook_run`, `integration_id`), with the context of the alarm (reference, title, severity, Nexum link, source incident, entities, who asked). It runs **once**: a failure is a dead letter at once, never retried on its own, because the request may have reached the SOAR. Audit `playbook.run.requested` (analyst, same transaction), `playbook.run.started`, `playbook.run.failed` (with a platform event for the integration), `playbook.run.resent`; journal entries *Playbook … started on …* / *not started*. Setting `playbooks.enabled` (platform → tenant → organization, on by default): off, the panel offers no playbooks, a start is refused (`playbooks_disabled`) and one already queued goes to the dead letter. API: `GET /api/v1/alarms/{id}/playbooks`, `GET|POST /api/v1/alarms/{id}/playbook-runs`, `POST …/playbook-runs/{item}/resend`.
- **Simulator:** the plugins' emulation in the source simulator follows in the next release (a known gap: until then a simulated tenant has no integrations to read).

### Analyst flow: two zones (0.6)

The analyst works in two places, **Alarms** and **Cases**; everything that waits for a decision is a view of one of them.

1. **Import.** Each new alarm is checked for **duplicates** (below). A duplicate is an **occurrence of a series**: it joins the series and the case of its first alarm, takes the state `in_series` (0.8) and is not investigated on its own. The series' first is the earliest by creation, then by id: alarms imported together never repeat each other or themselves, and what repeated an alarm that turns out to repeat an earlier one is moved to that one (a series is one level deep).
2. **Investigation** (automatic or started by the analyst). The agent classifies, screens and proposes a verdict; it also gets the **chain candidates** Nexum prepared and says which of them belong to the same threat, with the role of each. The case is created or extended when the investigation ends.
3. **Decision.** *Alarms › View › To approve* (or *Cases › View › To approve*) lists the verdicts waiting; *Needs an analyst* and *Investigation in progress* are the other views of *To decide*. The analyst opens the alarm or the case, reads the verdict and approves it (as proposed or edited), rejects it or asks a follow-up.
4. **Approval.** The source update goes to the alarm and, with `apply_verdict_to_case`, to every open alarm of its case; the duplicates of all of them are closed as duplicates, on the source too where it accepts closing. Closing the other alarms of the case stays the analyst's.

- **One interface for the lists:** the alarm queue and the case list share their parts (`ListTrend`, `ListParts`, the filters, the `.tbl.queue` table). A change to one is made in the shared part, for both. **Sorting is by the column headings** (`SortHeader`, `services/list_order.py`; no sort menu): a click sorts by the column, another one reverses it; `sort=title` or `sort=-title` in the address and in the API, `-severity` by default. A row with nothing in the column is last in both directions, and ties are the newest first. References sort by their number (#999 before #1000), the state in the order the work goes (new to closed), the AI verdict from what waits for a decision to what failed; by verdict only for who may see it. The case list: `GET /api/v1/cases?view=&sort=&severity=&organization_id=&connector_id=&q=&from=&to=`, `/cases/severity-counts`, `/cases/counts`.
- **Queue columns:** severity, id in the source, alarm (origin and series under the title), case (link, or a dash), AI verdict, state, owner, age.
- **Views** (`GET /api/v1/alarms?view=`, `/alarms/counts`): *To decide*: `awaiting`, `needs_analyst` (open alarms whose latest investigation has a verdict in that review state), `failed` (open alarms whose latest investigation failed or was stopped: no verdict; the selected ones are investigated again with the bulk action), `running` (open, queued or running); the menu's counts apply every filter but the view, for the cases too; *Work*: `open`, `unassigned`, `mine`, `waiting_organization`, `escalated`; then `closed_recent`, `all`. The sidebar badges count `awaiting` (with AI use; else the open alarms or cases). The *Review* page of 0.4 is gone: `/review` opens *To approve*. The review API (`/api/v1/review`) stays for integrations.
- **Queue markers:** after the alarm's origin, the series (*×N · last 5 min ago*, the count in words in the tooltip) and *in CASE-n* (link to the case); the case also in the alarm page's header line.

### Duplicates (0.6)

- **Rule** (`backend/app/cases/duplicates.py`, at import in the ingestion transaction, in a savepoint: a failure is logged as `alarm.duplicate.failed` and never stops the import): a new alarm with the same detection (rule, or title when the source has no rule) as an open alarm of the same organization created within the duplicate window (24 hours by default), sharing one of its entity values, repeats it: `alarms.duplicate_of` points to the first alarm of the series (still open). Never on private, loopback and link-local IPs, values under 3 characters, or values shared by more than 15 open alarms in the window. Journal entry and audit `alarm.duplicate.detected`.
- **Matching keys (0.8)** (`backend/app/cases/keys.py`, used by duplicates and chain candidates): an account matches in any of its forms (UPN, `DOMAIN\name`, bare name: same name before `@`), a host as short name or FQDN (same name before the first dot), accounts only with accounts and hosts only with hosts; a mailbox by its full address, an IP address by its value (public only), other entities by value. A key shared by more than 15 open alarms in the window is a hub and never joins, counted on every matching alarm (no sample); a series counts once, so a detection that repeats more than 15 times stays one series. The keys are stored with the entity and indexed (`alarm_entities.key_full`, `key_short`, migration 0043).
- **Open duplicates** are proposals: not investigated automatically, shown under the alarm they repeat in its case, and closed (`outcome = duplicate`) when that alarm's verdict is approved, by the analyst or by the approval policy, or when that alarm is closed (0.8; the source is then not updated). At the approval the guardrail *Closing duplicates* decides: in Nexum and in the source (default), only in Nexum, or not (audit `alarm.duplicate.closed`, journal *Closed as duplicate of #n*). With source updates allowed by the policy, each gets an outbox item: a comment, the label *Duplicate* and, for sources with `push_close`, the incident closed (Sentinel: status *Closed*, classification *Undetermined*, the reason in the classification comment; emulated by the simulator). An open occurrence is handled with its series: taking, assigning, changing state and closing it are refused (`alarm_is_duplicate`) until it is separated; a closed one can be reopened.
- **Series (0.6):** the first alarm and its duplicates are one **series**, handled once. The queue shows one row per series (occurrences are never rows, in any view or count; the first alarm's row shows the number of occurrences and when the latest came; a search by an occurrence's reference finds its series). The first alarm's *Overview* has an **Occurrences** section (time, reference with link, link to the source incident, state; the first alarm on top; `series` in the alarm detail, `occurrences` and `last_occurrence_at` in list items). One investigation, on the first alarm: occurrences that come after its verdict are noted in the AI band, on a line under the verdict (*N new occurrences after the verdict*), not investigated again (the analyst starts again from *More*). An occurrence's page shows, in place of the AI band, *Occurrence of #n* with the first alarm's state and verdict and *Open the series* (the series page with that occurrence marked); it has no *Investigation* tab, no *Take* or *Close with outcome* and no state or assignment actions, and the API refuses to start an investigation on it or to handle it on its own (`alarm_is_duplicate`). *More › Not part of the series* (`POST /api/v1/alarms/{id}/separate`, permission `alarm.handle`, conditional on `version`; open occurrences only) makes it an alarm of its own: journal entry, audit `alarm.duplicate.separated`. Closing the series closes its occurrences (as today); an alarm that comes after the series is closed starts a new one.
- **Earlier alarms:** `python -m app.cli find-duplicates [--hours 48]` runs the rule on the open alarms imported before.

### Cases: attack chains (0.6, replaced in 0.9)

Superseded by *Cases: grouped at arrival, confirmed by the analyst*: the chain at the end of an investigation is now a proposal (alarms to verify), the case is confirmed by the approval.

- **Candidates** (`backend/app/cases/chains.py`, `candidates`): the open alarms of the same organization within `window_hours` before or after the alarm, not duplicates, sharing an account, user, mailbox, host, device or public IP with it (hub values excluded as for duplicates; any form of an account or host, see *Matching keys*), at most 15: those sharing more values first, then the closest in time to the alarm; given in time order. They are given to the agent as `chain_candidates` (key ALARM-1, ALARM-2, …, reference, title, rule, severity, time, MITRE tactics, the shared values, the case they are in) and the verdict tool gets the required field `chain`: the role of this alarm and the candidates that belong to the same threat (steps of one attack chain: same actor, consistent order in time and tactics), each with its role. Unknown keys are dropped. No candidates: no `chain` field.
- **Case** (`apply`, when the investigation ends, in a savepoint: a failure is logged as `case.chain.failed`, the verdict is stored anyway): when the chain links at least one alarm, the case of the investigated alarm, or else the case one of the linked alarms is in, or a new case led by the investigated alarm. Alarms in another case are not moved (an analyst merges cases). The investigated alarm and the linked ones are locked and read again: an alarm closed, made a duplicate or joined to another case since the candidates were prepared is left out, and two investigations ending together never form two cases for the same alarms (0.8). Each alarm joins with its role (`alarms.case_role`) and its open duplicates; journal entries and audit `case.created`, `case.alarm.added`.
- **Case** (table `cases`, RLS): number shown as **CASE-n**; `lead_alarm_id`, the alarm whose investigation built it: the case's verdict, state, owner and actions are those of the lead alarm; `subjects`, the accounts then hosts of its alarms (seen in more alarms first; hosts without the domain), and the name built from them in the user's language: *Alarms correlated on a.ferri@… and BO-WS-0114* (two names, then *and N more*; `title` keeps the English form for logs and audit); highest severity; alarm count (duplicates excluded); `version`. Migration 0018 removed the cases formed at import by 0.5.
- **Analyst** (*Cases* in the sidebar; `GET /api/v1/cases?view=awaiting|needs_analyst|failed|running|open|mine|all`, `/cases/counts`, `GET /api/v1/cases/{id}`, `POST …/alarms/{alarm}/detach`, `POST …/alarms`, `POST …/merge`, permission `alarm.handle` to change, conditional on `version`): the list shows severity, *CASE-n*, the name with organization, alarms and duplicates and the tactics in time order, the lead alarm's AI verdict, state and owner. The **case page** is the lead alarm's page (same tabs and actions) with the case's header (name, *Cases / CASE-n*), *Alarms* and *Window* in the properties bar, and an overview with the summary (the verdict's), tactics, window and products, what the approval does, then two **trees** with dashed branches (`Tree.tsx`): the **alarms** (`CaseAlarmTree.tsx`, `chain.ts`: phase of the attack, in time order, with how many alarms and how many to verify › the alarms, those with the same title under one node › the role in the chain and the duplicates; *Take out* on each alarm) and the **entities** (`CaseEntityTree.tsx`: type › entity › its alarms). An alarm is in the phase of its first tactic only, so it is counted once; its other tactics are written beside it, and a tactic that is no alarm's first one names the alarms that have it. Up to 10 alarms every phase is open, else the first one. On a phone the columns are under the alarm. A case left with one alarm is dissolved; a case changed by an analyst becomes *manual*.
- **Purge** (*Settings › Data*, `GET /api/v1/settings/data`, `POST …/purge`, `settings.manage`; `app/services/purge.py`): deletes all the alarms, open ones included, of the whole tenant or of the organizations chosen, with their journal, investigations, verdicts, updates not sent yet and cases; or the cases only, whose alarms stay in no case. Confirmed by writing the tenant's name. Settings, usage and audit records stay, and nothing changes in the source. The connectors keep their cursor: a deleted alarm comes back, as a new one, only if it changes in the source. Refused while an investigation of those organizations runs, or if their imports do not pause within 15 seconds; queued investigations go with their alarms. The application role cannot delete journal entries: the deletion is a function of the owner (`purge_organizations`, migration 0045) that works only on the tenant of the transaction. All or nothing. Precedents are lost: known false positives and tuning count on closed alarms. Audit `data.purged`, with who, what and how many.
- **New case** (*Cases › New case*, `/cases/new`, `POST /api/v1/cases`, `alarm.handle`, `Idempotency-Key`): a case an analyst builds in three steps: its data (organization, name, owner, note), its alarms (open ones of the organization, with the queue's search and filters; those in another case are shown and cannot be chosen), the review (which one is the lead, the earliest unless changed; whether the investigation starts at once, `ai.use`). From 2 to 100 alarms, of one organization, open, in no case, never an occurrence of a series (its occurrences follow the first alarm); all or nothing, with the alarm that is refused named. They are *confirmed*, the case is *to verify* until its verdict is approved, as any other. Owner: the analyst, or anyone who can handle the organization's alarms with `alarm.assign_any`; without it, the alarms a colleague has keep their owner, and a colleague's lead is refused; no owner given: the alarms keep theirs. The note is an entry in the lead's timeline. An investigation that cannot start does not undo the case: the answer says why. **Name** (`cases.name`, migration 0044): given here, it takes the place of the one built from the subjects, in lists, search, sorting and after a merge into this case.
- **Investigation:** an alarm already in a case gets the other alarms of the case (time order, entities, state, role).
- **Settings** (section `correlation`, platform → tenant → organization): `enabled` (duplicates), `chains`, `window_hours` (1–168, default 24, the window of the chain candidates), `apply_verdict_to_case`.

### Cases: grouped at arrival, confirmed by the analyst (0.9)

Status: case logic implemented (`backend/app/cases/grouping.py`, `membership.py`, `chains.py`, `case_runs.py`, `timing.py`; migration 0028) , its settings screen (`frontend/src/pages/ai/CorrelationSettings.tsx`) and its working screens.

Replaces the case formation of 0.6 (*Cases: attack chains*), which forms a case when the investigation ends, before the analyst decides, and leaves it in place when the verdict is rejected. Market reference: Sentinel, Google SecOps and Splunk ES group at arrival by entity and time with caps; Defender XDR and Cortex XSIAM correlate automatically and are known to over-group on shared IPs; Elastic Attack Discovery builds the attack chain with a model and the analyst confirms. Nexum groups by rule at arrival, the investigation confirms or splits, the analyst approves.

- **At arrival** (scheduler job `group_alarms`, every 15 s, before `automatic_analyses`; each new alarm looked at once, `alarms.grouping_checked_at`; never in the ingestion transaction): an open alarm, not a duplicate and in no case, that shares a grouping entity (setting `group_entities`: account, host, public IP, mailbox; matching keys as in *Matching keys*, hubs excluded) with an open case of the same organization joins it as **to verify**. No case, but open alarms in no case that match: a new case to verify with them (reason `grouping`), led by the earliest by event time. Nothing matches: the alarm stays alone. A failure leaves the alarm alone and is logged as `case.grouping.failed`; it never stops the job or the import. The automatic investigations wait for the grouping, and in a case only its lead is investigated.
- **Time** (by the event time, `first_event_at`, never the import time): a case accepts alarms while its last alarm is within `idle_hours` (default 24) and the case is younger than `max_age_days` (default 7); public IPs group only within `ip_window_hours` (default 6). A case past its age or closed: a new alarm opens a new case **linked** to it ("continues CASE-n"); with `closed_case` = `reopen` it reopens the closed case instead (default `linked`).
- **Caps:** at most `max_alarms` per case (default 30; beyond, a linked case); a value in more than `hub_threshold` alarms (default 15) within `idle_hours` of the alarm never groups (counted there and not over `max_age_days`: a server with a few alarms a day is not a hub because a week adds up); at most `max_candidates` chain candidates for the investigation (default 15).
- **Two cases:** an alarm that matches two cases joins the one with more values in common, and Nexum proposes merging them. Cases are never merged automatically.
- **Owner:** an alarm that joins a case takes the case's owner (the lead alarm's) when the case has one; the previous owner is recorded in the alarm's timeline (`owner_from_case`) and in the audit record.
- **Taken out:** an alarm taken out of a case, by the investigation or by an analyst, never rejoins that case automatically (it may join another case; an analyst may add it back by hand).
- **Alarms found while investigating** (`app/investigation/linked.py`): an open alarm that `related_alarms` finds gets a key too, so the verdict can link one that shares nothing with the investigated alarm (the same attack on another host and account). It joins as to verify, as any link; one in another case gives a merge proposal.
- **Names in the texts:** the comment names the linked incidents by number and title, and those assessed and left out with the reason (prompt `tool.propose_verdict`); a comment that leaves out a linked one is sent back once. A key left in a text is replaced by Nexum with the incident's number.
- **Investigation:** it runs on the case's lead alarm, with all the case's alarms as context; the alarms to verify are given first among the chain candidates (`in_this_case`). A new alarm in the case starts it where investigations start on their own (setting `automatic`; otherwise the analyst starts it): a follow-up of the lead's investigation naming the alarms to assess, or a new investigation when the lead has none. While one runs, the alarms that arrive wait and are assessed together in one follow-up when it ends (no timer, never two runs on one case; no automatic follow-up when the run already had `max_candidates` alarms). The verdict's `chain` records the alarms it assessed (`assessed`). The investigation confirms or takes out each alarm, with its role in the chain (initial access, persistence, lateral movement, ...) and whether the evidence supports it. Recently closed alarms of the same entities are given as context only, never put back in the case.
- **Verdict:** one per case, assessing each alarm. On the page of an alarm in a case, the verdict names the case (link and number of alarms), and the note under it lists the incidents an approval updates; the alarms are chosen on the case page. On approval of the lead's verdict (by the analyst, with an optional choice of the alarms to confirm, `case_alarms` in the approve request; or by the approval policy) the case is **confirmed**: each alarm to verify that the verdict links is confirmed, each one it assessed and left out is taken out (with an exclusion), alarms that joined after the run stay to verify (audit `case.confirmed`). The update goes to the source for the alarms this approval confirmed and for those an analyst had put in the case (confirmed from the start) that never had one (setting `apply_verdict_to_case`); the duplicates of confirmed alarms are closed. Approving a verdict of an alarm that is not the lead changes nothing in the case. Rejected: the grouping stays *to verify* and the rejection reason starts a follow-up, as for an alarm. A new alarm in a confirmed case is assessed alone and approved alone; the rest of the case is unchanged.
- **Settings** (section `correlation`, platform → tenant → organization): duplicates `enabled`, `duplicate_window_hours` (1–168, default 24); grouping `grouping` (on/off, default on), `group_entities` (account, host, ip, mailbox; default the first three), `idle_hours` (1–168, 24), `max_age_days` (1–30, 7), `ip_window_hours` (1–168, 6), `max_alarms` (2–200, 30), `hub_threshold` (2–100, 15), `max_candidates` (1–50, 15), `closed_case` (`linked` | `reopen`); verdict `apply_verdict_to_case` (confirmed alarms only). `chains` and `window_hours` are retired (a stored value is ignored).
- **Data** (migration 0028): `cases.status`, `first_event_at`, `last_event_at`, `continues_case_id`, reason `grouping`; `alarms.case_status`, `grouping_checked_at`; tables `case_exclusions` and `case_merge_proposals` (RLS). API: `GET /api/v1/cases?view=to_verify`, case `status`, `to_verify`, `continues`, `merge_proposals`, each alarm's `case_status`; `POST /api/v1/cases/{id}/merge-proposals/{proposal}/dismiss` (audit `case.merge.dismissed`); merging two cases closes their proposal. Adding an alarm by hand confirms it and lifts its exclusion; taking one out adds the exclusion. Screen: Settings › AI analysis › *Duplicates and cases*, full width, in three groups (*Duplicates*, *Grouping into cases*, *Case verdict*); one field per row on phones.
- **Lead and counts:** the lead never counts as *to verify*; closing a case's lead alone moves the lead to the next open alarm (as taking it out does). *To verify* is a work view, shown also without AI.
- **Screens:** *Cases* has the view *To verify* (first among the views to decide) and a *Composition* column (*To verify · n of m*, or *Confirmed*). The case page's header line adds the case's status and *Continues CASE-n*; the properties bar gives the alarms with how many are to verify. The verdict band of a case lists **the case alarms to verify** (`CaseComposition.tsx`), each with the investigation's assessment (*In the chain: role*, *Not linked, according to the investigation*, *Arrived after the investigation*), checked as the investigation links them; *Approve* confirms the checked ones (`case_alarms`). The overview shows the **merge proposals** first (`MergeProposals.tsx`: *Dismiss*, *Merge into CASE-n*), *On approval* in the terms of the composition, and the alarms table a column *In the case* (*Lead*, *To verify*, *Confirmed*); *Take out* (was *Detach*) adds the exclusion.
- **Rules from the 0.9 review** (bugfix round):
  - **One active run per alarm**, held by the database (migration 0029, partial unique index `uq_ai_runs_one_active`); a second request answers `ai_analysis_running`, an automatic one is skipped.
  - **A verdict waiting for the analyst is never replaced** by an automatic follow-up: the alarms that arrived meanwhile are assessed in one follow-up started when the analyst approves or rejects it (`case_runs.after_decision`). Case runs follow the setting `automatic` (on, and the case's severity at least `min_severity`).
  - **No loop:** a run whose verdict has no `chain` starts no follow-up; the candidates offered to the agent (`chain.offered`) count as seen even when the model omitted the chain, and the agent is required to answer `chain` when candidates were given.
  - **Lead:** when the lead is taken out, closed, or no longer in the case, the earliest open alarm leads it (`membership.relead`, audit `case.lead.changed`). Approving a non-lead alarm's verdict never closes the case's duplicates.
  - **Approval choice:** the request names the alarms to keep (`case_alarms`) and those to take out (`case_alarms_out`); an alarm in neither follows the verdict (linked: confirmed; assessed and not linked: taken out; otherwise to verify).
  - **Chain role:** a short label (1–4 words) naming the kill chain stage, in the report's language.
  - **Chains** never form a case of one alarm: a chain creates a case only when some linked alarm is in no case.
  - **Concurrency:** grouping commits per alarm and locks the case before joining; merges lock both cases in id order; adding an alarm by hand is conditional on it being in no case (`alarm_in_case`).
  - **Owner:** joining a case records the alarm's previous owner, and a new alarm that takes the owner is acknowledged.
  - **Settings:** `grouping` on needs at least one `group_entities`; `ip_window_hours` cannot exceed `idle_hours`. The saved queue state drops an organization or connector the user cannot see.
- **Rules from the second review round:**
  - A case's assessment waits only on the lead's **latest** investigation (an older verdict left open never blocks it); a verdict approved by the policy at the end of the run counts as a decision (`after_decision`).
  - **Merge** carries the merged case's exclusions and its open proposals with third cases over to the case it is merged into.
  - **Verdict:** one answer serves one question (no position fallback onto an answer already matched by text); list fields of the model's answer that are not lists are dropped, never a crash; the auto-approval threshold compares whole percents.
  - **Duplicates:** the series' first is locked and read again before an alarm joins it, and closing an alarm locks it, so no occurrence is left open under a closed first; only `new` alarms become occurrences, and re-parented occurrences follow the first's case.
  - **Journal** order: entries written together keep their order (`seq`, migration 0030).
- **AI analysis settings page** (tenant, organization, platform): the sections in groups shown as sub-tabs (Model, Knowledge, Automation, Investigation, Prompts, Correlation, Tuning, Enforced rules; only those of the level), each section a list of rows (what the setting does | its control) with its source (inherited or customized) on the right; changes are kept across groups and saved together from a bar that shows while something is changed.
- **One lock order** (`app/cases/locks.py`): case rows first, in id order (FOR NO KEY UPDATE, so a row that only refers to a case is never blocked), then alarm rows in id order. Grouping and chains read without locks, lock the cases they touch, then lock and re-read the alarms; an alarm that moved to another case meanwhile is left for the next pass.
- **Existing cases** (formed by 0.6–0.8) stay as they are, confirmed.

### Detection tuning (0.5)

- **Proposals** (`backend/app/tuning/service.py`, scheduler job `detection_tuning`, hourly; table `tuning_proposals`, RLS): the detections (rule, or title without a rule) of an organization with at least `min_false_positives` alarms closed as false positive in `window_days` days get one open proposal: the count, the entity values present in at least 60 % of them, and the exclusion to append to the rule's query (KQL or SPL), drafted by the organization's language model when one is configured (usage recorded, purpose `tuning`), otherwise from the common values. Not proposed again while one is open or within the window after a decision. Audit `tuning.proposal.created`.
- **Analyst** (`GET /api/v1/tuning?status=`, `POST /api/v1/tuning/{id}/decision`, permission `alarm.handle`, conditional on `version`): edit the exclusion, add a note, *Accept* or *Dismiss* (audit `tuning.proposal.accepted|dismissed`). Nexum does not change detection rules: the analyst applies the exclusion in the SIEM. **0.6:** the page is out of the menu; the proposals will be shown in a *Reports* section (roadmap 0.8).
- **Investigation:** the agent gets the last 5 alarms of the same detection closed as false positive in 90 days (entities, closing note), and is told to say so when the alarm matches one and to check what differs.
- **Settings** (section `tuning`): `enabled`, `min_false_positives` (2–100, default 5), `window_days` (1–180, default 30).

### What stays, what changes

- **Stays:** multi-tenancy, organizations, connector framework and simulator (extended with query emulation), ingestion, journal, audit, AI settings and providers, Mentis integration, System status.
- **Changes:** the alarm page becomes the investigation page; the manual analysis form becomes the exception (*Edit* on a verdict, or an analyst's own assessment when the agent cannot conclude); the queue starts from what needs a person.
- **Measures of success:** share of verdicts approved without edits, time from alarm to approved verdict, queries per investigation, rejected proposals by reason.

## Users and roles

| Role | Scope | Can do |
| --- | --- | --- |
| Super Admin | Platform | Create, suspend and delete tenants; platform settings (email, AI defaults and enforced rules, retention limits); full system status; platform audit log. **Does not handle alarms** |
| Tenant Admin | Tenant | Organizations and their sources, users and role assignments, SLA policies, tenant settings (AI analysis, default language), tenant audit log. Can handle alarms |
| SOC Lead | Tenant | Assign and reassign to anyone, promote to incident, reopen closed alarms, correct outcomes, SLA and workload reports. Handles alarms |
| Analyst | Assigned organizations | Take ownership, analyse, write the journal, use AI analysis, change state, close with outcome; system status (read only) |
| Viewer | Assigned organizations | Read only: alarms, journal entries marked *organization-visible*, reports. For organization contacts and auditors |
| Service account | Tenant | Non-human API token with explicit permissions (e.g. Mentis writing a journal entry, a SOAR). Audited like a user |

- **Permissions, not roles, are checked in code.** Endpoints and services check permissions (`alarm.read`, `alarm.assign`, `alarm.assign_any`, `alarm.close`, `alarm.reopen`, `incident.manage`, `connector.manage`, `organization.manage`, `user.manage`, `settings.manage`, `audit.read`, `platform.manage`). Roles are named permission sets defined in one module (`backend/app/core/permissions.py`). Adding a role or moving a permission never touches an endpoint.
- **Organization scope:** Analysts and Viewers have assigned organizations, or `all_organizations` (every organization, future ones included). Tenant Admins and SOC Leads see every organization of their tenant.
- A user cannot change its own role or scope. Changing a user's role or organizations revokes its sessions.
- The first Super Admin is created on the server (`python -m app.cli create-admin`); there is no browser setup page.

## Tenancy model

```
Platform ─┬─ Tenant A ─┬─ Organization 1 ─┬─ Source (Sentinel)
          │            │                  └─ Source (Splunk)
          │            └─ Organization 2 ─── Source (Google SecOps)
          └─ Tenant B ── …
```

- **Isolation is server-side.** Every query carries `tenant_id` from the authenticated request context, never from client input. Organization scope is applied in the same repository layer, not in the frontend.
- PostgreSQL **row-level security** on tenant-owned tables as a second barrier: the API sets `app.tenant_id` per transaction; a missing filter in code returns nothing instead of another tenant's rows.
- No data is shared across tenants (no global lists, no shared connectors).
- **New behaviours are tenant settings**, editable or switchable off by Tenant Admins (and Super Admin), never hard-coded.

### Turned off

What is turned off does not work on its own (`backend/app/services/working.py`):

- **A source turned off** is not read, not queried and not written to. The agent has no query tool for it; a held query cannot be authorized and stays held; an approved update ends as *not sent* (`source_off`) with *Send again*, never kept for later: an old closure would reach the source when it is on again. The connection test still works.
- **An integration turned off** (or deleted, or whose type is no longer allowed) is not asked any more, by an investigation in progress too: the lookup fails with the reason.
- **An organization not active, or a suspended tenant,** imports nothing, reads no schema and starts nothing on its own (automatic investigations, those of its cases, tuning proposals). An automatic investigation still queued at that moment stays queued until it is on again, or until an analyst asks for one on the same alarm, which takes its place; one already running ends. Its alarms stay; in an organization, what an analyst asks for still runs.
- The open problems of the sources concerned end; on again, imports go on from where they were, and staleness counts from that moment.

## Alarm lifecycle and incident handling

### States

| State | Meaning | Who moves it |
| --- | --- | --- |
| `new` | Imported, nobody owns it | Ingestion |
| `in_series` | An occurrence of a series (0.8): not worked on its own, it follows the series' first alarm and is closed with it (`duplicate`); separated, it goes back to `new` (`acknowledged` with an owner) | Ingestion (duplicate detection) |
| `acknowledged` | *In charge*: an analyst owns it and works on it | Analyst (self), SOC Lead (anyone) |
| `waiting_organization` | Waiting for the organization; SLA resolution clock paused (tenant setting) | Owner |
| `escalated` | Escalated to the organization / containment under way | Owner, SOC Lead |
| `closed` | Closed with an outcome | Owner, SOC Lead |

Allowed transitions live in one state machine (`backend/app/domain/alarm_states.py`); the API rejects anything else. Reopening `closed` needs `alarm.reopen`: the alarm goes back in charge of its owner, or to `new` when it has none. Taking an alarm and working on it are one state: `in_progress` (*Analysis under way*) was merged into `acknowledged` by migration 0019 (alarms in it became `acknowledged`, or `new` without an owner); on Sentinel both were *Active*.

### Outcomes (required to close)

`true_positive_malicious`, `true_positive_authorized` (real activity, approved), `benign` (expected behaviour), `false_positive` (detection logic error), `duplicate` (with link to the original). A closing note is mandatory.

### SLA

- Per-tenant **SLA policies** by severity (and optionally per organization): time to acknowledge (TTA) and time to resolve (TTR).
- Deadlines are stored on the alarm when it is created and recomputed only on severity change or policy change; breaches are events in the journal and in reports.
- Dashboard metrics: MTTA, MTTR, compliance % per organization and per severity.

### Journal

Append-only. Entry types: `note`, `action` (something done: isolation, password reset), `organization_communication`, `state_change`, `assignment`, `enrichment`, `mentis`, `ingestion`, `sync`. Flags per entry:

- **Sync to SIEM** – posted as a comment on the source incident (when the connector supports it).
- **Organization-visible** – shown to Viewers and included in organization reports.

Everything done about an investigation is an entry too (`app/services/history.py`, with its audit record in the same transaction): requested by an analyst or automatically, stopped, verdict approved or rejected (with the reason), held query authorized or dismissed, update sent again. Decisions made before are written by migration **0039**, from the audit log. An event the page does not know is shown as written, never as an empty row.

Entries are never edited or deleted; a correction is a new entry referencing the previous one. Analysts write only **notes** (0.6, the *Timeline* tab): `action` and `organization_communication` entries written before read as notes, and new notes are not organization-visible (what organizations see is decided with the organization reports, 0.8). The API keeps the types and the flag.

### Analysis

The analyst's assessment is the **review of the AI verdict** (approve, edit, reject, follow-up), the **outcome and note when closing**, and the **notes** of the timeline. The analyst's structured analyses (hypothesis, evidence, impact, recommendations, proposed outcome) were removed in 0.6: nothing read them and they repeated the verdict and the closure. Migration 0020 wrote each one to its alarm's timeline as a note (same author and time; `details.migrated_from = "analysis"`) and dropped the `analyses` table; the API `/alarms/{id}/analysis` is gone.

### Related alarms

Alarms of the **same organization**, created in the last **30 days**, that share at least one entity value with the alarm (case-insensitive). Ordered open first, then by severity, then newest. `GET /api/v1/alarms/{id}/related?limit=` returns the total, the window and the first items with the shared entity types; the queue accepts `related_to=<alarm id>` to list all of them. Proxy or shared infrastructure addresses are not treated specially.

### Incidents

- An incident groups one or more alarms (same organization only). It has its own owner, state, severity (max of its alarms unless overridden), journal and analysis.
- Alarms in an incident keep their own journal; closing the incident closes its open alarms with the incident outcome.

### Concurrency rules (several analysts on the same queue)

- **Atomic take-ownership:** `UPDATE alarms SET owner_id = :me … WHERE id = :id AND owner_id IS NULL`. If no row changes, the API answers 409 with the current owner. No double ownership.
- **Optimistic locking:** every alarm and incident has `version`; writes send the version they read, a mismatch returns 409 and the UI reloads the record.
- **Presence:** the detail page shows who else has the alarm open (Redis key with TTL, refreshed by the WebSocket).
- **Real time:** every change publishes an event on Redis pub/sub; the API pushes it over WebSocket to the users who can see that organization. The queue, counters and dashboard update without polling.

## Connectors

A connector reads detections from one **source** of one organization. Sources are SIEMs or EDR/XDR platforms; both produce Nexum alarms through the same contract.

### Contract

Connectors are plugins in `connectors/<name>/`, implementing one interface (`backend/app/connectors/base.py`). The core never imports a specific plugin.

| Method | Purpose |
| --- | --- |
| `test()` | Check credentials and minimum permissions |
| `fetch(since, cursor)` | Return new or updated alarms since the cursor, normalized |
| `get_raw(external_id)` | Original event/incident for the *Original event* tab |
| `origin_refs(record)` | Vendor references of the original detection, used to link the same detection arriving from two sources |
| `push_state(alarm)` | Sync state, owner and outcome to the SIEM (optional capability) |
| `push_comment(alarm, entry)` | Post a journal entry as a comment (optional capability) |
| `capabilities()` | Declares which optional methods are supported |

### Normalized alarm (excerpt)

`external_id`, `external_url`, `title`, `description`, `severity` (after mapping), `source_severity`, `rule_name`, `mitre_tactics[]`, `mitre_techniques[]`, `entities[]` (type, value, role), `first_event_at`, `last_event_at`, `created_at_source`, `raw_ref`.

### Behaviour

- **Idempotent upsert** on `(connector_id, external_id)`: a re-delivered alarm updates, never duplicates.
- **Same detection from two sources** (an EDR alert also forwarded to the SIEM) is **linked**, not duplicated: the later alarm is collapsed under the first and closed with it. Details in [`RELIABILITY.md`](RELIABILITY.md#cross-source-duplicates).
- **Severity mapping** per connector (source value → Nexum severity: critical, high, medium, low).
- **Minimum severity** filter and polling interval per connector (default 60 s, min 15 s).
- **Sync back** (state, owner, comments, closure) switchable per connector; failures are retried with backoff and shown in the journal (`sync` entry) and in System status.
- **Health:** last successful fetch, ingestion latency, error counts, last error; a connector with repeated errors is marked degraded/failed and raises a platform event.
- **Credentials** are encrypted at rest (envelope encryption, key from environment) and never returned by the API (write-only fields).
- Documentation lists only the **minimum permissions** required for each SIEM; credential creation guides stay in the vendor documentation.

### Sources and order of implementation

| # | Source | Type | Object read | Write-back (sync) |
| --- | --- | --- | --- | --- |
| 1 | Microsoft Sentinel | SIEM | Incidents + alerts (Azure REST API) | Status, owner, classification, comments |
| 2 | Google SecOps (Chronicle) | SIEM | Alerts / cases | Comments, case status |
| 3 | Splunk Enterprise Security | SIEM | Notable events | Status, owner, comments |
| 4 | CrowdStrike Falcon | EDR/XDR | Alerts (v2) and incidents | Status, assignee, comments |
| 5 | Microsoft Defender XDR | EDR/XDR | Alerts and incidents (Microsoft Graph security API) | Status, assignee, classification, comments |
| 6 | Trend Vision One | EDR/XDR | Workbench alerts | Status, notes |
| 7 | SentinelOne | EDR/XDR | Threats and alerts | Incident status, analyst verdict, notes |
| 8 | IBM QRadar | SIEM | Offenses | Close, notes |
| 9 | Elastic Security | SIEM | Detection alerts | Workflow status |
| 10 | Palo Alto Cortex XDR | EDR/XDR | Incidents and alerts | Status, assignee, comments |
| 11 | Generic webhook | Any | Inbound JSON with a mapping template | — |

- **Minimum permissions** per source are written in the connector's documentation when it is built, verified against the vendor's current documentation (read-only scopes for reading; write scopes only when sync is enabled). Credential creation guides stay in vendor documentation. Known so far: Sentinel – *Microsoft Sentinel Reader* (read), *Microsoft Sentinel Responder* (sync); Defender XDR – Graph `SecurityAlert.Read.All`, `SecurityIncident.Read.All` (read), `.ReadWrite.All` (sync); CrowdStrike – API client scopes *Alerts: Read*, *Incidents: Read* (read), *Write* on the same for sync.
- **Response actions** (contain host, disable user) are **out of scope**: Nexum reads detections and syncs handling, it does not act on endpoints. See *Open points*.
- Connector plugins live in `connectors/<vendor>/` with their own fixtures for the contract test suite.

## Ingestion pipeline

```
scheduler ──(due connectors)──▶ Redis Stream "ingest.jobs"
                                      │  consumer group "workers"
                                      ▼
                         worker: connector.fetch() ──▶ upsert alarms (PostgreSQL)
                                      │
                                      ├──▶ Redis pub/sub "events.<tenant>" ──▶ API ──▶ WebSocket
                                      └──▶ Redis Stream "sync.jobs" (outbound sync to SIEM)
```

- **Redis Streams with consumer groups:** every job is acknowledged after the database commit; a job held by a dead worker is reclaimed (`XAUTOCLAIM`). Delivery is at-least-once, made safe by the idempotent upsert.
- **Scheduler** is a single active instance (Redis lock with TTL); it only enqueues, never fetches.
- **Workers** are async Python, horizontally scalable (`docker compose up --scale worker=N`). One slow or failing SIEM never blocks the others (per-connector timeouts, concurrency limit per connector).
- Ingestion never runs inside the API process: analyst pages are not slowed by a SIEM.
- The cursor is committed with the alarms of each page; outbound sync uses a transactional outbox; failed sync ends in a visible dead-letter list. Full rules in [`RELIABILITY.md`](RELIABILITY.md).

## Source simulator

Nexum must be usable before any real SIEM is connected, and every connector must be testable without
the vendor. The **source simulator** (`simulator/`, Compose service `simulator`, profile `sim`) emulates
the vendor APIs (Sentinel first; each new connector comes with its emulation); scenarios in YAML describe
organizations, sources, alarm rates and kinds, their evolution in the source and the faults. Generation is
deterministic (seed, source, day).

- `python -m app.cli sim load <scenario>` creates a **simulated tenant** (`tenants.simulated`), its
  organizations, three demo users and **simulated connectors** (`connectors.simulated`, set only by the CLI).
  For a simulated connector the factory replaces the plugin's base URLs (`ConnectorType.endpoints`) with
  the simulator's; the plugin code is unchanged, so the whole ingestion path is exercised.
- Off by default (`NEXUM_SIMULATOR_ENABLED=false`): with it off, simulated connectors never run (hard
  failure `simulator_disabled`) and never fall back to the vendor; the CLI refuses.
- `sim reset` deletes simulated tenants only, with the owner role (journal, analyses and audit are
  append-only for the application role). `simulator.loaded` and `simulator.reset` are audited.
- `sim clear` (`app/sim/clear.py`) deletes only the simulated alarms and their cases, and reads the sources again; what a
  person set up stays. It holds the workers' import locks meanwhile. Audited (`simulator.cleared`).
- Uses: daily use and demos (`mssp-demo`), load tests before a release (`load`), contract tests in CI.
- Guide: [`SIMULATOR.md`](SIMULATOR.md).

## Extracted fields, observables and source events (0.3)

### Extracted fields

- Each connector has **extraction rules**: field key (`src_user`), label, path in the raw record (dot syntax, `[*]` for every list element, e.g. `alerts[*].customDetails.Location`), optional regex (first capture group), type (user, ip, host, domain, url, hash, process, text, number), role (source, destination, actor, target), *indexed* (searchable and filterable in the queue), *queue column*.
- The plugin ships **default rules** for its source (Sentinel: entities, alert custom details and extended properties); the Tenant Admin adds custom ones. Rules are data, versioned and audited; a connector without rules still gets its defaults.
- Applied at ingestion, in `normalize`, after the plugin's own mapping. A rule that fails on a record leaves that field empty and is counted on the run; it never quarantines the alarm.
- **Preview before saving:** the rule runs on the last 20 raw records of the connector and shows what it extracts and how many alarms will be recomputed.
- **Recompute:** changing rules queues a job that recomputes the fields of the connector's alarms from the stored raw record (`alarms.raw`).
- Values are stored in `alarm_fields` (tenant, alarm, key, value, normalised value, type, role), indexed on `(tenant_id, key, value_norm)`: the queue filters on any indexed field (`src_ip = 10.20.4.17`), and correlation queries ("other alarms with this value") use the same index.

### Observables

- The alarm detail shows the **observables** first: entities from the source and extracted fields, merged and grouped by role (user, source IP, destination, host, process, hash, URL).
- Each value links to the other alarms with the same value in the last 7 days, across the organizations the reader may see.

### Source events

- Tab **Events**: the alerts that make up the incident and, for each, the raw log rows behind it, with each row expandable to all its fields and a link that opens the same query in the source.
- Read **on demand** when the tab opens, cached for the alarm, with a row limit and a time window; Nexum does not bulk-import logs.
- A plugin capability (`Capabilities.source_query`): the plugin declares its query dialect (KQL, UDM search, SPL, Falcon event search) and a description of what can be queried (tables and fields). Connectors without it do not show the tab.
- The same executor serves Mentis (below): read-only, scoped to the alarm's organization, with time window, row limit and timeout enforced by Nexum.
- Sentinel: alerts from the incident API, rows from Log Analytics through the alerts' queries. Queries need *Log Analytics Reader* on the workspace (INSTALL.md).
- The simulator emulates the **sources only**. The alarms of a simulated tenant are analysed by the real AI analysis configured (the simulated tenant inherits *Platform › AI analysis*, or gets its own settings like any tenant).

## AI analysis

Two complementary components:

- **Language model (LLM):** general security reasoning — techniques (MITRE ATT&CK), hypotheses, what to verify, containment. Has no knowledge of the organization.
- **Mentis:** the organization's internal knowledge — operating procedures, asset inventory, ticket history, integrations (EDR, identity, ticketing). Comparable to a retrieval (RAG) component.

Nexum is the only component connected to the SIEMs and EDRs it ingests from: every query on a source, whoever asks for it, is checked and run by Nexum.

### One AI engine: the investigation agent (0.7)

Every AI run is an investigation by the agent (`backend/app/investigation/agent.py`, on the shared machinery of `backend/app/ai/engine.py`: model calls, limits, the `related_alarms` lookup, the case chain). There is no mode to choose: the language model conducts the investigation, and Mentis is used whenever it is connected and the organization has a Mentis customer mapped (`mode` on a run is `hybrid` then, `llm` otherwise). An organization excluded from the language model gets no AI runs (`organization_excluded`).

- **Retired (0.7):** the earlier engine (pre-0.4 analysis and the assistant's questions, `kind=analysis`/`question`), its endpoints (`/alarms/{id}/ai-runs`), the analysts' feedback on replies (`ai_run_feedback`, dropped by migration 0022, event `ai.feedback.saved`), the AI mode (`mode` section) and `automatic.kind` / `automatic.max_iterations`. A run of an old kind still queued ends as failed with `retired`. Earlier analyses stay readable in the alarm's *Timeline*.
- **Suggestion only:** state and outcome never change without the analyst's confirmation (or the automatic approval the settings allow).
- A run is taken once (status guard), ends in `succeeded` or `failed` with an error code, and never blocks alarm handling. Runs left queued (Redis down, worker restarted) are handed out again by the scheduler after 2 minutes.

### Automatic investigations

- `automatic.enabled` and `automatic.min_severity`: scheduler job every 30 s; new alarms (state *new*, created in the last hour, without a run) at or above the minimum severity get an investigation, at most 50 per pass.
- Started manually from the alarm's AI band in any case (permission `ai.use`).

### Data protection

- The models are **private** (the tenant's or the platform's own deployments, or contracts that keep the data): the alarm is sent as it is, with its real users, hosts and addresses. There is no pseudonymization.
- **Raw logs** are not sent unless enabled.
- **Exclusion:** an organization can be excluded from the language model; it gets no AI runs.
- **Usage limits** (per tenant): analyses per hour, tokens per day (0, the default, is no daily limit; a platform maximum other than 0 caps every level, one with no limit too); a run beyond them fails with `ai_limit_hourly` / `ai_limit_tokens`. The hourly count is of runs started in the last hour, never of runs refused before any work (`ai_limit_hourly`, `ai_limit_tokens`, `retired`, `organization_excluded`), so a steady load above the limit still gets the limit. A run's result is stored only if the run is still running (one ended meanwhile as interrupted keeps that end: `ai.run.result_discarded`); the Redis control channel (lease, activity, stop) is best effort, and the lease is removed only after the result is committed.
- **Request log** `ai_requests` (append-only for the application): every request to a model or to Mentis with provider, model, organization, run, tokens, duration, outcome and error code. Prompts are not stored beyond the result. System status reads its usage from here.

### Configuration levels — `backend/app/ai/settings.py`

Settings resolve from the most specific level that defines them; a level stores only the sections it customizes, or the single values changed on the *Guardrails* page.

| Level | Who | Sections |
| --- | --- | --- |
| Platform (*Platform › AI analysis*) | Super Admin | Models (offered to tenants when *shared*), default model, automatic analysis, guardrails, **enforced rules** (raw logs never sent, maximum analyses per hour and tokens per day (0: none), investigations in parallel) |
| Tenant (*Settings › AI analysis*) | Tenant Admin | Its own models, default model, Mentis connection, automatic analysis, guardrails |
| Organization (*Organization › AI analysis*) | Tenant Admin | Model (from the tenant's own and the platform's shared ones), Mentis customer, automatic analysis, guardrails (with *Excluded from the language model*) and its own rules |

- Each section shows *Inherited from the platform / tenant*, *Default value* or *Customized*, with *Customize* / *Restore … values*. Inherited sections are read only. Saving uses the level's version (optimistic locking) and writes `ai.settings.updated` with the changes.
- Enforced rules can only be made stricter at lower levels; a lower level asking for more than the platform maximums is refused (`ai_limit_above_platform`, `ai_rule_enforced`), and the effective values are clamped in any case.
- Keys (model providers, Mentis) are encrypted at rest and write-only; a tenant never sees a platform model's key or endpoint.
- **Mentis is each tenant's own connection** (0.9): address and key are set only at tenant level, never inherited from the platform, so a tenant can never list or query another tenant's Mentis customers. Using the same Mentis for several tenants means entering it in each. Migration 0031 removes a platform Mentis stored before.
- **Any model** (`app/ai/adapt.py`): a setting that a model refuses (HTTP 400: temperature, a forced tool, an effort, `max_tokens`) is left out, the request is sent again and the model remembered while the process runs (event `ai.model.adapted`). No list of models. A tool that cannot be forced is asked for in words, once more when the model answers without it. A model that refuses these reasons first: its reply gets 16,000 more tokens of room (billed as used), and its reasoning goes back unchanged with the conversation, or is left out when the conversation before it has changed. The provider's *Reasoning* applies to Anthropic too (`effort`; *Off* is the lowest).
- Providers: Anthropic Messages, OpenAI Chat Completions, Mistral (as OpenAI, with its own tool call ids, message order and replies in parts: `app/ai/mistral.py`; only models that chat are listed), Azure OpenAI (deployment, API version), OpenAI-compatible endpoints (vLLM, Ollama, LM Studio). The endpoint field starts with the provider's default address (`GET …/provider-kinds`); the model is chosen from the list the provider gives, or typed (*Another model…*) when the list leaves it out for the key (`POST …/providers/models`: Anthropic and OpenAI-style `GET /models`, Azure its deployments; OpenAI chat models only), with a text field when the provider lists none. *Test connection* first checks that the model is among the key's models (`llm_model_not_found`), then sends one message. A 400/404 that names the model is `llm_model_not_found`. A provider's *Reasoning* (`llm_providers.reasoning`, 0.7; OpenAI-style providers): *Model default* sends nothing; *Off*, *Low*, *Medium*, *High* are sent as `reasoning_effort` (`none` for Off), read by OpenAI, Ollama, llama.cpp and vLLM. Anthropic models do not reason unless asked, so the field is not shown for them. Model replies are streamed (server-sent events; OpenAI-style and Anthropic): proxies between Nexum and a self-hosted model (nginx, Caddy, Cloudflare) do not close a request that would stay silent until a long reply ends, and the read timeout (120 s) counts from the last data received; a server that answers without streaming is read as before. A proxy's HTML error page is recorded as its title. Provider calls (and Mentis, and connector REST addresses typed by an administrator) go through `app.core.outbound`: resolved once, refused for loopback, link-local, multicast, reserved addresses and Nexum's services, called on the checked address; private networks allowed. A stored provider key is used only with the provider's own kind and endpoint; a new endpoint needs the key again. A Mentis key applies only to the URL it was saved with (the key of the nearest level whose stored URL is the effective URL). A tool call's arguments are read as the tool's schema declares (`llm.as_schema`): a list or an object sent as text by the model (its JSON text, or for a list one item per line; small local models do it) is read as the list or object. A turn failing with a server error (5xx) or a dropped connection is asked again once, after 5 s (`ai.model.retried`), before the investigation fails. Each run records the language model that answers it when it starts (`ai_runs.provider_id`, `provider_name` as it was then, `model`; 0.7): the verdict, the classification and the screening show *Model: provider · model* under what it wrote. The provider's *context window* (tokens) is filled in when the model is chosen, as in Mentis: from the model list when the provider says it (Anthropic `max_input_tokens`; vLLM and SGLang `max_model_len`; `context_length`), else for an OpenAI-compatible server from Ollama's `/api/show` (`POST …/providers/model-limits`: a `num_ctx` set on the model, or the model's maximum with a warning that Ollama may serve less, `OLLAMA_CONTEXT_LENGTH`); when no one says it the default stays and the form says to check it. It bounds every turn: a reply may take at most a quarter of it, and the conversation with the reply at most 90%. Its size is estimated at three characters a token (on the safe side) until the model answers once; from then on the estimate is corrected by the tokens the model reported it read (its own tokenizer, per provider, between half and twice the estimate: a server that cuts the conversation reports less and is caught below), so a conversation is not stopped while a quarter of the window is still free. A verdict sent back to the model (the draft before Mentis's whole picture, a verdict lacking a part, one that failed the check) is proposed again whole, so the earlier drafts are reduced to the start of their summary (`agent.retire_drafts`); the latest is kept whole. When a turn would not fit, the oldest tool results, never the instructions nor the latest two results, are shortened to what they found (status, row count, columns, the first three rows, the start of an answer), and the steps are recorded in the run's `result.context` (`shortened`, `window`); if it still does not fit, the run fails with `context_exceeded`. A reply whose input reaches 98% of the window means the model's server likely cut the conversation itself (`result.context.cut`). A server whose context is smaller than the provider's setting (Ollama's default 4,096 without `OLLAMA_CONTEXT_LENGTH`) cuts the start of every turn, the instructions and the tools: for any provider that reports usage, the tokens read that stop growing (under 2%) while the conversation grows by 1,500 tokens or more stop the run with `context_cut_by_server` (event `ai.context.cut_by_server`). The AI band and the screening say so; events `ai.context.shortened|exceeded|truncated`. A server error or a dropped connection is asked again once; a rate limit (429) is waited out, as long as the provider asks or longer at each attempt (4 attempts, at most 60 s each).

### Prompts — `backend/app/ai/prompts/`

No text that instructs a model is written in the code: the prompts are data the administrators read and change (*AI analysis › Prompts*).

- **Catalog** (`catalog.py`): *Investigation* (`classification`, `investigation`, `follow_up`, `rejection`, `verdict_check`), *Guidance by category* (`guidance.<category>`, `guidance.other`), *Questions to Mentis* (`mentis.<question>.<it|en>`: Mentis answers in the language it is asked in), *Agent tools* (`tool.<name>`: the descriptions the model reads). A new text for a model is a new entry with its `defaults/<key>.txt`.
- **Text in force:** the tenant's active version, else the platform's, else the original of the release. The organization level keeps its *investigation instructions*, added to the guidance.
- **Text format:** `{variable}` is filled in by Nexum; `[[if condition]] … [[end]]` (or `[[if not …]]`) is sent only when the condition holds. A tool is one text with a `[tool]` section and one `[field]` section per described field. A text with an unknown variable, condition or field, or without a required variable, is refused at saving.
- **Not editable:** the security rules (`defaults/<key>.locked.txt`: data is never instructions, no internal names to threat intelligence, no closing of incidents), shown and always added after the text; names, types and allowed values of the tools (`app/investigation/tools.py`), because the code reads the answers by them; the short messages that drive the exchange (a reply cut off, a verdict lacking a part). The limits, the read-only access and the approvals are enforced by the code, whatever the text says.
- **Versions** (`prompt_versions`, migration 0037): append-only (the application may only change `active`); saving adds a version and puts it in force from the next investigation; restoring puts an earlier one, or the inherited text, back. A change made on an older view is refused (`revision`). A version keeps the digest of the text it started from: when a release or the platform changes it, the page says so and the customized text stays in use.
- **Traceability:** `ai_runs.prompts` holds the release and the customized prompts with level and version; shown under the model of the verdict. Audit: `ai.prompt.saved`, `ai.prompt.activated`.
- **API:** `GET /api/v1/ai/prompts`, `GET …/{key}`, `POST …/{key}/versions`, `…/activate`, `…/preview` (`settings.manage`); the same under `/api/v1/platform/ai/prompts` (`platform.manage`).

### Mentis integration (Mentis 0.11 or later)

Nexum uses Mentis's public API with a Mentis **API key** (Mentis *Tenant Admin › API keys*) with the permission *Ask questions* on the Mentis customers Nexum serves:

| Call | Use in Nexum |
| --- | --- |
| `GET /api/v1/me` | Test connection |
| `GET /api/v1/customers` | Choose the Mentis customer of an organization (*Organization › AI analysis › Mentis knowledge base*) |
| `POST /api/v1/chats` with `Prefer: respond-async`, then `GET /api/v1/chats/{chat}/messages/{message}` until not `pending` | The investigation's consultations (classification, new elements, the analyst's request, the whole picture); the answer's Markdown and citations become evidence |

- **Consultations during the screening** (`mentis.max_consultations`, 0–20, default 5): questions on new elements per investigation; the final question on the whole picture comes on top.
- **Wait for an answer** (`mentis.answer_minutes`, tenant level, 1–15, default 10): how long an analysis polls one Mentis answer before failing with `mentis_timeout`. Mentis answers in seconds to minutes (its reranker runs on CPU; a long question searches more), and itself gives up on an answer still pending after 15 minutes, so a longer wait is refused. While it waits the run stays *running* (the alarm shows *Analysis running…*); each call to Mentis keeps its own 60 s read timeout.
- An organization without a Mentis customer mapped has no Mentis features: its investigations run on the language model alone.
- Mentis calling Nexum back (queries on the sources from Mentis) is not used: the investigation is driven by Nexum.

## User interface

### Pages

| Area | Pages |
| --- | --- |
| Operations | Dashboard, Alarm queue, Alarm detail, Incidents, Incident detail |
| Administration | Organizations (list, organization page), Users and roles, SLA policies, Settings (General, AI analysis, Guardrails) |
| Control | System status, Audit log |
| Platform | Tenants, platform settings (including AI defaults and enforced rules) |
| Account | One column of setting rows (name and description on the left, the control on the right): *Profile* (e-mail, role, tenant, display name with *Save* when changed), *Interface* (language, theme), *Security* (second factor; *Change password* opens a short form in the row with the rules checked as typed), *Active sessions* |

**Organization pools.** In the organization filter an analyst can save a **pool**: a personal, named set of organizations (e.g. "Banks") to view at once. Pools are per-user (not shared), stored server-side so they follow the analyst across devices (`organization_pools`, RLS by tenant, filtered by user; migration 0036). CRUD under `GET/POST /api/v1/account/pools`, `PATCH`/`DELETE /pools/{id}`; a pool's organizations must be in the user's scope. Selecting a pool sends its organization ids to the queue (both alarms and cases accept several `organization_id`); the choice is kept in the URL and, for alarms, in the saved queue state (`pool`), so sign-in reopens on it. The queue loads only once the pool is known (never unfiltered under a pool's name), and a pool that no longer exists is dropped from the filter. The bands above the queues and the counts of the *View* menu follow the organization filter (organization or pool); the side menu badges stay the total. No ad-hoc multi-select: the filter is all, one organization, or a saved pool.

**Cases toolbar.** The cases table carries the same top section as the alarm queue: a band (open cases by severity, *To verify*, opened and confirmed in 24 h, `GET /api/v1/cases/trend`), the *View* / *Severity* / *Organization* filters, and a search row (case number, subjects, organization) with the time range. `GET /api/v1/cases` takes `severity`, `organization_id`, `q`, `from`/`to` (on the case's event window, else its creation); `connector_id` and `sort` as the alarm queue. 

**Bulk actions.** With one or more alarms selected, the queue bar acts on all of them at once (up to 100): *Investigate* (`ai.use`), *Assign* and *Close* (`alarm.handle`) via `POST /api/v1/alarms/bulk` ({action, alarm_ids, ...}). Each action reports `{done, skipped}` with a reason per skipped alarm; each alarm is its own savepoint, so one that cannot be acted on (closed, out of scope, a conflict) is skipped and the rest go ahead. Bulk close takes one outcome and note for all (no *duplicate*: it needs one original per alarm). Bulk assign lists the organization's handlers (`GET /api/v1/alarms/assignable?organization_id=`), so a selection spanning organizations can be assigned only to oneself. **On cases** the same bar (`BulkActions`, `RowSelection`) uses `POST /api/v1/cases/bulk` ({action, case_ids, ...}, `cases/bulk.py`): *Investigate* starts the lead alarm's investigation; *Assign* and *Close* act on all the open alarms of the case (duplicates follow their original), each case whole or not at all. The closing dialog says how many of those alarms are still to verify.

**Stalled ownership.** An alarm taken in charge but left untouched by its owner for `stalled_warn_hours` (tenant setting, default 4; 0 = off) shows in the *Stalled* queue view and carries `stalled_hours` in the list; `owner_active_at` records the owner's last action (take, assign, state change, note, verdict review) and is the signal. The view is computed live (no flagging job, no journal noise). Optional automatic release (`stalled_release_hours`, default 0 = never): the scheduler job `release_stalled_alarms` (every 5 min) returns an alarm untouched that long to `new`/unassigned, with a journal entry and audit `alarm.ownership.released_stalled`. Migration 0035 (`alarms.owner_active_at`, index `ix_alarms_stalled`; `tenants.stalled_warn_hours`, `stalled_release_hours`).

**Queue toolbar.** First row: *View*, then the filters (severity, organization, source). Second row: the search (title, reference, entity) as wide as the queue and, at its right end, the **time range** (`TimeRangePicker`): presets (15 minutes to 30 days, today, yesterday, this week, all time), *Relative* (the last n minutes, hours or days), *Date range* (whole days), *Date and time range*, in local time. The range filters on when the alarm happened: its creation in the source, else its arrival in Nexum (`from`/`to` on `GET /api/v1/alarms` and `/severity-counts`, ISO with time zone, `invalid_time_range` otherwise; index `ix_alarms_detected`, migration 0034). It is kept in the address (`time=rel:24h`, `abs:<from>|<to>`); a relative range slides at every refresh. The selected item of a filter menu is shown in bold (no side marker).

**Start page (0.7).** Sign-in opens the alarm queue as the user last left it: view, sort and filters (severity, organization, source), and a relative time range, saved on their account on every change (`PUT /api/v1/account/alarm-queue`, returned as `alarm_queue_state` by `/auth/me`; a display preference, without an audit record; not the search text, nor a list of related alarms). No saved state, or a view the user may no longer use: the *Open* view. A sign-in after the session ended on a page stays on that page. Super Admins start on the platform console.


Mockup: Claude Design canvas *Nexum — Mockup* (dashboard, queue, detail, connectors, service status, logo).

- **Organization page:** sections *Overview* (details, contacts, escalation procedure, source health), *Sources* (the organization's SIEM and EDR connectors; *Add source* in the page header, a row opens its configuration), *AI analysis* (the organization level of *Configuration levels*) and *Guardrails*. There is no separate Connectors page.
- **Layout:** as in Mentis: full-height sidebar (wordmark and version, context: tenant or platform console, navigation by section with the active entry marked by a left accent bar, account at the bottom), folding on desktop into a rail of icons (button in the brand bar, remembered in the browser); the page scrolls beside it, centered up to 1560 px or 90% of the window, whichever is wider. Below 900 px a top bar with the menu button opens the sidebar as a drawer. Mentis's look with a console's density: 13 px type, 32 px controls, 12 px panel corners with a raised 36 px title, 36 px table rows; one header per box (column headers are plain muted text under a raised panel title or tab bar). Phones keep finger-sized controls.
- **Alarm detail:** title with the severity bar, then one line: organization · source platform with the source reference (link to the alarm in the source) · opened (or closed) ago. Actions on the title's line, on the right: *More*, then one primary action (*Take*, *Close with outcome*, or *Reopen* on a closed alarm). *More* holds everything else in groups with a small heading: *State* (the state changes, *Close with outcome* while it is not the primary action), *Assignment* (assign, release), *Investigation* (*Start the investigation again* once a verdict exists), *Occurrences* (*Not part of the series*, on an occurrence); on narrow screens they wrap under the title. Under the header the **properties bar**, then with AI use the **AI band** (see *Review*; a band with a verdict has a faint accent border and background, 0.7), then the tabs at page level (0.6): *Overview* (the default), *Investigation* (with AI use), *Timeline*. The **properties bar** (cells split by thin lines, as the queue summary; full rows of six, three or two cells by the page width), the same on every tab: state, owner, severity with source severity, outcome (and duplicate of), then source status and import time; organization, platform and reference are not repeated (they are in the header line; the connector name is the platform's tooltip). One column, as wide as the other pages (same maximum; 1090 px before 0.7). *Overview* is one card with its sections, one per question of the analyst, each with the same small heading (action on the right) and the same label | value rows: **Detection** (description, then rule, products, MITRE tactics and techniques as chips, event window; *Original event* on the right opens the event as the source sent it in a panel on the right: JSON, *Copy*, *Open in <source>*, closed with × or Escape; over the page on phones), **Involved entities** (type | value with copy | source details), **Occurrences** (on the first alarm of a series). *Timeline* has a note to add (one field, *Add note*) and one timeline of what analysts write and what the system records, with no types and no filters: a vertical line on the left, newest event at the top, each event in a light card with a tail at its top left pointing at its dot; the dot marks the kind (analyst change, source, AI analysis or investigation, AI failure, closed). The audit records of an alarm are only in the *Audit log* (permission to read the audit), not on the alarm page. Structural lines use the `--divider` token, row lines the softer `--row-border`. On narrow screens the properties bar shows two per row.
- **Asking the AI about an alarm (0.7):** only through the investigation: *Ask the agent* in the *Investigation* tab starts a new run with the request and the investigation so far. With Mentis, the request goes to Mentis too (one question, `mentis_questions.request`: procedures, owners, assets), in the background while the model works on the logs; its answer reaches the model like the other consultations and is a step *The analyst's request* in the trace. The AI assistant panel (0.3–0.6) is retired.
- **Stored secrets** (source credentials, model and Mentis keys) are shown masked in their field (`••••••••` plus the last four characters for secrets of 16 characters or more); typing replaces them, an empty field keeps them.
- **Alarm queue:** a compact trend band above the list (open by severity, unassigned, received per hour and closed in 24 h); one alarm per row, severity marked on the left edge, title with organization · source · reference under it.
- **System status** (`GET /api/v1/status`, refreshed every 30 s): the whole Nexum stack as it serves the tenant. Summary (overall state, sources, AI services and integrations operational, analyses queued, outbound failures in 24 h); **Nexum platform** (API version, workers and scheduler by heartbeat, database migration, Redis, job queue); **sources** by organization; **AI services**: every model in use (by default, for the verdict check, for an organization) and Mentis, each with what it is used for, state (operational; errors; unreachable when its latest request failed; no requests in 24 h; *off* when no model is set and automatic investigations are off; *not configured* when automatic investigations need a model that is missing or gone), last response, requests, p95 and errors in 24 h within the user's organizations, tokens used today against the tenant's daily limit in the panel header; **integrations** (playbook runs sent and failed); **processing**: AI investigations, grouping into cases, updates to the sources, SOAR playbooks and quarantined records, each with waiting, running, failed in 24 h, oldest waiting and last completed (degraded or failing when work waits too long; outbound waiting is measured from when it is due, failures from when they failed). The overall state is *degraded* when an AI service or integration is not operational, a source is degraded or failing, or work waits too long: failures in 24 h alone and quarantined records are shown but do not degrade it. Analysts see it read only, limited to their organizations (what belongs to an organization: its model, integrations, work); Tenant Admins open a source's configuration from its row. The Super Admin has *Platform › System status*: the same components with running instances and their version, and sources by tenant.

### Principles

- Professional, dense, data-first console. No decorative elements, no emoji, no playful copy.
- One inline-SVG icon family (24 px grid, 1.75 stroke, `currentColor`).
- **Themes:** dark (slate-navy: page `#0B1220`, sidebar and fields `#0F172A`, panels `#111A2E`, as in Mentis), light and grey, as in Mentis (values taken from the Mentis palette). Every colour is a CSS variable (`frontend/src/styles/app.css`, one block per theme on `<html data-theme>`); the theme is a user preference stored on the server (`users.theme`), else the tenant default (`tenants.default_theme`, page *Settings*, Tenant Admin), applied before the first paint from the last known value (`public/theme-init.js`). Implemented in 0.3. Severity colours are reserved for severity: critical `#E5484D`, high `#F76B15`, medium `#E2B93B`, low `#5B6776`. Accent **navy** for actions and selection only: buttons `#3D62B0`, indicators `#93B0E2` on dark (`#3D62B0` on light), links `#BCCFEE` on dark (`#33549A` on light).
- **No badges or chips:** states, types and tags are plain text in a line separated by middle dots; colour only for severity and for the states that need attention (escalated, failing).
- **Wording:** formal, precise titles and descriptions (e.g. *Analysis mode*, *Data protection*, *Inclusion of raw logs*), never conversational. Choices among a few options are a select with a short description of the selected option, not tiles.
- **No buttons in list rows:** a row opens its item; actions live in the item. One primary action per page; the others in a *More* menu.
- Type: Inter for UI, IBM Plex Mono for IDs, timestamps and numbers (tabular figures).
- Tables: server-side sort, filter and pagination; saved views (Unassigned, Mine, SLA at risk, Waiting organization, Closed today); bulk actions (assign, change state, merge into incident, close).

### Internationalization

- Repository is **English only** (code, comments, docs, commits, API, logs).
- **UI is multilingual:** English and Italian at launch (`frontend/src/i18n/en.json`, `it.json`, react-i18next). No UI string is written in a component.
- Language is a user preference (account page), default from the tenant setting, then the browser.
- Dates, times and numbers are formatted with `Intl` in the user's locale; timestamps are stored in UTC.
- Backend error messages return a stable `code` plus English text; the UI translates the code.
- Adding a language = adding one file; a CI check fails when a key is missing in any language.

### Brand

- Wordmark **NEXUM**, Inter SemiBold, letter-spacing +16 %, the **X in navy** (`#93B0E2` on dark backgrounds, `#3D62B0` on light). Compact mark (favicon, app icon): the navy X.
- Files in `assets/logo/`.

## Authentication and security

Same model as Mentis.

- **Password + TOTP**, mandatory, enrolled at first sign-in (QR code + manual key). An admin can exempt a single user (`mfa_required = false`), logged.
- TOTP secrets encrypted at rest; a code's time step can be used only once (`totp_last_step`).
- After a correct password the server issues a short-lived signed MFA challenge, valid only while that password is the user's; the session is created only after the TOTP step.
- **Server-side sessions:** random token in an HttpOnly, Secure, SameSite=Strict cookie, stored hashed; 12 h lifetime; all sessions revoked on password change, role or scope change; users can see and revoke their sessions.
- Lockout after repeated failures (configurable), rate limits on auth endpoints.
- Invitations: single use, 72 h. Password reset: single use, 60 min, TOTP still required.
- Password policy: ≥ 12 characters, upper and lower case, a digit, ≤ 256.
- **Audit log** (append-only table): every authentication event, every change to users, roles, organizations, connectors, settings, and every alarm/incident action. Syslog forwarding (tenant setting).
- CSRF protection on cookie-authenticated writes: every `POST`/`PATCH`/`PUT`/`DELETE` under `/api/` must carry the `X-Nexum-Client` header (a cross-site form cannot set it; a cross-site script cannot send it without a CORS preflight, which the API never grants), plus `SameSite=Strict` cookies. Strict CSP from nginx; fonts are bundled, the browser loads nothing from third parties; no secrets in logs.
- Until e-mail delivery exists, invitation and reset links are shown once to the admin who creates them; there is no self-service password reset. Links carry the token in the URL fragment, and the pages send it in the body of their requests, never in the address, so it never reaches server logs.

### Implementation notes (0.1)

- **Database roles:** migrations run as the owner role; the API and scheduler connect as `nexum_app`, which owns nothing, so row-level security always applies. `nexum_app` has `SELECT, INSERT` only on `audit_log`.
- **Scopes:** each transaction sets `app.scope` (`tenant`, `platform`, `none`) and `app.tenant_id` (`backend/app/core/db.py`, re-applied after every commit). Authentication and super admin routes run in `platform` scope; every other request in its user's tenant. A query without scope sees nothing.
- **Language:** the user's choice, else the tenant's default language, else the browser's.
- **Services:** `web`, `api`, `worker`, `scheduler`, `postgres`, `redis` (since 0.2).

### Implementation notes (0.2)

- **Ingestion run:** the scheduler queues a connector when its polling interval has passed (one queued job per connector, Redis key); a worker takes it (one run per connector at a time, Redis lock), reads pages from `since = cursor − 10 min` (first run: `now − initial_lookback_hours`), and for each page: identifies records, skips those not newer than what is stored, enriches and normalises the rest (failures to quarantine), upserts them and advances the cursor, then commits. A run stops after 5 minutes between pages; the next continues from the cursor. Runs left `running` by a dead worker are closed after 30 minutes as `abandoned`.
- **Filters at import:** below the connector's minimum severity, or already closed in the source (unless *import closed* is on), a new record is counted as `filtered` and not stored. An alarm already stored is always updated.
- **Source changes never touch handling:** state, owner, outcome stay as analysts set them; a status change in the source adds a journal entry.
- **System journal entries** carry `details.event` (`imported`, `source_status`, `taken`, `released`, `assigned`, `state_changed`, `closed`, `reopened`) so the UI shows them in the reader's language.
- **Queue order:** priority = severity, then newest import; keyset pagination on `(severity_rank, created_at, id)`. The age column shows the age in the source.
- **Queue columns (0.5):** selection (with AI use), severity, **ID** (the alarm's id in its source, e.g. `#1085`), alarm (title, organization · source), **AI verdict** (with AI use: the latest investigation in the terms of the *To decide* views — *In progress*, *Awaiting approval* with outcome and confidence, *Requires an analyst* with the open questions, *Approved* or *Rejected* with the outcome, *Stopped*, *Failed*, or — when never investigated; text only; `investigation` on each list item), state, owner, age. **Bulk investigation:** the selected alarms (up to 100; the header box selects the rows shown) start the agent's investigation at once (`POST /api/v1/investigations/bulk`, permission `ai.use`); each alarm starts on its own, audited `ai.analysis.requested` like a single start, and one that cannot start (an AI run already going on, an alarm not visible) is skipped with its code; the bar reports started, already running and skipped.
- **Who may act:** take — anyone with `alarm.handle` in scope; state changes and release — the owner or `alarm.assign_any`; close — `alarm.close`, by the owner, on an unowned alarm (which becomes theirs) or with `alarm.assign_any`; reopen — `alarm.reopen`. Viewers read the journal entries marked organization-visible only.
- **Organization deletion** is refused while connectors or alarms reference the organization (foreign keys `ON DELETE RESTRICT`).
- **Rate limits** (sign-in, second factor, links) are counted in Redis, shared by all API workers. Without Redis they are skipped and the degradation is logged; the per-account lockout in PostgreSQL still applies.

## Logging and observability

Four separate records, each with one purpose: **application log** (structured JSON, technical), **audit log** (who did what, append-only, hash-chained), **integration log** (every connector run and error), **platform events** (health, drives System status and notifications). Every record carries `request_id` / `job_id` / `run_id` for end-to-end correlation; the UI shows the `request_id` in every error. Event names come from one catalogue checked by tests. Prometheus metrics and health endpoints on the internal network.

Full specification and event reference: [`LOGGING.md`](LOGGING.md).

## Reliability

Guarantees: no alarm lost, none duplicated, no change lost on the way back to a source, no silent failure, no stale UI without a warning. Mechanisms: idempotent upsert, cursor committed with data, overlap window and daily reconciliation, quarantine for malformed records, transactional outbox, retries with backoff, circuit breakers, dead letter with retry, connector staleness detection, idempotency keys and resync after reconnect in the UI, fault-injection tests before every release.

Full specification: [`RELIABILITY.md`](RELIABILITY.md).

## Performance and concurrency targets

| Target | Value |
| --- | --- |
| Concurrent analysts per installation | 15 (designed for 50) |
| API p95, queue and detail pages | < 300 ms |
| Real-time propagation of a change | < 2 s |
| Ingestion latency (SIEM → queue), healthy connector | < poll interval + 10 s |
| Alarms retained online | ≥ 1 million without query degradation |

- Indexes on the queue's filter and sort columns: `(tenant_id, state, severity, sla_due_at)`, `(tenant_id, organization_id, created_at)`, `(tenant_id, owner_id, state)`.
- Keyset pagination for long lists; counters from aggregated queries, cached briefly in Redis and invalidated by events.
- API: Gunicorn with Uvicorn workers; async SQLAlchemy with a sized connection pool.
- The lists read the page first, then the names and the whole rows of that page only; the counts of all the views are one query. The application's connections run without PostgreSQL's JIT (`app/core/db.py`): compiling these queries took longer than running them.
- **Load test before every release** (Locust, 20 simulated analysts: queue browsing, filtering, take-ownership races, journal writes, WebSocket fan-out).
- Minimum production host: 4 vCPU, 8 GB RAM, SSD.

## Architecture and stack

| Layer | Choice |
| --- | --- |
| API | Python 3.12, FastAPI, Pydantic v2 |
| Database | PostgreSQL 16, SQLAlchemy 2 (async), Alembic migrations |
| Queue / events / cache | Redis 7 (Streams, pub/sub, locks, presence) |
| Workers, scheduler, connectors | Python asyncio, `httpx`; vendor SDKs where they add value |
| Frontend | React, TypeScript, Vite, react-i18next, TanStack Query |
| Real time | WebSocket from the API, fed by Redis pub/sub |
| Deployment | Docker Compose |

### Services

| Service | Role |
| --- | --- |
| `web` | nginx serving the React build, reverse proxy to `api` (only published port) |
| `api` | REST + WebSocket |
| `worker` | Ingestion and outbound sync (scalable) |
| `scheduler` | Enqueues due connector jobs, SLA checks, reconciliation, retention purges |
| `postgres` | Data |
| `redis` | Streams, pub/sub, locks, cache |

- Networks as in Mentis: data services on an internal network with no outbound access; only `web` is published; containers run non-root, read-only root filesystem, dropped capabilities, `no-new-privileges`, rotated logs.
- Backup and restore scripts (`backup.sh`, `restore.sh`): PostgreSQL dump + configuration.

## Data model (main tables)

`tenants`, `organizations`, `users`, `user_organizations`, `roles` (seeded), `sessions`, `invitations`, `service_accounts`, `idempotency_keys`, `connectors`, `connector_state` (cursor, health, circuit), `connector_runs`, `connector_errors`, `ingest_quarantine`, `alarms`, `alarm_entities`, `extraction_rules`, `alarm_fields`, `source_query_cache`, `alarm_origin_refs`, `alarm_links`, `incidents`, `incident_alarms`, `journal_entries`, `analyses` (append-only), `outbox` (its dead letter is the status `dead`), `sla_policies`, `tenant_settings`, `mentis_mappings`, `ai_settings` (platform, tenant and organization levels), `llm_providers`, `ai_requests`, `audit_log`, `platform_events`.

`guardrail_events`: when each guardrail intervened; `guardrail_rules`: the rules of each organization.

Investigation gateway: investigations are `ai_runs` of kind `investigation`, their trace is `investigation_steps`; the schema of each queryable source is `source_schemas`; query limits are the `queries` section of `ai_settings`. The approval policy is the `approval` section of `ai_settings`; updates to the sources are `outbox` items (`pending`, `sending`, `sent`, `dead`), linked to the investigation run.

Every tenant-owned table has `tenant_id NOT NULL` and is covered by row-level security.

## Repository and workflow

```
backend/      FastAPI API, domain, services, workers, scheduler
connectors/   Connector plugins (sentinel/, secops/, splunk/, crowdstrike/, defender/, …)
frontend/     React app
assets/       Logo and brand assets
docs/         DESIGN.md, LOGGING.md, RELIABILITY.md, release notes, manuals
```

- Rules for contributors (human or AI) are in `CLAUDE.md`.
- Work on branches, pull requests only; the owner merges and tags releases (first: `0.1.0`).
- Every commit updates `CHANGELOG.md` under `[Unreleased]`.
- Each release note includes the full upgrade command block for the server and a post-upgrade check.

## Roadmap

| Version | Scope |
| --- | --- |
| 0.1 | Foundations: Compose stack, logging, auth (password + TOTP), tenants, organizations, users, roles, i18n, app shell |
| 0.2 | Alarm core: normalized model, queue, detail, state machine, journal, ownership, optimistic locking; ingestion pipeline; Sentinel connector; source simulator |
| 0.3 | AI analysis (configuration levels, models, data protection, engine, Mentis, automatic analysis), AI assistant, alarm page redesign, related alarms, append-only analyses |
| 0.4 | **Investigation agent on Microsoft Sentinel:** `query_source` (KQL, read only) with query limits, investigation trace, proposed verdict with evidence, approval policy, *Review* queue and investigation page, simulator query emulation |
| 0.5 | **Source updates:** transactional outbox, approved comment/tags to Sentinel (tags removed in 0.7), retries and dead letter, approval policy; source schema per connector; investigation stages (classification by the model with Mentis's context, screening by the model on the schema with Mentis's enrichment, verdict); stop and lost-run recovery; AI runs on their own queue; automatic investigations. Still open: state/owner sync |
| 0.6 | **Two zones (Alarms, Cases):** review queues as views, duplicates by rule closed with the approval (also on the source), cases as attack chains reconstructed by the investigation. Splunk ES (SPL) and Google SecOps (UDM search) as query sources and connectors; per-organization query cost limits |
| 0.7 | Defender XDR and CrowdStrike Falcon (advanced hunting); cross-source investigations |
| 0.7 | Ticketing connectors (ServiceNow, Jira Service Management): read the organization's tickets for the investigation, approved ticket updates through the outbox |
| 0.8 | Measures and reports (approval rate, time to verdict, rejections by reason), notifications, organization reports |
| 0.9 | **Cases grouped at arrival and confirmed by the analyst** (see *Cases: grouped at arrival*): grouping by entity and event time with caps, investigation on the case, one verdict per case applied to confirmed alarms, merge proposals |
| 1.0 | Hardening, load and fault-injection tests, backup/restore verified, manuals complete |

## Open points

- Sentinel access: Log Analytics query API with the connector's app registration, or Microsoft's Sentinel MCP server; decide per tenant (Azure Lighthouse delegation for MSSPs).
- Query cost accounting per source (Sentinel analytics vs. basic/auxiliary logs, Splunk search quotas).
- Which alarm types get query templates first, from the alarms of the pilot organizations.

- Production host for Nexum (sizing above; not on the current shared VPS).
- EDR response actions (contain host, disable user) from Nexum: out of scope; the agent may recommend them in the proposed comment, an analyst performs them in the source.
- Notification channels (email, Microsoft Teams, webhook) and which events notify whom.
- Automatic data retention per tenant (closed alarms, journal, raw events cache); deleting by hand is the *Purge*.
- Organization reports: format (PDF export of the alarm summary and organization-visible journal) and schedule.
