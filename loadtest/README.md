# Load test

Twenty analysts at work on 100,000 alarms, as before every release (docs/DESIGN.md, *Performance and concurrency targets*).
Never on an installation in use: the data stays.

1. Load a scenario of the simulator (docs/SIMULATOR.md) and copy its database:
   `createdb -T nexum nexum_load`
2. Add the alarms, about two minutes for 100,000:
   `psql -d nexum_load -v alarms=100000 -f loadtest/data.sql`
   They come with entities, investigations, steps and cases, and with twenty analysts (`load-1@load.test` ...) that have the
   password of the tenant's first analyst.
3. Start the API on that database and run the test (it needs `httpx`):
   `python loadtest/run.py http://127.0.0.1:8000 --password '...' --analysts 20 --seconds 100`

It first asks each request alone, then has all the analysts work at the same time: queue, counts, search, alarms, cases,
takes of the same alarms, notes. It fails when a request fails, or when 5% of a kind take longer than 300 ms.

## Results

100,000 alarms (2,000 open), 10,000 cases, 57,000 investigations, on 2 vCPU shared with the test; milliseconds, 20 analysts.

| Request | Before: half | Before: 95% | Now: half | Now: 95% |
| --- | ---: | ---: | ---: | ---: |
| Search | 4,708 | 11,150 | 33 | 75 |
| Cases, open | 3,303 | 8,107 | 88 | 191 |
| Alarm counts | 2,252 | 5,628 | 105 | 251 |
| Queue, all | 2,277 | 5,509 | 205 | 418 |
| Queue, open | 1,181 | 4,365 | 92 | 313 |
| Related alarms | 1,160 | 3,923 | 20 | 82 |
| Case counts | 981 | 3,316 | 58 | 184 |
| Alarm | 405 | 1,553 | 24 | 128 |

The queue is just over the target at its slowest 5%, on half the processors of the minimum production host.
