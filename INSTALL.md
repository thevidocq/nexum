# Installing Nexum

Nexum runs with Docker Compose. Only the `web` container publishes a port (127.0.0.1:8080 by default); put an HTTPS reverse proxy in front of it.

## Requirements

- Docker Engine 24 or later with the Compose plugin (2.20 or later)
- 4 vCPU, 8 GB RAM, SSD (see `docs/DESIGN.md`, *Performance and concurrency targets*)
- A DNS name and a TLS certificate for the reverse proxy

## First installation

```sh
git clone https://github.com/thevidocq/nexum.git /opt/nexum
cd /opt/nexum
git checkout v0.9.0-alpha.1
cp .env.example .env
sed -i "s|^NEXUM_SECRET_KEY=.*|NEXUM_SECRET_KEY=$(openssl rand -base64 48 | tr -d '\n')|" .env
sed -i "s|^NEXUM_DB_PASSWORD=.*|NEXUM_DB_PASSWORD=$(openssl rand -hex 24)|" .env
sed -i "s|^NEXUM_APP_DB_PASSWORD=.*|NEXUM_APP_DB_PASSWORD=$(openssl rand -hex 24)|" .env
```

Edit `.env`: set `NEXUM_PUBLIC_URL` to the address users open (invitation and reset links are built from it). Then:

```sh
docker compose build
docker compose up -d
docker compose ps
docker compose exec api python -m app.cli create-admin --email you@example.com --name "Your Name"
```

Open `NEXUM_PUBLIC_URL`, sign in with that e-mail and password, and scan the QR code with an authenticator app. Then create the first tenant from **Tenants**: Nexum shows the invitation link for its first tenant admin (Nexum does not send e-mail yet; send the link yourself).

## What runs

| Service | Role |
| --- | --- |
| `web` | nginx: the React app and the reverse proxy to the API. Only `/api/` is proxied |
| `api` | FastAPI behind Gunicorn (`NEXUM_API_WORKERS`, default 4). Applies database migrations at start |
| `worker` | Runs connectors (reads the sources, stores alarms), source updates and the AI runs: `NEXUM_WORKER_CONCURRENCY` short jobs (default 4) and `NEXUM_WORKER_AI_CONCURRENCY` AI runs (default 8) at a time. Needs outbound HTTPS to the sources, the model and Mentis |
| `scheduler` | Queues due connector runs (every 5 s), closes abandoned runs, purges expired sessions, links, idempotency keys and old records (hourly), verifies the audit chains (daily) |
| `postgres` | PostgreSQL 16. Two roles: the owner (migrations) and `nexum_app` (the API; row-level security applies) |
| `redis` | Rate limits, scheduler leadership; later queues and real-time events |
| `simulator` | Only with `--profile sim`: emulates the SIEM/EDR APIs for trying Nexum without real sources ([docs/SIMULATOR.md](docs/SIMULATOR.md)). Never in production |

PostgreSQL and Redis are on an internal network without outbound access. Containers run with dropped capabilities and `no-new-privileges`; `web`, `api` and `scheduler` run as non-root on a read-only filesystem.

## Configuration (`.env`)

| Variable | Default | Meaning |
| --- | --- | --- |
| `NEXUM_SECRET_KEY` | — (required) | Signs sign-in challenges, encrypts stored secrets (TOTP). Never change it without moving the old value to `NEXUM_SECRET_KEY_PREVIOUS` |
| `NEXUM_SECRET_KEY_PREVIOUS` | empty | Previous keys, comma separated: secrets encrypted with them still decrypt |
| `NEXUM_DB_PASSWORD` | — (required) | Owner role password |
| `NEXUM_APP_DB_PASSWORD` | — (required) | Application role password |
| `NEXUM_PUBLIC_URL` | `http://127.0.0.1:8080` | Base of invitation and reset links |
| `NEXUM_WEB_BIND` / `NEXUM_WEB_PORT` | `127.0.0.1` / `8080` | Published address of `web` |
| `NEXUM_COOKIE_SECURE` | `true` | `false` only for a test install over plain HTTP |
| `NEXUM_API_WORKERS` | `4` | API processes |
| `NEXUM_WORKER_CONCURRENCY` | `4` | Connector runs in parallel per worker container; scale with `docker compose up -d --scale worker=N` |
| `NEXUM_WORKER_TMP_SIZE` | `256m` | Temporary space of the worker (in memory). At least 128m: the language model that recognises the language of a request is unpacked there |
| `NEXUM_WORKER_AI_CONCURRENCY` | `8` | AI runs (analyses, investigations) in parallel per worker container, on their own queue. The platform-wide limit is the setting *Investigations in parallel* (Platform › AI analysis, default 2): runs over it wait in the queue |
| `NEXUM_LOG_LEVEL` | `info` | `debug`, `info`, `warning`, `error` |
| `NEXUM_SIMULATOR_ENABLED` | `false` | Source simulator for tests and demos ([docs/SIMULATOR.md](docs/SIMULATOR.md)). Never `true` in production |

