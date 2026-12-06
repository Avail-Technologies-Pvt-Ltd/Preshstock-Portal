import secrets
from datetime import date, datetime, timezone as dt_timezone
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django_tenants.utils import schema_context
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from catalog.models import Category, Product
from companies.models import PairingCode, TabletStaff, Terminal, hash_token
from tenants.models import Company, SubscriptionKey
from .authentication import TerminalTokenAuthentication
from .models import BranchStockValuation, DailySalesSummary, ShiftSummary, SyncedExpense, SyncedSaleTransaction


class PairTerminalView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        code_str = str(request.data.get("pairingCode", "")).strip().upper()
        if not code_str:
            return Response({"error": "pairingCode is required"}, status=status.HTTP_400_BAD_REQUEST)

        tenant = getattr(request, "tenant", None)
        with transaction.atomic():
            pairing = (
                PairingCode.objects.select_related("branch")
                .select_for_update()
                .filter(code=code_str, used_at__isnull=True)
                .first()
            )
            if not pairing or pairing.expires_at < timezone.now():
                return Response({"error": "Invalid or expired pairing code"}, status=status.HTTP_400_BAD_REQUEST)

            raw_token = secrets.token_urlsafe(32)
            terminal, _ = Terminal.objects.update_or_create(
                branch=pairing.branch,
                code=pairing.terminal_code,
                defaults={
                    "device_name": pairing.device_name,
                    "api_token_hash": hash_token(raw_token),
                    "last_seen_at": timezone.now(),
                },
            )
            pairing.used_at = timezone.now()
            pairing.save(update_fields=["used_at"])

        return Response(
            {
                "companyId": str(tenant.id) if tenant else "",
                "companyName": tenant.name if tenant else "",
                "schemaName": tenant.schema_name if tenant else "",
                "currencyCode": tenant.currency_code if tenant else "USD",
                "branchId": str(pairing.branch_id),
                "branchCode": pairing.branch.code,
                "branchName": pairing.branch.name,
                "terminalId": str(terminal.id),
                "terminalCode": terminal.code,
                "deviceToken": raw_token,
                "subscription": tenant.subscription_snapshot() if tenant else None,
            }
        )


