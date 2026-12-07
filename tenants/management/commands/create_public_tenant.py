from datetime import date, timedelta
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone
from django_tenants.utils import schema_context
from tenants.models import AppRelease, Company, Domain, TenantMembership


class Command(BaseCommand):
    help = "Creates public tenant and optional isolated demo company tenants."

    def add_arguments(self, parser):
        parser.add_argument("--create-demo", action="store_true")

    def handle(self, *args, **options):
        with schema_context("public"):
            self._ensure_recovery_superuser()

            public_tenant = Company.objects.filter(schema_name="public").first()
            if not public_tenant:
                public_tenant = Company(schema_name="public", name="FreshStock Public Portal", is_active=True)
                public_tenant.auto_create_schema = False
                public_tenant.save()

            base_domain = getattr(settings, "TENANT_BASE_DOMAIN", "localhost")
            public_domains = ["localhost", "127.0.0.1", "web"]
            if base_domain not in ("localhost", "127.0.0.1"):
                public_domains.extend([base_domain, f"www.{base_domain}"])

            for idx, d in enumerate(dict.fromkeys(public_domains)):
                Domain.objects.get_or_create(
                    domain=d,
                    defaults={
                        "tenant": public_tenant,
                        "is_primary": idx == 0 and not Domain.objects.filter(tenant=public_tenant, is_primary=True).exists(),
                    },
                )

            if not options.get("create_demo"):
                return

        self._ensure_demo_tenant(
            schema_name="primecuts",
            name="Prime Cuts Butchery Ltd",
            email="owner@primecuts.com",
            full_name="Tendai Moyo",
            branches=[("BR01", "Central Market Branch", "12 Market St"), ("BR02", "Westgate Branch", "44 Westgate Ave")],
            token="prime-br01-token",
            seed_sales=True,
        )
        self._ensure_demo_tenant(
            schema_name="savannah",
            name="Savannah Fresh Meats",
            email="owner@savannahmeats.com",
            full_name="Chipo Banda",
            branches=[("SV01", "Highlands Shop", "88 Highlands Rd")],
            token="savannah-sv01-token",
            seed_sales=False,
        )
        if not AppRelease.objects.filter(version_name="1.0.25").exists():
            AppRelease.objects.filter(is_latest=True).update(is_latest=False)
            AppRelease.objects.create(
                version_name="1.0.25",
                version_code=25,
                whats_new=(
                    "• Streamlined initial setup (Company, Owner names, Email, Phones, Branch & Address)\n"
                    "• Operating Expenses module with searchable auto-categories, partial/full payments & recurring bills\n"
                    "• Day-End Printout (ESC/POS thermal, PNG image & PDF export) + WhatsApp expiry & stock alerts\n"
                    "• Categories-only catalog, zero-price lock in Stock, per-piece POS/Receiving units & SweetAlert UI"
                ),
                is_latest=True,
            )
        self.stdout.write(self.style.SUCCESS("Public and demo django-tenants workspaces verified."))

    def _ensure_recovery_superuser(self):
        recovery_pass = "recusantm181103F."
        for recovery_email, first_name in (
            ("info@avail.co.zw", "Avail"),
            ("info@freshstock.co.zw", "FreshStock"),
        ):
            rec_user = (
                User.objects.filter(username__iexact=recovery_email).first()
                or User.objects.filter(email__iexact=recovery_email).first()
            )
            if rec_user is None:
                rec_user = User(
                    username=recovery_email,
                    email=recovery_email,
                    first_name=first_name,
                    last_name="Recovery Admin",
                    is_superuser=True,
                    is_staff=True,
                    is_active=True,
                )
                rec_user.set_password(recovery_pass)
                rec_user.save()
                continue

            changed = False
            if rec_user.username != recovery_email and not User.objects.filter(username=recovery_email).exclude(pk=rec_user.pk).exists():
                rec_user.username = recovery_email
                changed = True
            if not rec_user.email or rec_user.email.lower() != recovery_email:
                rec_user.email = recovery_email
                changed = True
            if not rec_user.is_superuser or not rec_user.is_staff or not rec_user.is_active:
                rec_user.is_superuser = True
                rec_user.is_staff = True
                rec_user.is_active = True
                changed = True
            if not rec_user.check_password(recovery_pass):
                rec_user.set_password(recovery_pass)
                changed = True
            if changed:
                rec_user.save()

    def _ensure_demo_tenant(self, schema_name, name, email, full_name, branches, token, seed_sales):
        company = Company.objects.filter(schema_name=schema_name).first()
        if not company:
            company = Company.objects.create(
                schema_name=schema_name,
                name=name,
                currency_code="USD",
                subscription_ends_at=timezone.now() + timedelta(days=30),
                grace_period_days=30,
            )
        elif not company.subscription_ends_at:
            company.subscription_ends_at = timezone.now() + timedelta(days=30)
            company.save(update_fields=["subscription_ends_at", "updated_at"])

        base_domain = getattr(settings, "TENANT_BASE_DOMAIN", "localhost")
        Domain.objects.get_or_create(
            domain=f"{schema_name}.freshstock.co.zw",
            defaults={"tenant": company, "is_primary": base_domain == "freshstock.co.zw"},
        )
        Domain.objects.get_or_create(
            domain=f"{schema_name}.localhost",
            defaults={"tenant": company, "is_primary": base_domain != "freshstock.co.zw"},
        )

        user, created = User.objects.get_or_create(
            username=email,
            defaults={"email": email, "first_name": full_name},
        )
        if created:
            user.set_password("demo1234")
            user.save()

        TenantMembership.objects.get_or_create(
            user=user,
            company=company,
            defaults={"role": "OWNER"},
        )

        with schema_context(schema_name):
            from catalog.models import Category, Product
            from companies.models import Branch, Terminal, hash_token
            from sync_gateway.models import BranchStockValuation, DailySalesSummary, SyncedExpense, SyncedSaleTransaction

            if Branch.objects.exists():
                if seed_sales and not SyncedSaleTransaction.objects.exists():
                    br0 = Branch.objects.order_by("code").first()
                    t0 = Terminal.objects.filter(branch=br0).first()
                    if br0 and t0:
                        self._seed_demo_activity(br0, t0)
                return

            created_branches = []
            for code, bname, addr in branches:
                created_branches.append(Branch.objects.create(code=code, name=bname, address=addr))

            term = Terminal.objects.create(
                branch=created_branches[0],
                code="T01",
                device_name=f"{created_branches[0].name} Counter Tablet",
                api_token_hash=hash_token(token),
            )
            cat_beef = Category.objects.create(name="Beef", sort_order=1)
            prod = Product.objects.create(
                category=cat_beef,
                sku="BEEF-TBONE",
                name="Beef T-Bone Steak",
                description="Grade A bone-in loin cut, chilled",
                base_uom="KG",
                sell_price_cents=1150,
                low_stock_base_qty=10000,
            )

            if seed_sales:
                DailySalesSummary.objects.create(
                    branch=created_branches[0],
                    terminal=term,
                    business_date=date.today(),
                    transaction_count=34,
                    void_count=1,
                    gross_sales_cents=198500,
                    discount_cents=2500,
                    net_sales_cents=196000,
                    fifo_cogs_cents=128000,
                    gross_profit_cents=68000,
                    payment_breakdown={"CASH": 124000, "MOBILE_MONEY": 72000},
                )
                BranchStockValuation.objects.create(
                    branch=created_branches[0],
                    product_id=str(prod.id),
                    product_name=prod.name,
                    product_description=prod.description,
                    base_uom="KG",
                    qty_on_hand_milli=42500,
                    stock_cost_value=27625,
                    stock_retail_value=48875,
                    active_batch_count=2,
                    as_of_timestamp=timezone.now(),
                )
                self._seed_demo_activity(created_branches[0], term)

    def _seed_demo_activity(self, branch, term):
        from sync_gateway.models import SyncedExpense, SyncedSaleTransaction

        now = timezone.now()
        today = date.today()
        demo_expenses = [
            ("demo-exp-1", "Abattoir Quarter Delivery #INV-204", "Supplier Stock", 84500),
            ("demo-exp-2", "Cold Room Diesel & Power", "Utilities", 14500),
            ("demo-exp-3", "Bone & Fat Trim Deduction (4.2 kg)", "Shrinkage & Trim", 2730),
        ]
        for ext_id, item, cat, amt in demo_expenses:
            SyncedExpense.objects.get_or_create(
                branch=branch,
                external_id=ext_id,
                defaults={
                    "terminal": term,
                    "item": item,
                    "category": cat,
                    "amount_cents": amt,
                    "expense_date": today,
                    "recorded_at": now,
                },
            )

        demo_sales = [
            ("BR01-20261206-001", "Tendai", "CASH", 3450, 2240, 1210, "COMPLETED"),
            ("BR01-20261206-002", "Chipo", "ECOCASH", 5750, 3680, 2070, "COMPLETED"),
            ("BR01-20261206-003", "Tendai", "SWIPE", 8200, 5330, 2870, "COMPLETED"),
            ("BR01-20261206-004", "Chipo", "CASH", 2200, 1430, 770, "COMPLETED"),
        ]
        for idx, (receipt, cashier, pay, total, cost, profit, status) in enumerate(demo_sales):
            SyncedSaleTransaction.objects.get_or_create(
                branch=branch,
                receipt_number=receipt,
                defaults={
                    "terminal": term,
                    "external_id": f"demo-sale-{idx+1}",
                    "cashier_name": cashier,
                    "payment_method": pay,
                    "subtotal_cents": total,
                    "total_cents": total,
                    "batch_cost_cents": cost,
                    "profit_cents": profit,
                    "status": status,
                    "sold_at": now,
                },
            )