The database passwords are read by PostgreSQL only on the first start of an empty volume. To change them later, change them in PostgreSQL (`ALTER ROLE`) and in `.env`.

## Trying Nexum without a SIEM

No source to connect yet? The source simulator plays the part of your organizations' SIEMs: three organizations
with Microsoft Sentinel, alarms arriving every few minutes, occasional faults.

```sh
echo "NEXUM_SIMULATOR_ENABLED=true" >> .env
docker compose --profile sim up -d simulator
docker compose up -d api worker scheduler
docker compose exec api python -m app.cli sim load mssp-demo --language it
```

The last command prints three accounts (tenant admin, SOC lead, analyst) to sign in with. Full guide,
scenarios and how to switch it off: [docs/SIMULATOR.md](docs/SIMULATOR.md). Do not enable it on a
production installation.

## Connecting a source

**Microsoft Sentinel**

1. In Entra ID, register an application and create a client secret.
2. On the Log Analytics workspace (or its resource group), assign the application the roles **Microsoft Sentinel Reader** (incidents), **Log Analytics Reader** (queries of the investigation) and **Microsoft Sentinel Responder** (approved updates: comments and tags on the incident; not needed if the organization's approval policy is *Never*).
3. In Nexum: **Organizations → the organization → Sources → Add source**, type *Microsoft Sentinel*, and: cloud, tenant ID, application (client) ID, client secret, subscription ID, resource group, workspace name, and **workspace ID** (the workspace's GUID, *Overview › Workspace ID* in the Azure portal; needed for queries). Save, then **Test connection**.

The worker container must reach `login.microsoftonline.com`, `management.azure.com` and `api.loganalytics.io` (or the US Government / China equivalents) over HTTPS.

**Splunk Enterprise Security**

1. In Splunk, create a user with the ES role **ess_analyst** and the capability **edit_notable_events** (approved updates: comments and closing; not needed if the organization's approval policy is *Never*), with search access to the notable index and to the indexes the investigation may read. Create an **authentication token** for it (*Settings › Tokens*).
2. In Nexum: **Organizations → the organization → Sources → Add source**, type *Splunk Enterprise Security*, and: **REST address** (`https://<host>:8089`; Splunk Cloud: `https://<stack>.splunkcloud.com:8089`), the token and, optionally, the **web address** (`https://<host>:8000`) for the links to Incident Review and to the searches. Save, then **Test connection**.

The worker container must reach the REST port (8089) over HTTPS. Splunk ES notables have no tags: Nexum writes the approved comment and, for a duplicate, closes the notable (status 5, *Closed*).

**Google Security Operations (Chronicle)**

1. In the Google Cloud project bound to SecOps, create a service account and a **JSON key**. Grant it **Chronicle API Viewer** and, for approved updates (comments and closing; not needed if the organization's approval policy is *Never*), the permissions `chronicle.caseComments.update` and `chronicle.cases.update` (a custom role, or *Chronicle SOAR Admin*). Cases are read through the Chronicle API: SOAR must be on a customer-managed project with the Chronicle API enabled.
2. In Nexum: **Organizations → the organization → Sources → Add source**, type *Google Security Operations*, and: **region** (the instance's location, e.g. `us`, `eu`, `europe-west2`), **project ID**, **customer ID** (*SIEM Settings › Profile*), the JSON key and, optionally, the **console address** (`https://<tenant>.backstory.chronicle.security`) for links to the cases. Save, then **Test connection**.

The worker container must reach `oauth2.googleapis.com` and `<region>-chronicle.googleapis.com` over HTTPS. Nexum reads cases (with the involved entities of their alerts), queries events with UDM search, writes the approved comment and, for a duplicate, closes the case (reason *Not malicious*); tags are not written.

Query limits and approval policy per organization: *Settings › Guardrails* (tenant), or the organization's *Guardrails* tab.

## Integrations (ticketing, EDR, identity, threat intelligence, SOAR)

The investigation reads the organization's ticketing, EDR and identity systems through the same plugins as Mentis (ServiceNow, Jira, CrowdStrike, Microsoft Defender for Endpoint, Trend Vision One, Microsoft Entra ID), and threat intelligence through Nexum's own plugins (VirusTotal, OpenCTI), read only. VirusTotal needs an API key (the public API allows 4 lookups a minute and 500 a day); OpenCTI the address and the API token of a user with read access to the knowledge.

1. As Super Admin, *Platform › Integrations*: enable the types Tenant Admins may configure. Turn on *private network addresses* only for on-premise systems reached through a VPN.
2. As Tenant Admin, *Organizations › <organization> › Integrations › Add integration*: type, name, address and credentials (an account with read permissions only; the permissions each product needs are in the plugin's form and in `plugins/README.md`). **Test**, then **Try a lookup** (for example a host name) to check the permissions and the fields.

SOAR integrations (Microsoft Sentinel playbooks, Splunk SOAR, Cortex XSOAR, Google SecOps SOAR, generic webhook) are the only ones that change something: they start a playbook when an analyst confirms it in the *Verdict* tab. Give them an account that can start playbooks and nothing more; the permissions of each product are in the plugin's description (`plugins/<name>/`).

The worker and the API must reach each system's address over HTTPS.

## AI analysis

1. **Mentis (0.11 or later):** in Mentis, *Tenant Admin › API keys › New API key*: permission **Ask questions**, the Mentis customers Nexum serves, a duration. Copy the key.
2. In Nexum, as Tenant Admin, *Settings › AI analysis*:
   - **Models › Add model:** Anthropic, OpenAI, Azure OpenAI (endpoint, deployment, API version) or an OpenAI-compatible endpoint you host (vLLM, Ollama). The endpoint is filled in with the provider's default; enter the API key and choose the model from the list Nexum reads from the provider. Then **Test connection**. **Context window** is filled in from the provider when you choose the model; check it against the model's context as its server runs it: for Ollama, the value of `OLLAMA_CONTEXT_LENGTH` (Ollama's own default is much smaller than the model's maximum, and it silently drops the start of a longer conversation). Nexum keeps each investigation turn within this value. **Maximum reply length** can stay empty (automatic: a quarter of the context window, up to 32,000 tokens). For a model that reasons before answering (Qwen3.5 and other thinking models on Ollama), set **Reasoning** to **Off**: each step is much faster.
   - **Default model:** the model just added. **Mentis:** its address (e.g. `https://mentis.example.com`) and the key; **Test connection**. **Wait for an answer** (default 10 minutes, up to 15): Mentis on a small server can take several minutes on a long triage question.
   - **Analysis mode:** *Hybrid* (recommended). **Automatic analysis** as needed; data protection is in *Settings › Guardrails*.
3. For each organization: *Organizations → the organization → AI analysis → Mentis knowledge base*: its Mentis customer.
4. Open an alarm, tab **Verdict**, **Start investigation** (or select several in the queue). Verdicts to approve are in *Alarms › View › To approve* and *Cases › View › To approve*.

The worker must reach the model's endpoint and Mentis over HTTPS. Models and rules can also be set for every tenant by the Super Admin in *Platform › AI analysis* (shared models, enforced rules).

## Logs and health

```sh
docker compose logs -f api worker scheduler
docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready').read().decode())"
docker compose exec api python -m app.cli audit-verify
```

Every log line is one JSON object (`docs/LOGGING.md`). Error messages in the UI show an error code: it is the `request_id` of the log lines of that request.

## Reverse proxy

Forward to `NEXUM_WEB_BIND:NEXUM_WEB_PORT` and pass `X-Forwarded-For` and `X-Forwarded-Proto`. Nexum believes `X-Forwarded-For` only from a proxy on the host or on a private network, and only its last entry (the address your proxy saw), so a client, on the private network too, cannot choose the address used by the sign-in rate limit and the audit log. With two proxies in a row, the one next to Nexum must pass on the visitor's address as the last entry (nginx: `real_ip` with the first proxy's address), or every visitor appears as the first proxy. Behind a CDN (Cloudflare), have your proxy put the visitor's address in `X-Forwarded-For` (Cloudflare: `CF-Connecting-IP`, or nginx `real_ip` with the CDN's ranges); otherwise every visitor appears as the CDN. Example (nginx on the host):

```nginx
location / {
    proxy_pass http://127.0.0.1:8080;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

## Upgrading

Every release note in `docs/releases/` has the exact upgrade commands. In general:

```sh
cd /opt/nexum
git fetch --tags
git checkout vX.Y.Z
docker compose build
docker compose up -d
docker compose ps
```

Migrations run automatically when the `api` container starts.

With the source simulator (demo or test servers, profile `sim`), build and restart it too: `docker compose up -d` leaves out the services of a profile.

```sh
docker compose --profile sim build simulator
docker compose --profile sim up -d simulator
```

A restart of the worker gives what is running 60 seconds to end (`docker compose up -d` waits for it) and interrupts the AI runs that need longer: they end as *interrupted* within two minutes, and the analyst starts them again.

**Upgrading to 0.6 (two zones):** migration 0018 removes the cases formed at import by 0.5; new cases are built by the investigations. To mark the duplicates among the alarms already imported:

```sh
docker compose exec api python -m app.cli find-duplicates --hours 72   # new alarms in no case
```

Migration 0019 merges the state *In progress* into *In charge* (`acknowledged`); alarms without an owner in it go back to *New*. Nothing to do by hand.

Migration 0022 removes the old AI assistant's feedback table (`ai_run_feedback`) and the settings no longer kept (AI mode, kind and iterations of automatic runs). Nothing to do by hand.

Migration 0023 links each investigation run to its investigation: an analyst's follow-up belongs to the latest investigation before it. Nothing to do by hand.

Migration 0020 writes the analysts' analyses to the alarms' timelines as notes and drops the `analyses` table. Nothing to do by hand.

## Backup

Until `backup.sh` ships (roadmap), dump the database with:

```sh
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > nexum-$(date +%F).dump
```

Keep `.env` with the backup: without `NEXUM_SECRET_KEY` the stored TOTP secrets cannot be decrypted.
