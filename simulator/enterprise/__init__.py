"""Companies at work, for the scenarios that ask for it (`activities: written`, docs/SIMULATOR.md).

The alarms are not drawn one by one: each belongs to an *activity*, an attack or a legitimate job, written from its first
step to its last with its people, computers, addresses and traces in the logs. What happened is therefore known, and so is
which alarms belong together.

- `directory.py`: the people, computers and servers of a company;
- `activity.py`: what an activity is made of, and the rows of the logs;
- `attacks.py`, `intrusions.py`: the attacks; `routines.py`: the legitimate activities that raise alarms;
- `everyday.py`: the alarms of a rule that is wrong, and those of what a person does every day;
- `workday.py`: what everybody does every day, and the scheduled jobs;
- `timeline.py`: when each thing happens."""
