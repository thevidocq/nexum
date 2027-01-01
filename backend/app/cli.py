"""Server-side commands.

    python -m app.cli create-admin --email admin@example.com --name "Platform Admin"
    python -m app.cli audit-verify
    python -m app.cli health                         (what check.sh prints)
    python -m app.cli sim list | load <scenario> [--language it] | switch <scenario> | status | report | clear | reset
                                                     (docs/SIMULATOR.md)
    python -m app.cli eval start | report [--cases] | remove   (docs/SIMULATOR.md, Evaluation)
    python -m app.cli stop-analyses                  (every investigation queued or running)
    python -m app.cli find-duplicates [--hours 48]   (duplicates among open alarms imported before 0.6)
"""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import func, select

from app.core import security
from app.core.db import dispose_engine, session_scope
from app.core.logging import configure_logging, emit
from app.models import Tenant, User
from app.services import audit, platform_events
from app.services.context import system_actor


async def create_admin(email: str, name: str) -> int:
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat password: "):
        print("Passwords do not match.", file=sys.stderr)  # noqa: T201 - interactive command
        return 1
    problem = security.password_problem(password)
    if problem:
        print(f"Password rejected: {problem}", file=sys.stderr)  # noqa: T201
        return 1
    async with session_scope("platform") as db:
        if await db.scalar(select(User.id).where(func.lower(User.email) == email.lower())):
            print("A user with this e-mail already exists.", file=sys.stderr)  # noqa: T201
            return 1
        user = User(tenant_id=None, email=email, display_name=name, role="super_admin", status="active",
                    password_hash=security.hash_password(password), mfa_required=True)
        db.add(user)
        await db.flush()
        await audit.record(db, system_actor(), "user.invited", tenant_id=None, target_type="user", target_id=user.id,
                           target_label=email, changes={"role": "super_admin", "created_by": "cli"})
        await db.commit()
    print(f"Super admin {email} created. Sign in to set up the authenticator app.")  # noqa: T201
    return 0


async def audit_verify() -> int:
    ok_all = True
    async with session_scope("platform") as db:
        tenant_ids = [None, *(await db.scalars(select(Tenant.id))).all()]
        for tid in tenant_ids:
            ok, checked, broken = await audit.verify_chain(db, tid)
            chain = str(tid) if tid else "platform"
            if ok:
                emit("audit.chain.verified", chain=chain, records=checked)
            else:
                ok_all = False
                emit("audit.chain.broken", chain=chain, records=checked, broken_id=broken)
                await platform_events.open_problem(db, "audit", "audit.chain.broken",
                                                   f"Audit chain {chain} broken at record {broken}",
                                                   tenant_id=tid, details={"record_id": broken})
        await db.commit()
    return 0 if ok_all else 2


async def find_duplicates(hours: int) -> int:
    """Run the duplicate rule (app.cases.duplicates) on the new alarms of the last `hours` that are in no case, oldest first:
    one in a case is decided with it."""
    from datetime import UTC, datetime, timedelta

    from app.cases import duplicates
    from app.models import Alarm, Connector

    since = datetime.now(UTC) - timedelta(hours=hours)
    async with session_scope("platform") as pdb:
        connectors = list((await pdb.scalars(select(Connector))).all())
    found = 0
    for connector in connectors:
        async with session_scope("tenant", connector.tenant_id) as db:
            ids = list((await db.scalars(select(Alarm.id).where(
                Alarm.connector_id == connector.id, Alarm.created_at >= since, Alarm.state == "new",
                Alarm.duplicate_of.is_(None), Alarm.case_id.is_(None)).order_by(Alarm.created_at))).all())
            found += await duplicates.detect(db, connector, ids)
            await db.commit()
    sys.stdout.write(f"{found} duplicates found among the new alarms in no case of the last {hours} hours.\n")
    return 0


