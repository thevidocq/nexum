# Architecture and data processing

Describes the components of Nexum and **the data transmitted externally**, with its recipients.

```flow
lanes: Users, Nexum services, Data, External systems
person 1.1! user User | Access from a browser, on a computer or mobile device.
web 2.2 shield Web | Only exposed point of the platform.
api 2.3 activity API | Authentication, permissions and application functions.
db 3.3 file Database | Alarms, cases, verdicts and audit log.
timer 2.5 clock Scheduler | Scheduling of periodic activities.
redis 3.4 layers Queues | Pending activities: ingestion, investigations, updates.
worker 2.6 spark Worker | Execution of ingestion, investigations and updates.
siem 4.7 bell Customer's SIEM | Incidents, logs and comments.
model 4.8 spark AI model | Data of the investigation.
mentis 4.9 file Mentis | Questions and documented answers.
tools 4.10 plug Integrations | EDR, identity, ticketing, SOAR.
person > web
web > api
api > db
api > redis
timer > redis
redis > worker
worker > siem
worker > model
worker > mentis
worker > tools
```

The diagram shows the main flows. For readability the connection between worker and database is omitted.

## Data transmitted to the AI model

| Data | Transmitted |
| --- | --- |
| Title, description, entities and tactics of the alarm | Yes, with the actual names of users, hosts and addresses |
| Complete log lines | **No**, with *Raw log protection* active (default setting) |
| Query results | In summary form: columns, number of rows, most frequent values |
| Related alarms of the same organization | Yes |
| Answers of Mentis and of the integrations | Yes |
| Data of other organizations | **Never** |
| Credentials of sources and integrations | **Never** |

The analyst can always consult the rows returned by a query, in the *Investigation* tab.

The model can be an external service (Anthropic, OpenAI, Mistral, Azure OpenAI) or a model **hosted in the corporate network**: in the latter case the data does not leave the infrastructure. The configuration can be defined per tenant or per organization.

## Separation of customers

- Every request is limited to the user's tenant; the control is also applied at database level.
- The analyst has visibility only of the assigned organizations.
- A query interrogates only the source of the organization the alarm belongs to.

## Access protection

- Authentication with password and second factor, mandatory except for recorded exemptions.
- Credentials and API keys **encrypted** and no longer viewable after saving.
- Every operation tracked in the [audit log](?topic=audit), which cannot be modified.
- **Read-only** access to the customer's systems, except for the approved comment and closure and for the playbooks confirmed by the analyst.
