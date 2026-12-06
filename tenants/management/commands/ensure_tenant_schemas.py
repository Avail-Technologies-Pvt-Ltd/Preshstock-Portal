from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection
from django_tenants.utils import schema_context
from tenants.models import Company

_REQUIRED_COLUMNS = (
    ("shrinkage_loss_cents", "bigint NOT NULL DEFAULT 0"),
    ("customer_returns_cents", "bigint NOT NULL DEFAULT 0"),
    ("net_profit_cents", "bigint NULL"),
)


class Command(BaseCommand):
    help = "Runs tenant schema migrations and verifies Meat Profit columns exist on every tenant schema."

    def handle(self, *args, **options):
        with connection.cursor() as cur:
            cur.execute(
                """
                ALTER TABLE IF EXISTS public.tenants_company
                    ADD COLUMN IF NOT EXISTS grace_period_days integer NOT NULL DEFAULT 30,
                    ADD COLUMN IF NOT EXISTS phone varchar(64) NOT NULL DEFAULT '',
                    ADD COLUMN IF NOT EXISTS subscription_ends_at timestamp with time zone NULL;
                """
            )
        for comp in Company.objects.exclude(schema_name="public"):
            self.stdout.write(f"Verifying migrations for schema={comp.schema_name}...")
            try:
                call_command(
                    "migrate_schemas",
                    schema_name=comp.schema_name,
                    interactive=False,
                    verbosity=1,
                )
            except Exception as exc:
                self.stderr.write(f"[WARN] migrate_schemas failed for {comp.schema_name}: {exc}")

        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT table_schema
                FROM information_schema.tables
                WHERE table_name = 'sync_gateway_dailysalessummary'
                  AND table_schema <> 'public'
                """
            )
            schemas = [row[0] for row in cur.fetchall()]

        for schema in schemas:
            with connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = %s
                      AND table_name = 'sync_gateway_dailysalessummary'
                    """,
                    [schema],
                )
                existing_cols = {row[0] for row in cur.fetchall()}

            missing_ddls = [
                f"ADD COLUMN IF NOT EXISTS {col} {col_def}"
                for col, col_def in _REQUIRED_COLUMNS
                if col not in existing_cols
            ]
            if missing_ddls:
                with schema_context(schema):
                    with connection.cursor() as cur:
                        cur.execute(f"ALTER TABLE sync_gateway_dailysalessummary {', '.join(missing_ddls)};")
            self.stdout.write(self.style.SUCCESS(f"[OK] Verified Meat Profit columns on schema={schema}"))