async def sim_command(args: argparse.Namespace) -> int:
    from app.sim import service as sim

    out = sys.stdout.write
    try:
        if args.sim_command == "list":
            for sc in await sim.scenarios():
                out(f"{sc['name']:<14} {sc['description']}\n")
                for src in sc["sources"]:
                    out(f"{'':<14}   {src['name']:<16} {src['type']:<10} {src['incidents_per_day']:g} incidents/day\n")
            return 0
        if args.sim_command == "load":
            r = await sim.load(args.scenario, args.language)
            out(f"Tenant '{r.tenant}' created: {r.organizations} organizations, {r.connectors} simulated connectors.\n")
            out("The connectors read the simulator every 60 s; the first alarms appear within a minute.\n\n")
            out("Sign-in accounts (shown only now; no second factor, simulated tenant only):\n")
            for c in r.users:
                out(f"  {c.role:<13} {c.email:<34} {c.password}\n")
            return 0
        if args.sim_command == "status":
            st = await sim.status()
            running = st["simulator"].get("running")
            since = st["simulator"].get("started_at")
            out(f"Simulator: scenario {running} since {since}\n" if running else "Simulator: no scenario running\n")
            for src in st["simulator"].get("sources", []):
                fault = f"  fault now: {src['fault_now']}" if src["fault_now"] else ""
                out(f"  {src['name']:<16} {src['incidents']:>6} incidents in the source{fault}\n")
            for t in st["nexum"]:
                out(f"Nexum: {t['tenant']}\n")
                for name, n in t["alarms_by_connector"].items():
                    out(f"  {name:<16} {n:>6} alarms\n")
            return 0
        if args.sim_command == "report":
            from app.sim import report

            out("\n".join(report.lines(await report.report())) + "\n")
            return 0
        if args.sim_command in ("clear", "switch"):
            from app.sim.clear import clear

            c = await clear(args.scenario if args.sim_command == "switch" else None)
            if args.sim_command == "switch":
                out(f"Scenario running: {args.scenario}.\n")
            out(f"Deleted: {c.alarms} alarms and {c.cases} cases, with their investigations.\n")
            if c.removed or c.added:
                out(f"Connectors removed: {', '.join(c.removed) or 'none'}. Added: {', '.join(c.added) or 'none'}.\n")
            out("Kept: tenant, organizations, users, connectors, integrations, settings and evaluations.\n")
            out(f"{c.sources} sources are read again: the recent alarms appear within a couple of minutes.\n")
            return 0
        r = await sim.reset()
        if r.simulator_problem:
            out(f"Warning: {r.simulator_problem}\n")
        out(f"Deleted: {', '.join(r.tenants) if r.tenants else 'no simulated tenant'}.\n")
        return 0
    except sim.SimError as exc:
        print(f"Error: {exc}", file=sys.stderr)  # noqa: T201 - interactive command
        return 1


RESULTS = {"right": "RIGHT", "wrong": "WRONG", "undecided": "UNDECIDED", "failed": "FAILED", "waiting": "..."}


async def stop_analyses() -> int:
    from app.ai import runs
    queued, running = await runs.stop_all("console")
    sys.stdout.write(f"Stopped: {queued} queued, {running} running (they end within seconds). The verdicts given stay.\n")
    return 0


async def eval_cases(command: str) -> None:
    from app.sim import evaluation_cases
    out = sys.stdout.write
    if command == "start":
        name, started = await evaluation_cases.start()
        out(f"{name}: {started} cases under investigation. See how it goes with: eval report --cases\n")
        return
    name, models, lines = await evaluation_cases.report()
    out(f"{name}   model: {models or '-'}\n\n")
    for x in lines:
        verdict = x.error or ("-" if x.result == "waiting" else x.outcome or "undetermined")
        numbers = f"  {x.confidence}%  {x.minutes} min" if x.confidence is not None else ""
        out(f"{RESULTS[x.result]:<10} {', '.join(x.cases) or '-':<9} {x.key}: {verdict}{numbers}\n")
        for a in x.alarms:
            out(f"{'':<10} {'ok ' if a.result == 'right' else 'NO '} {a.ref:<6} {'linked  ' if a.linked else 'left out'}  "
                f"expected {a.expected}, ends {a.outcome or 'undetermined'}  {a.title}\n")
        if x.apart:
            out(f"{'':<10} of the same attack, left out: {', '.join(x.apart)}\n")
        if x.mixed:
            out(f"{'':<10} of another attack, taken for the same: {', '.join(x.mixed)}\n")
        if x.result in ("wrong", "undecided"):
            out(f"{'':<10} what decides: {x.why}\n")
    count = {r: sum(x.result == r for x in lines) for r in RESULTS}
    missed = [a.ref for x in lines for a in x.alarms if a.expected == "malicious" and a.result == "wrong"]
    out(f"\nRight {count['right']} of {len(lines)}. Wrong {count['wrong']}, undecided {count['undecided']}, "
        f"failed {count['failed']}, still to finish {count['waiting']}.\n"
        f"Attacks that would be closed as legitimate: {', '.join(missed) or 'none'}.\n")