class SyncSummariesView(APIView):
    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        terminal: Terminal = request.auth
        tenant = getattr(request, "tenant", None)
        summaries = request.data.get("summaries", [])
        shifts = request.data.get("shifts", [])

        with transaction.atomic():
            for item in summaries:
                b_date = parse_date(str(item.get("businessDate", "")))
                if not b_date:
                    return Response(
                        {"error": "Each summary requires businessDate (YYYY-MM-DD)"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                net_sales = int(item.get("netSalesCents", 0))
                batch_cost = int(item.get("fifoCogsCents", 0))
                customer_returns = int(item.get("customerReturnsCents", 0))
                shrinkage_loss = int(item.get("shrinkageLossCents", 0))
                gross_profit = int(item.get("grossProfitCents", (net_sales - customer_returns) - batch_cost))
                net_profit = int(item.get("netProfitCents", gross_profit - shrinkage_loss))

                DailySalesSummary.objects.update_or_create(
                    branch=terminal.branch,
                    terminal=terminal,
                    business_date=b_date,
                    defaults={
                        "transaction_count": int(item.get("transactionCount", 0)),
                        "void_count": int(item.get("voidCount", 0)),
                        "gross_sales_cents": int(item.get("grossSalesCents", 0)),
                        "discount_cents": int(item.get("discountCents", 0)),
                        "tax_cents": int(item.get("taxCents", 0)),
                        "net_sales_cents": net_sales,
                        "fifo_cogs_cents": batch_cost,
                        "gross_profit_cents": gross_profit,
                        "shrinkage_loss_cents": shrinkage_loss,
                        "customer_returns_cents": customer_returns,
                        "net_profit_cents": net_profit,
                        "payment_breakdown": item.get("paymentBreakdown", {}),
                        "category_breakdown": item.get("categoryBreakdown", []),
                    },
                )

            for sh in shifts:
                opened = parse_datetime(str(sh.get("openedAt", ""))) or timezone.now()
                closed = parse_datetime(str(sh.get("closedAt", ""))) if sh.get("closedAt") else None
                ShiftSummary.objects.update_or_create(
                    branch=terminal.branch,
                    terminal=terminal,
                    shift_id=str(sh["shiftId"]),
                    defaults={
                        "cashier_name": str(sh.get("cashierName", "")),
                        "opening_float_cents": int(sh.get("openingFloatCents", 0)),
                        "expected_cash_cents": int(sh.get("expectedCashCents", 0)),
                        "counted_cash_cents": int(sh.get("countedCashCents", 0)),
                        "opened_at": opened,
                        "closed_at": closed,
                    },
                )

        return Response(
            {
                "acked": len(summaries),
                "ackedShifts": len(shifts),
                "schemaName": tenant.schema_name if tenant else "",
                "branchId": str(terminal.branch_id),
            }
        )


class SyncStockValuationsView(APIView):
    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        terminal: Terminal = request.auth
        tenant = getattr(request, "tenant", None)
        valuations = request.data.get("valuations", [])
        raw_ts = request.data.get("asOfTimestamp")
        if isinstance(raw_ts, (int, float)):
            as_of = datetime.fromtimestamp(float(raw_ts) / 1000.0, tz=dt_timezone.utc)
        elif isinstance(raw_ts, str):
            as_of = parse_datetime(raw_ts) or timezone.now()
        else:
            as_of = timezone.now()

        with transaction.atomic():
            for v in valuations:
                BranchStockValuation.objects.update_or_create(
                    branch=terminal.branch,
                    product_id=str(v["productId"]),
                    defaults={
                        "product_name": str(v.get("productName", "")),
                        "product_description": str(v.get("productDescription", "")),
                        "base_uom": str(v.get("baseUom", "KG")),
                        "qty_on_hand_milli": int(v.get("qtyOnHandMilli", 0)),
                        "stock_cost_value": int(v.get("stockCostValueCents", 0)),
                        "stock_retail_value": int(v.get("stockRetailValueCents", 0)),
                        "active_batch_count": int(v.get("activeBatchCount", 0)),
                        "as_of_timestamp": as_of,
                    },
                )

        return Response(
            {
                "acked": len(valuations),
                "schemaName": tenant.schema_name if tenant else "",
                "branchId": str(terminal.branch_id),
            }
        )


class SyncCatalogDeltaView(APIView):
    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        tenant = getattr(request, "tenant", None)
        terminal: Terminal = request.auth
        terminal.last_seen_at = timezone.now()
        terminal.save(update_fields=["last_seen_at"])

        since_ms = int(request.query_params.get("since", "0"))
        since_dt = datetime.fromtimestamp(since_ms / 1000.0, tz=dt_timezone.utc)

        categories = Category.objects.filter(updated_at__gt=since_dt).order_by("sort_order")
        products = Product.objects.filter(updated_at__gt=since_dt).order_by("name")
        staff = TabletStaff.objects.filter(is_active=True, updated_at__gt=since_dt)

        return Response(
            {
                "serverTimeMs": int(timezone.now().timestamp() * 1000),
                "companyId": str(tenant.id) if tenant else "",
                "subscription": tenant.subscription_snapshot() if tenant else None,
                "categories": [
                    {
                        "id": str(c.id),
                        "name": c.name,
                        "sortOrder": c.sort_order,
                        "updatedAt": int(c.updated_at.timestamp() * 1000),
                    }
                    for c in categories
                ],
                "products": [
                    {
                        "id": str(p.id),
                        "categoryId": str(p.category_id) if p.category_id else None,
                        "sku": p.sku,
                        "barcode": p.barcode,
                        "name": p.name,
                        "description": p.description,
                        "baseUom": p.base_uom,
                        "sellPriceCents": p.sell_price_cents,
                        "taxRateBps": p.tax_rate_bps,
                        "lowStockBaseQty": p.low_stock_base_qty,
                        "isActive": p.is_active,
                        "updatedAt": int(p.updated_at.timestamp() * 1000),
                    }
                    for p in products
                ],
                "users": [
                    {
                        "id": str(u.id),
                        "branchId": str(u.branch_id) if u.branch_id else None,
                        "username": getattr(u, "username", "") or u.full_name.lower().replace(" ", "."),
                        "fullName": u.full_name,
                        "role": u.role,
                        "pinHash": u.pin_hash,
                        "isActive": u.is_active,
                        "updatedAt": int(u.updated_at.timestamp() * 1000),
                    }
                    for u in staff
                ],
            }
        )


class SyncExpensesView(APIView):
    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        terminal: Terminal = request.auth
        tenant = getattr(request, "tenant", None)
        expenses = request.data.get("expenses", [])
        if not isinstance(expenses, list):
            return Response({"error": "expenses must be a list"}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            for item in expenses:
                ext_id = str(item.get("id") or "").strip()
                if not ext_id:
                    continue
                rec_ms = item.get("recordedAt")
                rec_dt = (
                    datetime.fromtimestamp(int(rec_ms) / 1000.0, tz=dt_timezone.utc)
                    if rec_ms
                    else timezone.now()
                )
                exp_date = parse_date(str(item.get("expenseDate", ""))) or rec_dt.date()
                SyncedExpense.objects.update_or_create(
                    branch=terminal.branch,
                    external_id=ext_id[:96],
                    defaults={
                        "terminal": terminal,
                        "item": str(item.get("item", "Expense"))[:255],
                        "category": str(item.get("category", "Operations"))[:120],
                        "amount_cents": int(item.get("amountCents", 0)),
                        "expense_date": exp_date,
                        "recorded_at": rec_dt,
                    },
                )

        return Response(
            {
                "acked": len(expenses),
                "schemaName": tenant.schema_name if tenant else "",
                "branchId": str(terminal.branch_id),
            }
        )


class SyncTransactionsView(APIView):
    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        terminal: Terminal = request.auth
        tenant = getattr(request, "tenant", None)
        txns = request.data.get("transactions", [])
        if not isinstance(txns, list):
            return Response({"error": "transactions must be a list"}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            for item in txns:
                receipt = str(item.get("receiptNumber") or "").strip()
                if not receipt:
                    continue
                sold_ms = item.get("soldAt")
                sold_dt = (
                    datetime.fromtimestamp(int(sold_ms) / 1000.0, tz=dt_timezone.utc)
                    if sold_ms
                    else timezone.now()
                )
                total_cents = int(item.get("totalCents", 0))
                batch_cost = int(item.get("batchCostCents", 0))
                profit_cents = int(item.get("profitCents", total_cents - batch_cost))
                SyncedSaleTransaction.objects.update_or_create(
                    branch=terminal.branch,
                    receipt_number=receipt[:80],
                    defaults={
                        "terminal": terminal,
                        "external_id": str(item.get("id") or receipt)[:96],
                        "cashier_name": str(item.get("cashierName", ""))[:150],
                        "payment_method": str(item.get("paymentMethod", "CASH"))[:64],
                        "subtotal_cents": int(item.get("subtotalCents", total_cents)),
                        "discount_cents": int(item.get("discountCents", 0)),
                        "tax_cents": int(item.get("taxCents", 0)),
                        "total_cents": total_cents,
                        "batch_cost_cents": batch_cost,
                        "profit_cents": profit_cents,
                        "status": str(item.get("status", "COMPLETED"))[:24],
                        "sold_at": sold_dt,
                    },
                )

        return Response(
            {
                "acked": len(txns),
                "schemaName": tenant.schema_name if tenant else "",
                "branchId": str(terminal.branch_id),
            }
        )


class SyncSubscriptionView(APIView):
    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        terminal: Terminal = request.auth
        terminal.last_seen_at = timezone.now()
        terminal.save(update_fields=["last_seen_at"])
        tenant = getattr(request, "tenant", None)
        if not tenant:
            return Response({"error": "Tenant not found"}, status=status.HTTP_404_NOT_FOUND)
        with schema_context("public"):
            fresh_company = Company.objects.filter(id=tenant.id).first() or tenant
        return Response(
            {
                "companyId": str(fresh_company.id),
                "companyName": fresh_company.name,
                "schemaName": fresh_company.schema_name,
                "subscription": fresh_company.subscription_snapshot(),
            }
        )


class RedeemSubscriptionKeyView(APIView):
    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        terminal: Terminal = request.auth
        terminal.last_seen_at = timezone.now()
        terminal.save(update_fields=["last_seen_at"])
        tenant = getattr(request, "tenant", None)
        if not tenant:
            return Response({"error": "Tenant not found"}, status=status.HTTP_404_NOT_FOUND)

        raw_key = str(request.data.get("keyCode", "")).strip().upper()
        if not raw_key:
            return Response({"error": "keyCode is required"}, status=status.HTTP_400_BAD_REQUEST)

        with schema_context("public"):
            with transaction.atomic():
                key = (
                    SubscriptionKey.objects.select_for_update()
                    .filter(company_id=tenant.id, key_code=raw_key)
                    .first()
                )
                if not key:
                    return Response({"error": "Invalid subscription key for this tenant"}, status=status.HTTP_404_NOT_FOUND)
                if key.is_redeemed:
                    return Response({"error": "This subscription key has already been redeemed"}, status=status.HTTP_400_BAD_REQUEST)

                comp = Company.objects.get(id=tenant.id)
                comp.apply_subscription_days(key.duration_days)
                key.is_redeemed = True
                key.redeemed_at = timezone.now()
                key.save(update_fields=["is_redeemed", "redeemed_at"])

                return Response(
                    {
                        "keyCode": key.key_code,
                        "planLabel": key.plan_label,
                        "appliedDays": key.duration_days,
                        "subscription": comp.subscription_snapshot(),
                    }
                )
