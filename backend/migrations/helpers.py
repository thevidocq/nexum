"""Helpers shared by migrations: grants to the application role and row-level security policies."""

from alembic import op

from app.core.config import get_settings


def _role() -> str:
    role = get_settings().app_db_role
    if not role.replace("_", "").isalnum():
        raise ValueError(f"invalid application role name: {role!r}")
    return role


def ensure_app_role() -> None:
    """Create the application role without login if it is missing (the installer sets its password)."""
    role = _role()
    op.execute(f"""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN
            CREATE ROLE {role} NOLOGIN;
          END IF;
        END $$
    """)


def grant_app_role(tables: list[str], privileges: str = "SELECT, INSERT, UPDATE, DELETE") -> None:
    ensure_app_role()
    role = _role()
    for table in tables:
        op.execute(f"GRANT {privileges} ON TABLE {table} TO {role}")
    op.execute(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {role}")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")


def enable_tenant_rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY tenant_isolation ON {table}
        USING (current_setting('app.scope', true) = 'platform'
               OR (tenant_id IS NOT NULL AND tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid))
        WITH CHECK (current_setting('app.scope', true) = 'platform'
               OR (tenant_id IS NOT NULL AND tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid))
    """)