async def eval_command(command: str, cases: bool = False) -> int:
    from app.sim import evaluation
    from app.sim.service import SimError

    out = sys.stdout.write
    try:
        if cases and command != "remove":
            await eval_cases(command)
            return 0
        if command == "start":
            name, started, refused = await evaluation.start()
            out(f"{name}: {started} investigations started.\n")
            for alarm_id, code in refused.items():
                out(f"  not started: {alarm_id} ({code})\n")
            out("They run one after the other or together, as the workers allow. See how it goes with: eval report\n")
            return 0
        if command == "remove":
            out(f"{await evaluation.remove()} evaluations removed.\n")
            return 0
        name, models, lines = await evaluation.report()
        out(f"{name}   model: {models or '-'}\n\n")
        for x in lines:
            verdict = x.error or ("-" if x.result == "waiting" else x.outcome or "undetermined")
            numbers = f"{x.confidence}%  answers {x.answered}  {x.minutes} min" if x.confidence is not None else ""
            out(f"{RESULTS[x.result]:<10} {x.ref:<6} {x.title}{'   (harder)' if x.hard else ''}\n")
            out(f"{'':<10} expected {x.expected}, verdict {verdict}  {numbers}\n")
            if x.result in ("wrong", "undecided"):
                out(f"{'':<10} what decides: {x.why}\n")
        count = {r: sum(x.result == r for x in lines) for r in RESULTS}
        for kind, group in (("Plain", [x for x in lines if not x.hard]), ("Harder", [x for x in lines if x.hard])):
            out(f"\n{kind} cases: {sum(x.result == 'right' for x in group)} of {len(group)} right.")
        out(f"\nRight {count['right']} of {len(lines)}. Wrong {count['wrong']}, undecided {count['undecided']}, "
            f"failed {count['failed']}, still to finish {count['waiting']}.\n")
        return 0
    except SimError as exc:
        print(f"Error: {exc}", file=sys.stderr)  # noqa: T201 - interactive command
        return 1


def main() -> None:
    configure_logging("cli", to_stderr=True)
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="Create a super admin")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    sub.add_parser("audit-verify", help="Verify every audit hash chain")
    sub.add_parser("health", help="State of the application, one result a line (check.sh)")
    p = sub.add_parser("find-duplicates", help="Mark duplicates among recent open alarms")
    p.add_argument("--hours", type=int, default=48)
    p = sub.add_parser("sim", help="Source simulator (docs/SIMULATOR.md)")
    simsub = p.add_subparsers(dest="sim_command", required=True)
    simsub.add_parser("list", help="Scenarios available in the simulator")
    lp = simsub.add_parser("load", help="Create a simulated tenant from a scenario and start it")
    lp.add_argument("scenario")
    lp.add_argument("--language", choices=("en", "it"), default="en")
    wp = simsub.add_parser("switch", help="As clear, and go on with another scenario of the same organizations")
    wp.add_argument("scenario")
    simsub.add_parser("report", help="Grouping and verdicts compared with what really happened, by SIEM (mssp-enterprise…)")
    simsub.add_parser("status", help="Running scenario, incidents in the sources, alarms in Nexum")
    simsub.add_parser("clear", help="Delete the simulated alarms and cases, keep the configuration, import again")
    simsub.add_parser("reset", help="Stop the scenario and delete every simulated tenant")
    sub.add_parser("stop-analyses", help="Stop every investigation queued or running, of every tenant")
    p = sub.add_parser("eval", help="Measure the investigations on simulated alarms whose truth is known")
    p.add_argument("eval_command", choices=("start", "report", "remove"))
    p.add_argument("--cases", action="store_true", help="The cases (alarms that belong together or not), not the single alarms")
    args = parser.parse_args()

    async def run() -> int:
        try:
            if args.command == "create-admin":
                return await create_admin(args.email, args.name)
            if args.command == "sim":
                return await sim_command(args)
            if args.command == "eval":
                return await eval_command(args.eval_command, args.cases)
            if args.command == "health":
                from app.services.health import command
                return await command()
            if args.command == "stop-analyses":
                return await stop_analyses()
            if args.command == "find-duplicates":
                return await find_duplicates(args.hours)
            return await audit_verify()
        finally:
            await dispose_engine()

    sys.exit(asyncio.run(run()))


if __name__ == "__main__":
    main()
