# Architecture and data

What Nexum is made of and, above all, **which data leaves it** and who gets it.

```flow
lanes: People, Nexum services, Data, External systems
person 1.1! user Analyst | From the browser, on a computer or a phone.
web 2.2 shield Web | The only exposed point: everything goes through it.
api 2.3 activity API | Checks access and permissions, serves the pages.
db 3.3 file Database | Alarms, cases, verdicts and audit log.
redis 3.4 layers Queues | The work that waits: reads, investigations, updates.
timer 2.5 clock Scheduler | Starts the work at the right time.
worker 2.6 spark Worker | Does the reads, the investigations and the updates.
siem 4.7 bell Customer's SIEM | Incidents, logs and comments.
model 4.8 spark AI model | Receives the data of the investigation.
mentis 4.9 file Mentis | Receives questions, answers from the documents.
tools 4.10 plug Integrations | EDR, identity, tickets, SOAR.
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

The arrows show the main path. The worker reads and writes the database too: its arrow is left out for clarity.

## What reaches the AI model

| Data | Does it? |
| --- | --- |
| Alarm: title, description, entities, tactics | Yes, with the real names of users, hosts and addresses |
| Whole log lines | **No**, while *Raw log protection* is on (it is, at first) |
| Query results | In short: column names, number of rows, most frequent values |
| Related alarms of the same customer | Yes |
| Answers of Mentis and of the integrations | Yes |
| Data of other customers | **Never** |
| Credentials of sources and integrations | **Never** |

The analyst always sees the rows a query read, in the *Investigation* tab.

The model can be an external service (Anthropic, OpenAI, Mistral, Azure OpenAI) or one **hosted in your own network**: then the data does not leave it. It is chosen for the tenant or for a single customer.

## How customers are kept apart

- Every request is limited to the user's tenant, and the database itself refuses the rows of the others.
- An analyst sees only the assigned organizations.
- A query reads only the source of the alarm's customer.

## How access is protected

- Password and second factor, required except for recorded exemptions.
- Credentials and keys stored **encrypted** and never shown again.
- Every action is in the [audit log](?topic=audit), which cannot be changed.
- In the customer's systems Nexum **reads**. It writes only the approved comment and closure, and starts the playbooks a person confirmed.
