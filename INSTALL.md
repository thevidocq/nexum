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
git checkout main          # or a release: git checkout vX.Y.Z
cp .env.example .env
chmod 600 .env
sed -i "s|^NEXUM_SECRET_KEY=.*|NEXUM_SECRET_KEY=$(openssl rand -base64 48 | tr -d '\n')|" .env
sed -i "s|^NEXUM_DB_PASSWORD=.*|NEXUM_DB_PASSWORD=$(openssl rand -hex 24)|" .env
sed -i "s|^NEXUM_APP_DB_PASSWORD=.*|NEXUM_APP_DB_PASSWORD=$(openssl rand -hex 24)|" .env
```

Edit `.env`: set `NEXUM_PUBLIC_URL` to the address users open (invitation and reset links are built from it). Then:

```sh
docker compose build
docker compose up -d
./check.sh --wait
docker compose exec api python -m app.cli create-admin --email you@example.com --name "Your Name"
```

Open `NEXUM_PUBLIC_URL`, sign in with that e-mail and password, and scan the QR code with an authenticator app. Then create the first tenant from **Tenants**: Nexum shows the invitation link for its first tenant admin (Nexum does not send e-mail yet; send the link yourself).

## What runs

| Service | Role |
| --- | --- |
| `web` | nginx: the React app and the reverse proxy to the API. Only `/api/` is proxied |
| `api` | FastAPI behind Gunicorn (`NEXUM_API_WORKERS`, default 4). |
| `migrate` | Applies the database migrations at every `docker compose up`, then ends; the application starts after it |
| `worker` | Runs connectors (reads the sources, stores alarms), source updates and the AI runs: `NEXUM_WORKER_CONCURRENCY` short jobs (default 4) and `NEXUM_WORKER_AI_CONCURRENCY` AI runs (default 8) at a time. Needs outbound HTTPS to the sources, the model and Mentis |
| `scheduler` | Queues due connector runs (every 5 s), groups the new alarms, starts the automatic investigations, relays the updates of the sources, watches the sources that stop answering, closes abandoned runs, purges expired sessions, links, idempotency keys and old records (hourly), verifies the audit chains (daily) |
| `postgres` | PostgreSQL 16. Two roles: the owner (migrations) and `nexum_app` (the API; row-level security applies) |
| `redis` | Job queues, rate limits, scheduler leadership |
| `simulator` | Only with `--profile sim`: emulates the SIEM/EDR APIs for trying Nexum without real sources ([docs/SIMULATOR.md](docs/SIMULATOR.md)). Never in production |

PostgreSQL and Redis are on an internal network without outbound access. Containers run with dropped capabilities and `no-new-privileges`; `web`, `api`, `worker` and `scheduler` run as non-root on a read-only filesystem.

## Configuration (`.env`)

| Variable | Default | Meaning |
| --- | --- | --- |
| `NEXUM_SECRET_KEY` | — (required) | Signs sign-in challenges, encrypts the stored secrets (authenticator apps, credentials of sources, models and integrations). Never change it without moving the old value to `NEXUM_SECRET_KEY_PREVIOUS` |
| `NEXUM_SECRET_KEY_PREVIOUS` | empty | Previous keys, comma separated: secrets encrypted with them still decrypt |
| `NEXUM_DB_PASSWORD` | — (required) | Owner role password |
| `NEXUM_APP_DB_PASSWORD` | — (required) | Application role password |
| `NEXUM_PUBLIC_URL` | `http://127.0.0.1:8080` | Base of invitation and reset links |
| `NEXUM_WEB_BIND` / `NEXUM_WEB_PORT` | `127.0.0.1` / `8080` | Published address of `web` |
| `NEXUM_COOKIE_SECURE` | `true` | `false` only for a test install over plain HTTP |
| `NEXUM_API_WORKERS` | `4` | API processes |
| `NEXUM_TRUSTED_PROXIES` | `*` | Addresses whose forwarded client address the API accepts. Only `web` reaches the API: `*` is right as installed |
| `NEXUM_WORKERS` | `1` | Worker containers |
| `NEXUM_WORKER_CONCURRENCY` | `4` | Connector runs in parallel per worker container |
| `NEXUM_DB_MAX_CONNECTIONS` | `200` | Connections PostgreSQL accepts. Each API process, worker and scheduler opens 17 at most: keep it above 17 × (`NEXUM_API_WORKERS` + `NEXUM_WORKERS` + 1) + 10 |
| `NEXUM_WORKER_TMP_SIZE` | `256m` | Temporary space of the worker (in memory). At least 128m: the language model that recognises the language of a request is unpacked there |
| `NEXUM_WORKER_AI_CONCURRENCY` | `8` | AI runs (analyses, investigations) in parallel per worker container, on their own queue. The platform-wide limit is the setting *Investigations in parallel* (Platform › AI analysis, default 2): runs over it wait in the queue |
| `NEXUM_LOG_LEVEL` | `info` | `debug`, `info`, `warning`, `error` |
| `NEXUM_LOG_MAX_SIZE`, `NEXUM_LOG_MAX_FILES` | `20m`, `5` | Rotation of each container's log |
| `NEXUM_BACKUP_KEEP` | `7` | Backups kept in `backups/` (*Backup*, with the encryption) |
| `NEXUM_SIMULATOR_ENABLED` | `false` | Source simulator for tests and demos ([docs/SIMULATOR.md](docs/SIMULATOR.md)). Never `true` in production. Off, nobody signs in to a simulated tenant |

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
2. On the Log Analytics workspace (or its resource group), assign the application the roles **Microsoft Sentinel Reader** (incidents), **Log Analytics Reader** (queries of the investigation) and **Microsoft Sentinel Responder** (approved updates: comment, closure and the label *Duplicate* on the incident; not needed if the organization's approval policy is *Never*).
3. In Nexum: **Organizations → the organization → Sources → Add source**, type *Microsoft Sentinel*, and: cloud, tenant ID, application (client) ID, client secret, subscription ID, resource group, workspace name, and **workspace ID** (the workspace's GUID, *Overview › Workspace ID* in the Azure portal; needed for queries). Save, then **Test connection**.

The worker container must reach `login.microsoftonline.com`, `management.azure.com` and `api.loganalytics.io` (or the US Government / China equivalents) over HTTPS.

**Splunk Enterprise Security**

1. In Splunk, create a user with the ES role **ess_analyst** and the capability **edit_notable_events** (approved updates: comments and closing; not needed if the organization's approval policy is *Never*), with search access to the notable index and to the indexes the investigation may read. Create an **authentication token** for it (*Settings › Tokens*).
2. In Nexum: **Organizations → the organization → Sources → Add source**, type *Splunk Enterprise Security*, and: **REST address** (`https://<host>:8089`; Splunk Cloud: `https://<stack>.splunkcloud.com:8089`), the token and, optionally, the **web address** (`https://<host>:8000`) for the links to Incident Review and to the searches. Save, then **Test connection**.

The worker container must reach the REST port (8089) over HTTPS. With the approval of a verdict Nexum writes the comment on the notable and closes it (status 5, *Closed*).

**Google Security Operations (Chronicle)**

1. In the Google Cloud project bound to SecOps, create a service account and a **JSON key**. Grant it **Chronicle API Viewer** and, for approved updates (comments and closing; not needed if the organization's approval policy is *Never*), the permissions `chronicle.caseComments.update` and `chronicle.cases.update` (a custom role, or *Chronicle SOAR Admin*). Cases are read through the Chronicle API: SOAR must be on a customer-managed project with the Chronicle API enabled.
2. In Nexum: **Organizations → the organization → Sources → Add source**, type *Google Security Operations*, and: **region** (the instance's location, e.g. `us`, `eu`, `europe-west2`), **project ID**, **customer ID** (*SIEM Settings › Profile*), the JSON key and, optionally, the **console address** (`https://<tenant>.backstory.chronicle.security`) for links to the cases. Save, then **Test connection**.

The worker container must reach `oauth2.googleapis.com` and `<region>-chronicle.googleapis.com` over HTTPS. Nexum reads cases (with the involved entities of their alerts), queries events with UDM search, and, with the approval of a verdict, writes the comment on the case and closes it (reason *Malicious* or *Not malicious*, as the outcome).

Query limits and approval policy per organization: *Settings › Guardrails* (tenant), or the organization's *Guardrails* tab.

> **What an approval writes in the source:** the comment and, by default, the closure of the incident with its outcome, for every alarm of the case it decides. To keep the incidents open, or to close them in Nexum only: *Settings › Guardrails › Closing on approval*.

## Integrations (ticketing, EDR, identity, threat intelligence, SOAR)

The investigation reads the organization's ticketing, EDR and identity systems through the same plugins as Mentis (ServiceNow, Jira, CrowdStrike, Microsoft Defender for Endpoint, Trend Vision One, Microsoft Entra ID), and threat intelligence through Nexum's own plugins (VirusTotal, OpenCTI), read only. VirusTotal needs an API key (the public API allows 4 lookups a minute and 500 a day); OpenCTI the address and the API token of a user with read access to the knowledge.

1. As Super Admin, *Platform › Integrations*: enable the types Tenant Admins may configure. Turn on *private network addresses* only for on-premise systems reached through a VPN.
2. As Tenant Admin, *Organizations › <organization> › Integrations › Add integration*: type, name, address and credentials (an account with read permissions only; the permissions each product needs are in the plugin's form and in `plugins/README.md`). **Test**, then **Try a lookup** (for example a host name) to check the permissions and the fields.

SOAR integrations (Microsoft Sentinel playbooks, Splunk SOAR, Cortex XSOAR, Google SecOps SOAR, generic webhook) are the only ones that change something: they start a playbook when an analyst confirms it under the verdict. Give them an account that can start playbooks and nothing more; the permissions of each product are in the plugin's description (`plugins/<name>/`).

The worker and the API must reach each system's address over HTTPS.

## AI analysis

1. **Mentis (0.11 or later):** in Mentis, *Tenant Admin › API keys › New API key*: permission **Ask questions**, the Mentis customers Nexum serves, a duration. Copy the key.
2. In Nexum, as Tenant Admin, *Settings › AI analysis*:
   - **Models › Add model:** Anthropic, OpenAI, Azure OpenAI (endpoint, deployment, API version) or an OpenAI-compatible endpoint you host (vLLM, Ollama). The endpoint is filled in with the provider's default; enter the API key and choose the model from the list Nexum reads from the provider. Then **Test connection**. **Context window** is filled in from the provider when you choose the model; check it against the model's context as its server runs it: for Ollama, the value of `OLLAMA_CONTEXT_LENGTH` (Ollama's own default is much smaller than the model's maximum, and it silently drops the start of a longer conversation). Nexum keeps each investigation turn within this value. **Maximum reply length** can stay empty (automatic: a quarter of the context window, up to 32,000 tokens). For a model that reasons before answering (Qwen3.5 and other thinking models on Ollama), set **Reasoning** to **Off**: each step is much faster.
   - **Default model:** the model just added. **Mentis:** its address (e.g. `https://mentis.example.com`) and the key; **Test connection**. **Wait for an answer** (default 10 minutes, up to 15): Mentis on a small server can take several minutes on a long triage question.
   - **Automatic analysis** as needed; data protection is in *Settings › Guardrails*.
3. For each organization: *Organizations → the organization → AI analysis → Mentis knowledge base*: its Mentis customer.
4. Open an alarm, **Start** in the *AI investigation* band (or select several in the queue). Verdicts to approve are in *Alarms › View › To approve* and *Cases › View › To approve*.

The worker must reach the model's endpoint and Mentis over HTTPS. Models and rules can also be set for every tenant by the Super Admin in *Platform › AI analysis* (shared models, enforced rules).

## Logs and health

```sh
docker compose logs -f api worker scheduler
docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready').read().decode())"
docker compose exec api python -m app.cli audit-verify
```

Every log line is one JSON object (`docs/LOGGING.md`). Error messages in the UI show an error code: it is the `request_id` of the log lines of that request.

## Reverse proxy

Forward to `NEXUM_WEB_BIND:NEXUM_WEB_PORT` and pass `X-Forwarded-For` and `X-Forwarded-Proto`. Nexum believes `X-Forwarded-For` only from a proxy on the host or on a private network, and only its last entry (the address your proxy saw), so a client, on the private network too, cannot choose the address used by the sign-in rate limit and the audit log. With two proxies in a row, the one next to Nexum must pass on the visitor's address as the last entry (nginx: `real_ip` with the first proxy's address), or every visitor appears as the first proxy. Behind a CDN (Cloudflare), have your proxy put the visitor's address in `X-Forwarded-For` (Cloudflare: `CF-Connecting-IP`, or nginx `real_ip` with the CDN's ranges); otherwise every visitor appears as the CDN. Example (nginx on the host, inside the `server` block with your certificate; the first line tells browsers to use HTTPS only):

```nginx
add_header Strict-Transport-Security "max-age=31536000" always;
location / {
    proxy_pass http://127.0.0.1:8080;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

## Upgrading

Every release note in `docs/releases/` says what is particular to that version. In general, from the installation folder:

```sh
cd /opt/nexum
git fetch --tags
git checkout vX.Y.Z
./upgrade.sh
```

`upgrade.sh` refuses to start while investigations are running (`--force` interrupts them), makes a backup, builds the images, stops the application, migrates the data, starts everything, the source simulator too if it is there, and runs `check.sh`. The application does not answer from the stop to the end of the migrations, usually under a minute.

By hand, the same steps: `./backup.sh`, `docker compose build`, `docker compose stop web scheduler worker api`, `docker compose up -d`, `./check.sh --wait`. Nothing of the old version may run while the data is migrated.

A restart of the worker gives what is running 60 seconds to end and interrupts the AI runs that need longer: they end as *interrupted* within two minutes, the timeline says it, and the analyst starts them again.

## Check

```sh
./check.sh
```

It says what works and what does not: containers, version, migrations, worker and scheduler, whether the secret key opens the stored credentials, the web page, and warnings on the safety of the data (permissions of `.env`, age of the last backup, simulator on).

## Backup

```sh
./backup.sh
```

It writes `backups/nexum-<date>/` with the database, `.env`, the version and the checksums, reads the dump again to its end, and keeps the last 7 (`NEXUM_BACKUP_KEEP`). The application keeps working. Redis is not in it: it holds queues only, and what was waiting is queued again from the database.

- **Every night,** with root's `crontab -e`: `30 2 * * * cd /opt/nexum && ./backup.sh >> /var/log/nexum-backup.log 2>&1`
- **Off this server:** copy `backups/` elsewhere. A backup on the same disk is lost with it.
- **Encrypted:** set in `.env` either `NEXUM_BACKUP_GPG_RECIPIENT` (a public key imported in gpg: this server cannot read its own backups) or `NEXUM_BACKUP_PASSPHRASE_FILE` (a file with a passphrase, readable by root only). Keep the private key or the passphrase elsewhere too: without it the backup cannot be opened.

The backup holds `.env`, that is `NEXUM_SECRET_KEY`: without it the authenticator apps of the users and the credentials of sources, models and integrations cannot be decrypted.

## Restore

On the same server, with the version of the backup or a later one checked out and built:

```sh
./restore.sh backups/nexum-<date>
```

On a new server:

```sh
git clone https://github.com/thevidocq/nexum.git /opt/nexum
cd /opt/nexum
git checkout vX.Y.Z          # the version in the backup's manifest.txt, or a later one
# copy the backup into /opt/nexum/backups/
./restore.sh backups/nexum-<date> --with-env
```

It checks the backup before touching anything, asks for confirmation, **replaces all the data**, and ends with `check.sh`. The new database is made beside the present one, which is replaced only when the new one is complete. What happened after the backup is lost in Nexum, not in the sources: the alarms are read again from where the backup had arrived.

**Try it on another machine** now and then, a backup nobody ever restored is not a backup:

```sh
./restore.sh backups/nexum-<date> --with-env --trial
```

`--trial` leaves worker and scheduler off. Without it the copy, which has the real credentials, would read the real sources, send them comments and closures, and start investigations. When done: `docker compose down -v`.

## Going back after an upgrade

Migrations are not undone: the way back is the backup that `upgrade.sh` made.

```sh
cd /opt/nexum
./restore.sh backups/nexum-<date of the upgrade> --with-version
```

`--with-version` checks out the version the backup was made with (`commit` in its `manifest.txt`), builds it and restores the data. To upgrade again: `git checkout main` or the new release, then `./upgrade.sh`.
