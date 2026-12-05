"""Server-side commands.

    python -m app.cli create-admin --email admin@example.com --name "Platform Admin"
    python -m app.cli audit-verify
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


def main() -> None:
    configure_logging("cli")
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="Create a super admin")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    sub.add_parser("audit-verify", help="Verify every audit hash chain")
    args = parser.parse_args()

    async def run() -> int:
        try:
            if args.command == "create-admin":
                return await create_admin(args.email, args.name)
            return await audit_verify()
        finally:
            await dispose_engine()

    sys.exit(asyncio.run(run()))


if __name__ == "__main__":
    main()
