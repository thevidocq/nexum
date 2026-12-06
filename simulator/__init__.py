"""Nexum source simulator: emulates the APIs of the SIEMs and EDRs Nexum ingests from.

Development and demo tool. It runs as the `simulator` Compose service (profile `sim`) and is never part
of a production deployment. Scenarios (`scenarios/*.yaml`) describe organizations, sources, the alarms they
raise over time and the faults they suffer; the generation is deterministic, so the same scenario started
at the same time always serves the same data. See docs/SIMULATOR.md.
"""
