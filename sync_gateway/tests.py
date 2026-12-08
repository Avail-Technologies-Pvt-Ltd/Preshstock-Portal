import json
from datetime import timedelta
from django.contrib.auth.models import User
from django.utils import timezone
from django_tenants.test.cases import FastTenantTestCase
from django_tenants.test.client import TenantClient
from django_tenants.utils import schema_context
from catalog.models import Category, Product
from companies.models import Branch, PairingCode, Terminal, hash_token
from sync_gateway.models import BranchStockValuation, DailySalesSummary
from tenants.models import Company, Domain, TenantMembership


class FreshStockTenantTests(FastTenantTestCase):
    @classmethod
    def setup_tenant(cls, tenant):
        tenant.name = "Prime Cuts"
        tenant.currency_code = "USD"
        return tenant

    def setUp(self):
        super().setUp()
        self.owner = User.objects.create_user(username="owner@prime.com", email="owner@prime.com", password="pw")
        TenantMembership.objects.create(user=self.owner, company=self.tenant, role="OWNER")

        with schema_context(self.tenant.schema_name):
            self.br1 = Branch.objects.create(code="BR01", name="Central")
            self.br2 = Branch.objects.create(code="BR02", name="Westgate")
            self.term1 = Terminal.objects.create(
                branch=self.br1,
                code="T01",
                device_name="Counter 1",
                api_token_hash=hash_token("token-a1"),
            )

    def test_pairing_sync_and_idempotency_within_tenant_schema(self):
        client = TenantClient(self.tenant)
        with schema_context(self.tenant.schema_name):
            pairing = PairingCode.generate_for_branch(self.br2, terminal_code="T02", device_name="Scale Tablet")

        pair_res = client.post(
            "/api/v1/sync/pair",
            data=json.dumps({"pairingCode": pairing.code}),
            content_type="application/json",
        )
        self.assertEqual(pair_res.status_code, 200)
        device_token = pair_res.json()["deviceToken"]

        payload = {
            "summaries": [
                {
                    "businessDate": "2026-12-04",
                    "transactionCount": 12,
                    "voidCount": 0,
                    "grossSalesCents": 80000,
                    "discountCents": 0,
                    "taxCents": 0,
                    "netSalesCents": 80000,
                    "fifoCogsCents": 52000,
                    "grossProfitCents": 28000,
                    "paymentBreakdown": {"CASH": 80000},
                }
            ]
        }
        res1 = client.post(
            "/api/v1/sync/summaries",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=device_token,
        )
        self.assertEqual(res1.status_code, 200)

        payload["summaries"][0]["netSalesCents"] = 85000
        res2 = client.post(
            "/api/v1/sync/summaries",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=device_token,
        )
        self.assertEqual(res2.status_code, 200)

        with schema_context(self.tenant.schema_name):
            self.assertEqual(DailySalesSummary.objects.filter(branch=self.br2).count(), 1)
            self.assertEqual(DailySalesSummary.objects.get(branch=self.br2).net_sales_cents, 85000)

            val_res = client.post(
                "/api/v1/sync/stock-valuations",
                data=json.dumps(
                    {
                        "asOfTimestamp": 1764864000000,
                        "valuations": [
                            {
                                "productId": "prod-1",
                                "productName": "Beef Chuck",
                                "productDescription": "Boneless stewing beef",
                                "baseUom": "KG",
                                "qtyOnHandMilli": 15000,
                                "stockCostValueCents": 9000,
                                "stockRetailValueCents": 14250,
                                "activeBatchCount": 1,
                            }
                        ],
                    }
                ),
                content_type="application/json",
                HTTP_X_DEVICE_TOKEN=device_token,
            )
            self.assertEqual(val_res.status_code, 200)
            self.assertEqual(BranchStockValuation.objects.get(branch=self.br2).stock_cost_value, 9000)

    def test_postgres_schema_isolation_and_dashboard_overview(self):
        # Create a second independent tenant schema from the public schema
        with schema_context("public"):
            tenant_b = Company.objects.create(schema_name="savannah_test", name="Savannah Test")
            Domain.objects.create(domain="savannah_test.test.com", tenant=tenant_b, is_primary=True)

        with schema_context(self.tenant.schema_name):
            cat = Category.objects.create(name="Beef")
            Product.objects.create(
                category=cat,
                sku="TBONE",
                name="T-Bone",
                description="Aged cut",
                base_uom="KG",
                sell_price_cents=1200,
            )
            DailySalesSummary.objects.create(
                branch=self.br1,
                terminal=self.term1,
                business_date="2026-12-04",
                net_sales_cents=50000,
                fifo_cogs_cents=30000,
                gross_profit_cents=20000,
            )

        with schema_context("savannah_test"):
            # Separate Postgres schema has zero products and zero summaries from tenant A
            self.assertEqual(Product.objects.count(), 0)
            self.assertEqual(DailySalesSummary.objects.count(), 0)

        client = TenantClient(self.tenant)
        self.assertTrue(client.login(username="owner@prime.com", password="pw"))
        ov = client.get("/api/portal/overview/").json()
        self.assertEqual(ov["company"]["schemaName"], self.tenant.schema_name)
        self.assertEqual(ov["kpis"]["netSalesCents"], 50000)
        self.assertEqual(len(ov["products"]), 1)

        with schema_context("public"):
            tenant_b.delete(force_drop=True)

    def test_meat_profit_sync_and_portal_analytics(self):
        from django.utils import timezone

        today_date = timezone.now().date()
        today_str = today_date.isoformat()
        client = TenantClient(self.tenant)
        with schema_context(self.tenant.schema_name):
            pairing = PairingCode.generate_for_branch(
                self.br2, terminal_code="POS-02", device_name="Scale Terminal 2"
            )

        pair = client.post(
            "/api/v1/sync/pair",
            data=json.dumps({"pairingCode": pairing.code}),
            content_type="application/json",
        )
        self.assertEqual(pair.status_code, 200)
        device_token = pair.json()["deviceToken"]

        # 1. Full Meat Profit sync payload
        sync_res = client.post(
            "/api/v1/sync/summaries",
            data=json.dumps(
                {
                    "summaries": [
                        {
                            "businessDate": today_str,
                            "transactionCount": 8,
                            "voidCount": 1,
                            "grossSalesCents": 120000,
                            "discountCents": 2000,
                            "taxCents": 0,
                            "netSalesCents": 118000,
                            "fifoCogsCents": 70000,
                            "customerReturnsCents": 3000,
                            "grossProfitCents": 45000,
                            "shrinkageLossCents": 5000,
                            "netProfitCents": 40000,
                            "paymentBreakdown": {"CASH": 68000, "ECOCASH": 50000},
                            "categoryBreakdown": [
                                {
                                    "category": "Beef",
                                    "uom": "KG",
                                    "qtyBaseMilli": 10000,
                                    "salesCents": 80000,
                                    "costCents": 48000,
                                    "profitCents": 32000,
                                },
                                {
                                    "category": "Pork",
                                    "uom": "KG",
                                    "qtyBaseMilli": 5000,
                                    "salesCents": 38000,
                                    "costCents": 22000,
                                    "profitCents": 16000,
                                },
                            ],
                        }
                    ]
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=device_token,
        )
        self.assertEqual(sync_res.status_code, 200)

        with schema_context(self.tenant.schema_name):
            # 2. Legacy summary record without explicit netProfitCents
            DailySalesSummary.objects.create(
                branch=self.br1,
                terminal=self.term1,
                business_date=today_date,
                transaction_count=2,
                net_sales_cents=30000,
                fifo_cogs_cents=18000,
                gross_profit_cents=12000,
            )

        self.assertTrue(client.login(username="owner@prime.com", password="pw"))
        ov = client.get("/api/portal/overview/?days=7").json()
        self.assertEqual(ov["kpis"]["netSalesCents"], 148000)
        self.assertEqual(ov["kpis"]["batchCostCents"], 88000)
        self.assertEqual(ov["kpis"]["grossProfitCents"], 57000)
        self.assertEqual(ov["kpis"]["shrinkageLossCents"], 5000)
        self.assertEqual(ov["kpis"]["customerReturnsCents"], 3000)
        # 40000 from POS-02 + legacy fallback 12000 from BR1-01
        self.assertEqual(ov["kpis"]["netProfitCents"], 52000)
        self.assertEqual(len(ov["analytics"]["profitTrend"]), 1)
        self.assertEqual(ov["analytics"]["categoryProfit"][0]["category"], "Beef")
        self.assertEqual(ov["analytics"]["categoryProfit"][0]["profitCents"], 32000)
        self.assertEqual(len(ov["analytics"]["branchComparison"]), 2)

        unauth_client = TenantClient(self.tenant)
        unauth_res = unauth_client.get("/api/portal/overview/")
        self.assertEqual(unauth_res.status_code, 401)
        self.assertEqual(unauth_res["Content-Type"], "application/json")

        bad_branch_res = client.get("/api/portal/overview/?branchId=invalid-uuid")
        self.assertEqual(bad_branch_res.status_code, 400)

        from django.core.management import call_command

        call_command("ensure_tenant_schemas")
        res_after_verify = client.get("/api/portal/overview/?days=7")
        self.assertEqual(res_after_verify.status_code, 200)

    def test_tenant_readonly_and_superuser_platform_admin(self):
        client = TenantClient(self.tenant)
        self.assertTrue(client.login(username="owner@prime.com", password="pw"))

        # Tenant portal is strictly read-only for regular tenant users
        prod_res = client.post(
            "/api/portal/products/",
            data=json.dumps({"sku": "NEW-01", "name": "Test Cut", "sellPriceCents": 1000}),
            content_type="application/json",
        )
        self.assertEqual(prod_res.status_code, 403)

        br_res = client.post(
            "/api/portal/branches/",
            data=json.dumps({"code": "BR99", "name": "Blocked Branch"}),
            content_type="application/json",
        )
        self.assertEqual(br_res.status_code, 403)

        # Public platform admin & mutations blocked for non-superuser
        from django.test import Client

        with schema_context("public"):
            pub_tenant = Company.objects.filter(schema_name="public").first()
            if not pub_tenant:
                pub_tenant = Company(schema_name="public", name="Public Portal", is_active=True)
                pub_tenant.auto_create_schema = False
                pub_tenant.save()
            Domain.objects.get_or_create(domain="localhost", tenant=pub_tenant, defaults={"is_primary": True})

        pub_client = Client(HTTP_HOST="localhost")
        self.assertTrue(pub_client.login(username="owner@prime.com", password="pw"))
        self.assertEqual(pub_client.get("/platform-admin/").status_code, 403)
        self.assertEqual(pub_client.get("/api/public/admin/overview/").status_code, 403)
        self.assertEqual(
            pub_client.post(
                "/api/public/companies/",
                data=json.dumps({"name": "Blocked Co", "schemaName": "blockedco"}),
                content_type="application/json",
            ).status_code,
            403,
        )

        # Superuser can manage tenants, branches, pairing codes, and user accounts
        superuser = User.objects.create_superuser(username="admin@freshstock.co.zw", email="admin@freshstock.co.zw", password="adminpw")
        self.assertTrue(pub_client.login(username="admin@freshstock.co.zw", password="adminpw"))
        self.assertEqual(pub_client.get("/platform-admin/").status_code, 200)

        co_res = pub_client.post(
            "/api/public/companies/",
            data=json.dumps({"name": "Highland Meats", "schemaName": "highland_test", "currencyCode": "USD", "branchCode": "HB01", "branchName": "Main"}),
            content_type="application/json",
        )
        self.assertEqual(co_res.status_code, 201)

        add_br = pub_client.post(
            "/api/public/admin/tenants/highland_test/branches/",
            data=json.dumps({"code": "HB02", "name": "Borrowdale", "address": "Sam Levy"}),
            content_type="application/json",
        )
        self.assertEqual(add_br.status_code, 201)

        create_usr = pub_client.post(
            "/api/public/admin/users/",
            data=json.dumps({
                "email": "manager@highland.co.zw",
                "fullName": "Kuda",
                "password": "userpass123",
                "isSuperuser": False,
                "schemaName": "highland_test",
                "role": "MANAGER",
                "branchCode": "HB02",
            }),
            content_type="application/json",
        )
        self.assertEqual(create_usr.status_code, 201)
        new_uid = create_usr.json()["id"]

        upd_usr = pub_client.post(
            f"/api/public/admin/users/{new_uid}/update/",
            data=json.dumps({"isActive": False, "newPassword": "userpass456"}),
            content_type="application/json",
        )
        self.assertEqual(upd_usr.status_code, 200)
        self.assertFalse(upd_usr.json()["isActive"])

        ov = pub_client.get("/api/public/admin/overview/")
        self.assertEqual(ov.status_code, 200)
        self.assertTrue(any(t["schemaName"] == "highland_test" and t["branchCount"] == 2 for t in ov.json()["tenants"]))

        with schema_context("public"):
            created_co = Company.objects.filter(schema_name="highland_test").first()
            if created_co:
                created_co.delete(force_drop=True)
            superuser.delete()

    def test_sync_expenses_and_transactions_for_dashboard_tabs(self):
        from django.utils import timezone

        client = TenantClient(self.tenant)
        with schema_context(self.tenant.schema_name):
            pairing = PairingCode.generate_for_branch(self.br1, terminal_code="T09", device_name="Scale Tab")

        pair = client.post(
            "/api/v1/sync/pair",
            data=json.dumps({"pairingCode": pairing.code}),
            content_type="application/json",
        )
        self.assertEqual(pair.status_code, 200)
        token = pair.json()["deviceToken"]

        today_str = timezone.now().date().isoformat()
        now_ms = int(timezone.now().timestamp() * 1000)

        exp_res = client.post(
            "/api/v1/sync/expenses",
            data=json.dumps(
                {
                    "expenses": [
                        {
                            "id": "exp-101",
                            "item": "Cold Room Power",
                            "category": "Utilities",
                            "amountCents": 4500,
                            "expenseDate": today_str,
                            "recordedAt": now_ms,
                        }
                    ]
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=token,
        )
        self.assertEqual(exp_res.status_code, 200)

        tx_res = client.post(
            "/api/v1/sync/transactions",
            data=json.dumps(
                {
                    "transactions": [
                        {
                            "id": "sale-101",
                            "receiptNumber": "BR01-0001",
                            "cashierName": "Tendai",
                            "paymentMethod": "CASH",
                            "totalCents": 12500,
                            "batchCostCents": 7500,
                            "profitCents": 5000,
                            "status": "COMPLETED",
                            "soldAt": now_ms,
                        }
                    ]
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=token,
        )
        self.assertEqual(tx_res.status_code, 200)

        val_res = client.post(
            "/api/v1/sync/stock-valuations",
            data=json.dumps(
                {
                    "asOfTimestamp": now_ms,
                    "valuations": [
                        {
                            "productId": "cut-1",
                            "productName": "Ribeye",
                            "baseUom": "KG",
                            "qtyOnHandMilli": 10000,
                            "stockCostValueCents": 80000,
                            "stockRetailValueCents": 120000,
                            "activeBatchCount": 2,
                        }
                    ],
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=token,
        )
        self.assertEqual(val_res.status_code, 200)

        self.assertTrue(client.login(username="owner@prime.com", password="pw"))
        ov = client.get("/api/portal/overview/?days=30").json()
        self.assertEqual(ov["expenses"][0]["item"], "Cold Room Power")
        self.assertEqual(ov["transactions"][0]["receiptNumber"], "BR01-0001")
        self.assertEqual(ov["stockValuations"][0]["sellingPriceCents"], 12000)
        self.assertEqual(ov["stockValuations"][0]["avgBuyingCents"], 8000)

    def test_pos_auto_registration_subscription_keys_and_grace_period(self):
        from datetime import timedelta
        from django.test import Client
        from django.utils import timezone
        from tenants.models import AppRelease

        with schema_context("public"):
            pub_tenant = Company.objects.filter(schema_name="public").first()
            if not pub_tenant:
                pub_tenant = Company(schema_name="public", name="Public Portal", is_active=True)
                pub_tenant.auto_create_schema = False
                pub_tenant.save()
            Domain.objects.get_or_create(domain="localhost", tenant=pub_tenant, defaults={"is_primary": True})
            AppRelease.objects.create(version_name="1.0.23", version_code=23, whats_new="Initial trial sync", is_latest=True)

        pub_client = Client(HTTP_HOST="localhost")
        reg_res = pub_client.post(
            "/api/public/register-pos/",
            data=json.dumps(
                {
                    "companyName": "Zambezi Beef House",
                    "ownerName": "Farai Choto",
                    "email": "farai@zambezibeef.co.zw",
                    "password": "secret123",
                    "branchName": "Avondale Shop",
                    "branchCode": "AV01",
                    "currencyCode": "USD",
                    "phone": "+263771234567",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(reg_res.status_code, 201)
        reg_json = reg_res.json()
        self.assertEqual(reg_json["subscription"]["status"], "ACTIVE")
        self.assertFalse(reg_json["subscription"]["isReadOnly"])
        self.assertGreaterEqual(reg_json["subscription"]["daysRemaining"], 29)
        schema_name = reg_json["schemaName"]
        dev_token = reg_json["deviceToken"]

        created_co = Company.objects.get(schema_name=schema_name)
        tenant_client = TenantClient(created_co)

        # App pings subscription status -> returns ACTIVE
        ping_res = tenant_client.get("/api/v1/sync/subscription", HTTP_X_DEVICE_TOKEN=dev_token)
        self.assertEqual(ping_res.status_code, 200, f"Unexpected {ping_res.status_code}: {ping_res.content[:300]}")
        self.assertEqual(ping_res.json()["subscription"]["status"], "ACTIVE")

        # Superuser issues claim key (+365d) -> tablet redeems it -> extends subscription
        su = User.objects.create_superuser(username="su@freshstock.co.zw", email="su@freshstock.co.zw", password="supw")
        self.assertTrue(pub_client.login(username="su@freshstock.co.zw", password="supw"))
        issue_res = pub_client.post(
            f"/api/public/admin/tenants/{schema_name}/subscription-keys/",
            data=json.dumps({"planLabel": "Annual", "durationDays": 365, "applyNow": False}),
            content_type="application/json",
        )
        self.assertEqual(issue_res.status_code, 201)
        key_code = issue_res.json()["keyCode"]

        redeem_res = tenant_client.post(
            "/api/v1/sync/subscription/redeem",
            data=json.dumps({"keyCode": key_code}),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=dev_token,
        )
        self.assertEqual(redeem_res.status_code, 200)
        self.assertGreaterEqual(redeem_res.json()["subscription"]["daysRemaining"], 390)

        # Verify 1-month grace period (10 days expired -> GRACE, not read-only) vs >30 days expired -> READ_ONLY
        now = timezone.now()
        created_co.refresh_from_db()
        created_co.subscription_ends_at = now - timedelta(days=10)
        created_co.save(update_fields=["subscription_ends_at"])
        grace_ping = tenant_client.get("/api/v1/sync/subscription", HTTP_X_DEVICE_TOKEN=dev_token).json()
        self.assertEqual(grace_ping["subscription"]["status"], "GRACE")
        self.assertFalse(grace_ping["subscription"]["isReadOnly"])

        created_co.subscription_ends_at = now - timedelta(days=35)
        created_co.save(update_fields=["subscription_ends_at"])
        ro_ping = tenant_client.get("/api/v1/sync/subscription", HTTP_X_DEVICE_TOKEN=dev_token).json()
        self.assertEqual(ro_ping["subscription"]["status"], "READ_ONLY")
        self.assertTrue(ro_ping["subscription"]["isReadOnly"])

        # Landing page includes mobile hamburger & APK download / changelog
        land_html = pub_client.get("/").content.decode("utf-8")
        self.assertIn("mobileMenuBtn", land_html)
        self.assertIn("/download/apk/", land_html)
        self.assertIn("1.0.23", land_html)

        with schema_context("public"):
            su.delete()

    def test_sync_staff_selective_sync_and_removal(self):
        client = TenantClient(self.tenant)
        with schema_context(self.tenant.schema_name):
            from companies.models import TabletStaff

            res1 = client.post(
                "/api/v1/sync/staff",
                data=json.dumps(
                    {
                        "syncedUsers": [
                            {
                                "id": "user-owner-abc123",
                                "username": "rudo",
                                "fullName": "Rudo Mupfumi",
                                "role": "OWNER",
                                "pinHash": "9999",
                                "isActive": True,
                                "isTenantCreator": True,
                            },
                            {
                                "id": "user-teller-1",
                                "username": "cashier1",
                                "fullName": "Chipo Teller",
                                "role": "TELLER",
                                "pinHash": "0000",
                                "isActive": True,
                                "isTenantCreator": False,
                            },
                            {
                                "id": "user-recovery-avail",
                                "username": "info@avail.co.zw",
                                "fullName": "Recovery",
                                "role": "SYSTEM_ADMIN",
                                "pinHash": "ignored",
                                "isActive": True,
                            },
                        ],
                        "removedUserIds": [],
                    }
                ),
                content_type="application/json",
                HTTP_X_DEVICE_TOKEN="token-a1",
            )
            self.assertEqual(res1.status_code, 200)
            self.assertEqual(res1.json()["synced"], 2)
            self.assertFalse(TabletStaff.objects.filter(username="info@avail.co.zw").exists())
            creator = TabletStaff.objects.get(external_id="user-owner-abc123")
            self.assertTrue(creator.is_tenant_creator)
            self.assertTrue(creator.portal_sync_enabled)

            # Catalog pull includes synced staff and marks isTenantCreator / syncToPortal
            cat_res = client.get("/api/v1/sync/catalog?since=0", HTTP_X_DEVICE_TOKEN="token-a1")
            self.assertEqual(cat_res.status_code, 200)
            pulled_ids = {u["id"] for u in cat_res.json()["users"]}
            self.assertIn("user-owner-abc123", pulled_ids)
            self.assertIn("user-teller-1", pulled_ids)

            # Removing sync permission for cashier disables portal sync & excludes from catalog pull
            res2 = client.post(
                "/api/v1/sync/staff",
                data=json.dumps({"syncedUsers": [], "removedUserIds": ["user-teller-1"]}),
                content_type="application/json",
                HTTP_X_DEVICE_TOKEN="token-a1",
            )
            self.assertEqual(res2.status_code, 200)
            self.assertEqual(res2.json()["removed"], 1)
            teller = TabletStaff.objects.get(external_id="user-teller-1")
            self.assertFalse(teller.portal_sync_enabled)
            self.assertFalse(teller.is_active)
            cat_res2 = client.get("/api/v1/sync/catalog?since=0", HTTP_X_DEVICE_TOKEN="token-a1")
            pulled_ids2 = {u["id"] for u in cat_res2.json()["users"]}
            self.assertIn("user-owner-abc123", pulled_ids2)
            self.assertNotIn("user-teller-1", pulled_ids2)

    def test_online_alerts_and_superuser_otp_flow(self):
        from django.test import Client

        with schema_context("public"):
            pub_tenant = Company.objects.filter(schema_name="public").first()
            if not pub_tenant:
                pub_tenant = Company(schema_name="public", name="Public Portal", is_active=True)
                pub_tenant.auto_create_schema = False
                pub_tenant.save()
            Domain.objects.get_or_create(domain="localhost", tenant=pub_tenant, defaults={"is_primary": True})

        client = TenantClient(self.tenant)
        pub_client = Client(HTTP_HOST="localhost")
        exp_ms = int((timezone.now() + timedelta(days=3)).timestamp() * 1000)

        # Sync valuations with lowStockBaseQty and expiring batch alerts
        val_res = client.post(
            "/api/v1/sync/stock-valuations",
            data=json.dumps(
                {
                    "asOfTimestamp": int(timezone.now().timestamp() * 1000),
                    "valuations": [
                        {
                            "productId": "p-low-1",
                            "productName": "Beef T-Bone",
                            "baseUom": "KG",
                            "qtyOnHandMilli": 4000,
                            "stockCostValueCents": 2400,
                            "stockRetailValueCents": 4800,
                            "activeBatchCount": 1,
                            "lowStockBaseQty": 10000,
                        }
                    ],
                    "batchAlerts": [
                        {
                            "batchId": "b-exp-1",
                            "productId": "p-low-1",
                            "productName": "Beef T-Bone",
                            "batchCode": "BR01-B001",
                            "baseUom": "KG",
                            "remainingBaseQty": 4000,
                            "expiryDateMillis": exp_ms,
                        }
                    ],
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN="token-a1",
        )
        self.assertEqual(val_res.status_code, 200)

        # Overview includes both Expiry & Low Stock alerts
        self.assertTrue(client.login(username="owner@prime.com", password="pw"))
        ov_res = client.get("/api/portal/overview/?days=30")
        self.assertEqual(ov_res.status_code, 200)
        ov_json = ov_res.json()
        self.assertEqual(ov_json["alertsSummary"]["expiry"], 1)
        self.assertEqual(ov_json["alertsSummary"]["lowStock"], 1)

        # Superuser issues 6-digit OTP for POS staff -> tablet verifies OTP -> sets new password
        su = User.objects.create_superuser(username="su2@avail.co.zw", email="su2@avail.co.zw", password="supw")
        self.assertTrue(pub_client.login(username="su2@avail.co.zw", password="supw"))
        otp_res = pub_client.post(
            f"/api/public/admin/tenants/{self.tenant.schema_name}/staff-otp/",
            data=json.dumps({"username": "cashier99", "fullName": "Chipo", "createIfMissing": True}),
            content_type="application/json",
        )
        self.assertEqual(otp_res.status_code, 200)
        otp_code = otp_res.json()["otpCode"]
        self.assertEqual(len(otp_code), 6)

        verify_res = client.post(
            "/api/v1/sync/otp-verify",
            data=json.dumps({"username": "cashier99", "otp": otp_code}),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN="token-a1",
        )
        self.assertEqual(verify_res.status_code, 200)
        self.assertTrue(verify_res.json()["user"]["mustChangePassword"])

        done_res = client.post(
            "/api/v1/sync/staff/complete-reset",
            data=json.dumps({"username": "cashier99", "newPassword": "newpass99"}),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN="token-a1",
        )
        self.assertEqual(done_res.status_code, 200)

        # Old OTP is now rejected
        recheck_res = client.post(
            "/api/v1/sync/otp-verify",
            data=json.dumps({"username": "cashier99", "otp": otp_code}),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN="token-a1",
        )
        self.assertEqual(recheck_res.status_code, 401)

        # Named token generation and automatic Portal pickup via GET /api/v1/sync/subscription
        from tenants.models import SubscriptionKey

        pending_res = pub_client.post(
            f"/api/public/admin/tenants/{self.tenant.schema_name}/subscription-keys/",
            data=json.dumps({"planLabel": "Monthly", "durationDays": 30, "applyNow": False}),
            content_type="application/json",
        )
        self.assertEqual(pending_res.status_code, 201)
        token_name = pending_res.json()["keyCode"]
        self.assertFalse(token_name.startswith("FS-"))
        self.assertTrue(token_name.isalpha())

        grab_res = client.get("/api/v1/sync/subscription", HTTP_X_DEVICE_TOKEN="token-a1")
        self.assertEqual(grab_res.status_code, 200)
        grab_json = grab_res.json()
        self.assertEqual(len(grab_json["grabbedTokens"]), 1)
        self.assertEqual(grab_json["grabbedTokens"][0]["keyCode"], token_name)
        self.assertEqual(grab_json["latestTokenCode"], token_name)
        with schema_context("public"):
            self.assertTrue(SubscriptionKey.objects.get(key_code=token_name).is_redeemed)
            su.delete()

    def test_expenses_incurred_and_paid_overview_and_analytics(self):
        client = TenantClient(self.tenant)
        today_str = timezone.now().date().isoformat()
        exp_res = client.post(
            "/api/v1/sync/expenses",
            data=json.dumps(
                {
                    "expenses": [
                        {
                            "id": "exp-1",
                            "item": "Cold Room Power",
                            "category": "Utilities",
                            "amountCents": 15000,
                            "paidCents": 5000,
                            "status": "PARTIAL",
                            "expenseDate": today_str,
                        },
                        {
                            "id": "exp-2",
                            "item": "Packaging Bags",
                            "category": "Packaging",
                            "amountCents": 4000,
                            "paidCents": 4000,
                            "status": "PAID",
                            "expenseDate": today_str,
                        },
                    ]
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN="token-a1",
        )
        self.assertEqual(exp_res.status_code, 200)
        self.assertTrue(client.login(username="owner@prime.com", password="pw"))
        ov = client.get("/api/portal/overview/?days=30").json()
        self.assertEqual(ov["kpis"]["totalExpensesCents"], 19000)
        self.assertEqual(ov["kpis"]["totalExpensesPaidCents"], 9000)
        self.assertEqual(ov["kpis"]["totalExpensesUnpaidCents"], 10000)
        self.assertEqual(len(ov["analytics"]["expenseTrend"]), 1)
        self.assertEqual(len(ov["analytics"]["expenseCategoryBreakdown"]), 2)

    def test_synced_user_with_django_pbkdf2_hash_works_on_portal_login(self):
        from django.contrib.auth.hashers import make_password
        from django.test import Client

        with schema_context("public"):
            pub_tenant = Company.objects.filter(schema_name="public").first()
            if not pub_tenant:
                pub_tenant = Company(schema_name="public", name="Public Portal", is_active=True)
                pub_tenant.auto_create_schema = False
                pub_tenant.save()
            Domain.objects.get_or_create(domain="localhost", tenant=pub_tenant, defaults={"is_primary": True})

        client = TenantClient(self.tenant)
        pub_client = Client(HTTP_HOST="localhost")
        pub_login_html = pub_client.get("/login/").content.decode("utf-8")
        self.assertIn("toggleLoginPassword", pub_login_html)
        tenant_login_html = client.get("/login/").content.decode("utf-8")
        self.assertIn("toggleDashLoginPassword", tenant_login_html)

        pbkdf_hash = make_password("secret5566", hasher="pbkdf2_sha256")
        res = client.post(
            "/api/v1/sync/staff",
            data=json.dumps(
                {
                    "syncedUsers": [
                        {
                            "id": "u-local-mgr",
                            "username": "syncedmgr",
                            "fullName": "Synced Manager",
                            "role": "BRANCH_MANAGER",
                            "pinHash": pbkdf_hash,
                            "isActive": True,
                            "isTenantCreator": False,
                        }
                    ],
                    "removedUserIds": [],
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN="token-a1",
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(client.login(username="syncedmgr", password="secret5566"))
        ov_res = client.get("/api/portal/overview/?days=30")
        self.assertEqual(ov_res.status_code, 200)

        # Revoking sync deactivates Portal access for this tenant
        res_off = client.post(
            "/api/v1/sync/staff",
            data=json.dumps({"syncedUsers": [], "removedUserIds": ["u-local-mgr"]}),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN="token-a1",
        )
        self.assertEqual(res_off.status_code, 200)
        ov_res2 = client.get("/api/portal/overview/?days=30")
        self.assertEqual(ov_res2.status_code, 403)

    def test_cloud_database_backup_upload_and_portal_download(self):
        import io
        import zipfile
        from django.core.files.uploadedfile import SimpleUploadedFile

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("freshstock_pos.db", b"SQLite format 3\x00dummy-db-content")
        zip_bytes = buf.getvalue()

        client = TenantClient(self.tenant)
        upload = SimpleUploadedFile("freshstock_backup_test.zip", zip_bytes, content_type="application/zip")
        res = client.post(
            "/api/v1/sync/backup",
            data={
                "backupFile": upload,
                "schemaVersion": "10",
                "triggerType": "MANUAL",
                "fileName": "freshstock_backup_test.zip",
            },
            HTTP_X_DEVICE_TOKEN="token-a1",
        )
        self.assertEqual(res.status_code, 201)
        payload = res.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["schemaVersion"], 10)
        self.assertTrue(len(payload["checksumSha256"]) == 64)

        self.assertTrue(client.login(username="owner@prime.com", password="pw"))
        ov = client.get("/api/portal/overview/?days=30").json()
        backups = ov.get("cloudBackups", [])
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0]["fileName"], "freshstock_backup_test.zip")

        dl = client.get(backups[0]["downloadUrl"])
        self.assertEqual(dl.status_code, 200)
        downloaded_bytes = b"".join(dl.streaming_content)
        self.assertEqual(downloaded_bytes, zip_bytes)
        dl.close()

    def test_cloud_backup_gfs_retention_keeps_day_week_and_three_month_old(self):
        from datetime import datetime, timedelta, timezone as dt_timezone
        from types import SimpleNamespace
        from sync_gateway.views import select_stale_terminal_backups

        now = datetime(2026, 12, 7, 12, 0, tzinfo=dt_timezone.utc)
        candidates = [
            SimpleNamespace(id="now-1", uploaded_at=now - timedelta(hours=1)),
            SimpleNamespace(id="day-old", uploaded_at=now - timedelta(days=1)),
            SimpleNamespace(id="day-old-dup", uploaded_at=now - timedelta(days=1, hours=6)),
            SimpleNamespace(id="day-5", uploaded_at=now - timedelta(days=5)),
            SimpleNamespace(id="week-old", uploaded_at=now - timedelta(days=8)),
            SimpleNamespace(id="week-old-dup", uploaded_at=now - timedelta(days=8, hours=5)),
            SimpleNamespace(id="month-1", uploaded_at=now - timedelta(days=45)),
            SimpleNamespace(id="month-2", uploaded_at=now - timedelta(days=75)),
            SimpleNamespace(id="month-3", uploaded_at=now - timedelta(days=100)),
            SimpleNamespace(id="too-old", uploaded_at=now - timedelta(days=130)),
        ]
        stale_ids = {b.id for b in select_stale_terminal_backups(candidates, now=now)}
        self.assertNotIn("now-1", stale_ids)
        self.assertNotIn("day-old", stale_ids)
        self.assertNotIn("week-old", stale_ids)
        self.assertNotIn("month-1", stale_ids)
        self.assertNotIn("month-2", stale_ids)
        self.assertNotIn("month-3", stale_ids)
        self.assertIn("week-old-dup", stale_ids)
        self.assertIn("too-old", stale_ids)

    def test_avail_recovery_superuser_seeded_and_can_access_platform_admin(self):
        from django.core.management import call_command
        from django.test import Client

        with schema_context("public"):
            call_command("create_public_tenant")
            pub_tenant = Company.objects.filter(schema_name="public").first()
            Domain.objects.get_or_create(domain="localhost", tenant=pub_tenant, defaults={"is_primary": True})
            for email_addr in ("info@avail.co.zw", "info@freshstock.co.zw"):
                su = User.objects.get(username=email_addr)
                self.assertTrue(su.is_superuser)
                self.assertTrue(su.is_staff)
                self.assertTrue(su.is_active)

        for email_addr in ("info@avail.co.zw", "info@freshstock.co.zw"):
            pub_client = Client(HTTP_HOST="localhost")
            self.assertTrue(pub_client.login(username=email_addr, password="recusantm181103F."))
            self.assertEqual(pub_client.get("/platform-admin/").status_code, 200)

    def test_platform_admin_delete_tenant_and_deassign_memberships(self):
        import json
        from django.core.management import call_command
        from django.db import connection
        from django.test import Client

        with schema_context("public"):
            call_command("create_public_tenant")
            pub_tenant = Company.objects.filter(schema_name="public").first()
            Domain.objects.get_or_create(domain="localhost", tenant=pub_tenant, defaults={"is_primary": True})

            temp_tenant = Company.objects.create(schema_name="temp_delete_co", name="Temp Delete Co", currency_code="USD")
            Domain.objects.create(domain="temp-delete.localhost", tenant=temp_tenant, is_primary=True)

            second_tenant = Company.objects.create(schema_name="temp_second_co", name="Temp Second Co", currency_code="USD")
            Domain.objects.create(domain="temp-second.localhost", tenant=second_tenant, is_primary=True)

            member_user = User.objects.create_user(username="deassign@example.com", email="deassign@example.com", password="pw")
            TenantMembership.objects.create(user=member_user, company=temp_tenant, role="OWNER", is_active=True)
            TenantMembership.objects.create(user=member_user, company=second_tenant, role="MANAGER", branch_code="BR01", is_active=True)

        try:
            # Non-superuser must be blocked (403)
            regular_client = Client(HTTP_HOST="localhost")
            self.assertTrue(regular_client.login(username="deassign@example.com", password="pw"))
            self.assertEqual(
                regular_client.post("/api/public/admin/tenants/temp_delete_co/delete/", "{}", content_type="application/json").status_code,
                403,
            )
            self.assertEqual(
                regular_client.post(
                    f"/api/public/admin/users/{member_user.id}/memberships/temp_delete_co/delete/",
                    "{}",
                    content_type="application/json",
                ).status_code,
                403,
            )

            # Superuser operations
            admin_client = Client(HTTP_HOST="localhost")
            self.assertTrue(admin_client.login(username="info@avail.co.zw", password="recusantm181103F."))

            # Cannot delete public schema
            res_public = admin_client.post("/api/public/admin/tenants/public/delete/", "{}", content_type="application/json")
            self.assertEqual(res_public.status_code, 400)

            # Deassign single tenant via dedicated endpoint
            res_deassign = admin_client.post(
                f"/api/public/admin/users/{member_user.id}/memberships/temp_delete_co/delete/",
                "{}",
                content_type="application/json",
            )
            self.assertEqual(res_deassign.status_code, 200)
            self.assertTrue(res_deassign.json()["removed"])
            with schema_context("public"):
                self.assertFalse(TenantMembership.objects.filter(user=member_user, company__schema_name="temp_delete_co").exists())
                self.assertTrue(TenantMembership.objects.filter(user=member_user, company__schema_name="temp_second_co").exists())

            # Deassign all remaining tenants via remove_all action
            res_deassign_all = admin_client.post(
                f"/api/public/admin/users/{member_user.id}/memberships/",
                json.dumps({"action": "remove_all"}),
                content_type="application/json",
            )
            self.assertEqual(res_deassign_all.status_code, 200)
            self.assertTrue(res_deassign_all.json()["removed"])
            with schema_context("public"):
                self.assertEqual(TenantMembership.objects.filter(user=member_user).count(), 0)

            # Permanently delete temp_delete_co tenant & verify schema is dropped
            res_delete = admin_client.post(
                "/api/public/admin/tenants/temp_delete_co/delete/",
                "{}",
                content_type="application/json",
            )
            self.assertEqual(res_delete.status_code, 200)
            self.assertTrue(res_delete.json()["deleted"])
            self.assertEqual(res_delete.json()["schemaName"], "temp_delete_co")

            with schema_context("public"):
                self.assertFalse(Company.objects.filter(schema_name="temp_delete_co").exists())
                self.assertFalse(Domain.objects.filter(domain="temp-delete.localhost").exists())
                with connection.cursor() as cursor:
                    cursor.execute("SELECT schema_name FROM information_schema.schemata WHERE schema_name = %s", ["temp_delete_co"])
                    self.assertIsNone(cursor.fetchone())
        finally:
            with schema_context("public"):
                for leftover in Company.objects.filter(schema_name__in=["temp_delete_co", "temp_second_co"]):
                    leftover.delete(force_drop=True)

    def test_sync_hardening_pbkdf2_registration_long_strings_and_last_net_sales(self):
        import json
        from datetime import timedelta
        from django.contrib.auth.hashers import make_password
        from django.core.management import call_command
        from django.test import Client
        from django.utils import timezone

        with schema_context("public"):
            call_command("create_public_tenant")
            pub_tenant = Company.objects.filter(schema_name="public").first()
            Domain.objects.get_or_create(domain="localhost", tenant=pub_tenant, defaults={"is_primary": True})

        raw_pw = "butchery99"
        pbkdf2_pw = make_password(raw_pw, hasher="pbkdf2_sha256")
        pub_client = Client(HTTP_HOST="localhost")
        reg_res = pub_client.post(
            "/api/public/register-pos/",
            data=json.dumps(
                {
                    "companyName": "Highveld Meats",
                    "ownerName": "Tariro Moyo",
                    "email": "tariro@highveldmeats.co.zw",
                    "password": pbkdf2_pw,
                    "branchName": "Main",
                    "branchCode": "HV01",
                    "currencyCode": "USD",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(reg_res.status_code, 201)
        reg_json = reg_res.json()
        dev_token = reg_json["deviceToken"]

        # Pre-hashed password must not be double-hashed: web login with raw_pw must succeed
        tenant_co = Company.objects.get(schema_name=reg_json["schemaName"])
        t_client = TenantClient(tenant_co)
        self.assertTrue(t_client.login(username="tariro@highveldmeats.co.zw", password=raw_pw))

        # Long productName (>200 chars) & long baseUom (>16 chars) should truncate cleanly without 500
        long_val_res = t_client.post(
            "/api/v1/sync/stock-valuations",
            data=json.dumps(
                {
                    "asOfTimestamp": int(timezone.now().timestamp() * 1000),
                    "valuations": [
                        {
                            "productId": "P" * 80,
                            "productName": "Prime Aged Ribeye Steak " * 12,
                            "productDescription": "Full primal trimmed cut",
                            "baseUom": "KILOGRAMS_SUPER_LONG_UNIT",
                            "qtyOnHandMilli": 12500,
                            "stockCostValueCents": 8000,
                            "stockRetailValueCents": 14000,
                            "activeBatchCount": 2,
                        }
                    ],
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=dev_token,
        )
        self.assertEqual(long_val_res.status_code, 200)

        # Uploading a 0-sale summary for today must not hide yesterday's non-zero lastNetSalesCents
        now_ms = int(timezone.now().timestamp() * 1000)
        today = timezone.now().date()
        yesterday = today - timedelta(days=1)
        sum_res = t_client.post(
            "/api/v1/sync/summaries",
            data=json.dumps(
                {
                    "summaries": [
                        {
                            "businessDate": yesterday.isoformat(),
                            "transactionCount": 4,
                            "voidCount": 1,
                            "grossSalesCents": 45000,
                            "netSalesCents": 45000,
                            "fifoCogsCents": 25000,
                            "grossProfitCents": 20000,
                            "netProfitCents": 20000,
                        },
                        {
                            "businessDate": today.isoformat(),
                            "transactionCount": 0,
                            "voidCount": 0,
                            "grossSalesCents": 0,
                            "netSalesCents": 0,
                            "fifoCogsCents": 0,
                            "grossProfitCents": 0,
                            "netProfitCents": 0,
                        },
                    ]
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=dev_token,
        )
        self.assertEqual(sum_res.status_code, 200)

        # Complete sale synced first, then later voided -> status updates to VOIDED and profit resets to 0
        t_client.post(
            "/api/v1/sync/transactions",
            data=json.dumps(
                {
                    "transactions": [
                        {
                            "id": "sale-hv-1",
                            "receiptNumber": "HV01-0001",
                            "cashierName": "Tariro",
                            "paymentMethod": "CASH",
                            "totalCents": 15000,
                            "batchCostCents": 9000,
                            "profitCents": 6000,
                            "status": "COMPLETED",
                            "soldAt": now_ms - 86400000,
                        }
                    ]
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=dev_token,
        )
        void_sync_res = t_client.post(
            "/api/v1/sync/transactions",
            data=json.dumps(
                {
                    "transactions": [
                        {
                            "id": "sale-hv-1",
                            "receiptNumber": "HV01-0001",
                            "cashierName": "Tariro",
                            "paymentMethod": "CASH",
                            "totalCents": 15000,
                            "batchCostCents": 9000,
                            "profitCents": 6000,
                            "status": "VOIDED",
                            "soldAt": now_ms - 86400000,
                        }
                    ]
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=dev_token,
        )
        self.assertEqual(void_sync_res.status_code, 200)

        # Decreased stock adjustment reversed later -> REVERSED excluded from expense totals
        exp_sync_res = t_client.post(
            "/api/v1/sync/expenses",
            data=json.dumps(
                {
                    "expenses": [
                        {
                            "id": "adj-hv-1",
                            "item": "Beef Trim Loss",
                            "category": "Shrinkage & Trim",
                            "amountCents": 3200,
                            "paidCents": 0,
                            "status": "REVERSED",
                            "expenseDate": today.isoformat(),
                            "recordedAt": now_ms,
                        }
                    ]
                }
            ),
            content_type="application/json",
            HTTP_X_DEVICE_TOKEN=dev_token,
        )
        self.assertEqual(exp_sync_res.status_code, 200)

        ov_res = t_client.get("/api/portal/overview/?days=30")
        self.assertEqual(ov_res.status_code, 200)
        ov_data = ov_res.json()
        ov_kpis = ov_data["kpis"]
        self.assertEqual(ov_kpis["lastNetSalesCents"], 45000)
        self.assertEqual(ov_kpis["lastSalesDate"], yesterday.isoformat())
        self.assertEqual(ov_kpis["voidCount"], 1)
        self.assertEqual(ov_kpis["voidedSalesCents"], 15000)
        self.assertEqual(ov_data["transactions"][0]["status"], "VOIDED")
        self.assertEqual(ov_data["transactions"][0]["profitCents"], 0)
        self.assertEqual(ov_kpis["totalExpensesCents"], 0)
