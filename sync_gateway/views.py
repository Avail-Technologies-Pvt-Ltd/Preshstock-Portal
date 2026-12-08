import hashlib
import os
import secrets
from datetime import date, datetime, timedelta, timezone as dt_timezone
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django_tenants.utils import schema_context
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from catalog.models import Category, Product
from companies.models import PairingCode, TabletStaff, Terminal, hash_token
from tenants.models import Company, SubscriptionKey, TenantMembership
from .authentication import TerminalTokenAuthentication
from .models import (
    BranchStockValuation,
    DailySalesSummary,
    ShiftSummary,
    SyncedBatchAlert,
    SyncedExpense,
    SyncedSaleTransaction,
    TerminalDatabaseBackup,
)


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
                    shift_id=str(sh["shiftId"])[:64],
                    defaults={
                        "cashier_name": str(sh.get("cashierName", ""))[:150],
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
                    product_id=str(v["productId"])[:64],
                    defaults={
                        "product_name": str(v.get("productName", ""))[:200],
                        "product_description": str(v.get("productDescription", "")),
                        "base_uom": str(v.get("baseUom", "KG"))[:16],
                        "qty_on_hand_milli": int(v.get("qtyOnHandMilli", 0)),
                        "stock_cost_value": int(v.get("stockCostValueCents", 0)),
                        "stock_retail_value": int(v.get("stockRetailValueCents", 0)),
                        "active_batch_count": int(v.get("activeBatchCount", 0)),
                        "low_stock_base_qty": int(v.get("lowStockBaseQty", 0)),
                        "as_of_timestamp": as_of,
                    },
                )

            if "batchAlerts" in request.data and isinstance(request.data.get("batchAlerts"), list):
                SyncedBatchAlert.objects.filter(branch=terminal.branch).delete()
                for ba in request.data.get("batchAlerts", []):
                    if not isinstance(ba, dict):
                        continue
                    exp_ms = ba.get("expiryDateMillis")
                    if not isinstance(exp_ms, (int, float)) or exp_ms <= 0:
                        continue
                    SyncedBatchAlert.objects.create(
                        branch=terminal.branch,
                        batch_id=str(ba.get("batchId") or "")[:96],
                        product_id=str(ba.get("productId") or "")[:64],
                        product_name=str(ba.get("productName") or "")[:200],
                        batch_code=str(ba.get("batchCode") or "")[:80],
                        base_uom=str(ba.get("baseUom") or "KG")[:16],
                        remaining_base_qty=int(ba.get("remainingBaseQty", 0)),
                        expiry_date=datetime.fromtimestamp(float(exp_ms) / 1000.0, tz=dt_timezone.utc),
                    )

        return Response(
            {
                "acked": len(valuations),
                "schemaName": tenant.schema_name if tenant else "",
                "branchId": str(terminal.branch_id),
            }
        )


def _normalize_tablet_role(raw_role) -> str:
    clean = str(raw_role or "TELLER").strip().upper()
    valid = {"SYSTEM_ADMIN", "OWNER", "BRANCH_MANAGER", "MANAGER", "SUPERVISOR", "TELLER", "CASHIER"}
    if clean in valid:
        return clean
    if "SYSADMIN" in clean or "ADMIN" in clean:
        return "SYSTEM_ADMIN"
    if "OWNER" in clean:
        return "OWNER"
    if "MANAGER" in clean:
        return "BRANCH_MANAGER"
    if "SUPERVISOR" in clean:
        return "SUPERVISOR"
    return "TELLER"


def _resolve_tablet_staff(raw_id: str, clean_username: str = ""):
    import uuid as _uuid

    if raw_id:
        match = TabletStaff.objects.filter(external_id=raw_id).first()
        if match:
            return match
        try:
            parsed = _uuid.UUID(raw_id)
            match = TabletStaff.objects.filter(id=parsed).first()
            if match:
                return match
        except (ValueError, TypeError):
            pass
    if clean_username:
        return TabletStaff.objects.filter(username__iexact=clean_username, external_id="").first()
    return None


def _map_tablet_role_to_portal(raw_role: str) -> str:
    clean = str(raw_role or "").strip().upper()
    if clean in ("SYSTEM_ADMIN", "OWNER"):
        return "OWNER"
    if clean in ("BRANCH_MANAGER", "MANAGER"):
        return "MANAGER"
    return "CASHIER"


def _encode_portal_password(raw_or_hash: str) -> str:
    val = str(raw_or_hash or "").strip()
    if val.startswith("pbkdf2_sha256$"):
        return val
    return make_password(val or "1234")


def _sync_portal_web_user(
    company,
    clean_username: str,
    full_name: str,
    role: str,
    encoded_password: str,
    is_active: bool,
    portal_sync_enabled: bool,
    branch_code: str = "",
):
    if not company or not clean_username or clean_username in ("info@avail.co.zw", "info@freshstock.co.zw"):
        return
    portal_role = _map_tablet_role_to_portal(role)
    first_name = (full_name or clean_username)[:150]
    with schema_context("public"):
        mem = (
            TenantMembership.objects.filter(company=company, user__username__iexact=clean_username)
            .select_related("user")
            .first()
        )
        web_user = mem.user if mem else User.objects.filter(username__iexact=clean_username).first()
        if web_user is None:
            if not (is_active and portal_sync_enabled):
                return
            web_user = User(
                username=clean_username[:150],
                email=clean_username if "@" in clean_username else "",
                first_name=first_name,
                is_active=True,
                password=_encode_portal_password(encoded_password),
            )
            web_user.save()
        else:
            if not web_user.is_superuser and not web_user.tenant_memberships.exclude(company=company).exists():
                update_fields = []
                if web_user.first_name != first_name:
                    web_user.first_name = first_name
                    update_fields.append("first_name")
                if is_active and portal_sync_enabled:
                    next_pwd = _encode_portal_password(encoded_password)
                    if web_user.password != next_pwd:
                        web_user.password = next_pwd
                        update_fields.append("password")
                if update_fields:
                    web_user.save(update_fields=update_fields)

        TenantMembership.objects.update_or_create(
            user=web_user,
            company=company,
            defaults={
                "role": portal_role,
                "branch_code": branch_code[:16] if portal_role == "MANAGER" else "",
                "is_active": bool(is_active and portal_sync_enabled),
            },
        )


class SyncStaffView(APIView):
    """Receives locally managed POS staff accounts approved by the tenant creator."""

    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        terminal = request.auth if isinstance(request.auth, Terminal) else request.user
        tenant = getattr(request, "tenant", None)
        synced_users = request.data.get("syncedUsers", [])
        removed_ids = request.data.get("removedUserIds", [])
        synced_count = 0
        removed_count = 0
        branch_code = terminal.branch.code if getattr(terminal, "branch", None) else ""

        if isinstance(synced_users, list):
            for entry in synced_users:
                if not isinstance(entry, dict):
                    continue
                raw_id = str(entry.get("id") or "").strip()[:120]
                clean_username = str(entry.get("username") or "").strip().lower()[:80]
                full_name = str(entry.get("fullName") or clean_username or "POS Staff").strip()[:150]
                if not raw_id and not clean_username:
                    continue
                if raw_id == "user-recovery-avail" or clean_username in ("info@avail.co.zw", "info@freshstock.co.zw"):
                    continue

                pin_hash = _encode_portal_password(str(entry.get("pinHash") or "1234"))[:128]
                role = _normalize_tablet_role(entry.get("role"))
                is_active = bool(entry.get("isActive", True))
                is_creator = bool(entry.get("isTenantCreator", False))

                existing = _resolve_tablet_staff(raw_id, clean_username)
                if existing:
                    if raw_id and not existing.external_id:
                        existing.external_id = raw_id
                    if existing.branch is None and terminal.branch is not None:
                        existing.branch = terminal.branch
                    existing.username = clean_username or existing.username
                    existing.full_name = full_name
                    existing.role = role
                    existing.pin_hash = pin_hash
                    existing.is_active = is_active
                    existing.is_tenant_creator = existing.is_tenant_creator or is_creator
                    existing.portal_sync_enabled = True
                    existing.save()
                else:
                    TabletStaff.objects.create(
                        branch=terminal.branch,
                        external_id=raw_id,
                        username=clean_username,
                        full_name=full_name,
                        role=role,
                        pin_hash=pin_hash,
                        is_active=is_active,
                        is_tenant_creator=is_creator,
                        portal_sync_enabled=True,
                    )
                _sync_portal_web_user(
                    company=tenant,
                    clean_username=clean_username or (existing.username if existing else ""),
                    full_name=full_name,
                    role=role,
                    encoded_password=pin_hash,
                    is_active=is_active,
                    portal_sync_enabled=True,
                    branch_code=branch_code,
                )
                synced_count += 1

        if isinstance(removed_ids, list):
            for raw_rem in removed_ids:
                rem_id = str(raw_rem or "").strip()[:120]
                if not rem_id or rem_id == "user-recovery-avail":
                    continue
                existing = _resolve_tablet_staff(rem_id)
                if existing:
                    existing.portal_sync_enabled = False
                    existing.is_active = False
                    existing.save(update_fields=["portal_sync_enabled", "is_active", "updated_at"])
                    _sync_portal_web_user(
                        company=tenant,
                        clean_username=existing.username,
                        full_name=existing.full_name,
                        role=existing.role,
                        encoded_password=existing.pin_hash,
                        is_active=False,
                        portal_sync_enabled=False,
                        branch_code=branch_code,
                    )
                    removed_count += 1

        return Response({"synced": synced_count, "removed": removed_count})


class SyncOtpVerifyView(APIView):
    """Verifies a superuser-issued temporary OTP so a locked-out POS user can log in immediately."""

    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        clean_username = str(request.data.get("username") or "").strip().lower()
        clean_otp = str(request.data.get("otp") or "").strip()
        if not clean_username or not clean_otp:
            return Response({"error": "Username and OTP are required."}, status=status.HTTP_400_BAD_REQUEST)

        now = timezone.now()
        staff = TabletStaff.objects.filter(
            username__iexact=clean_username,
            is_active=True,
            must_change_password=True,
            otp_code=clean_otp,
            otp_expires_at__gt=now,
        ).first()
        if not staff:
            return Response({"error": "Invalid or expired OTP code."}, status=status.HTTP_401_UNAUTHORIZED)

        return Response(
            {
                "verified": True,
                "user": {
                    "id": staff.external_id or str(staff.id),
                    "branchId": str(staff.branch_id) if staff.branch_id else None,
                    "username": staff.username,
                    "fullName": staff.full_name,
                    "role": staff.role,
                    "pinHash": staff.pin_hash,
                    "isActive": staff.is_active,
                    "isTenantCreator": staff.is_tenant_creator,
                    "syncToPortal": staff.portal_sync_enabled,
                    "mustChangePassword": True,
                    "otpCode": staff.otp_code,
                    "otpExpiresAt": int(staff.otp_expires_at.timestamp() * 1000),
                    "updatedAt": int(staff.updated_at.timestamp() * 1000),
                },
            }
        )


class SyncCompletePasswordResetView(APIView):
    """Completes OTP login by setting the user's new permanent password and clearing the OTP."""

    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        raw_id = str(request.data.get("userId") or "").strip()
        clean_username = str(request.data.get("username") or "").strip().lower()
        new_password = str(request.data.get("newPassword") or "").strip()
        if len(new_password) < 4:
            return Response({"error": "New password must be at least 4 characters."}, status=status.HTTP_400_BAD_REQUEST)

        staff = _resolve_tablet_staff(raw_id, clean_username)
        if not staff and clean_username:
            staff = TabletStaff.objects.filter(username__iexact=clean_username).first()
        if not staff:
            return Response({"ok": True, "updated": False})

        encoded = _encode_portal_password(new_password)
        staff.pin_hash = encoded[:128]
        staff.must_change_password = False
        staff.otp_code = ""
        staff.otp_expires_at = None
        staff.is_active = True
        staff.save()
        if staff.portal_sync_enabled:
            _sync_portal_web_user(
                company=getattr(request, "tenant", None),
                clean_username=staff.username,
                full_name=staff.full_name,
                role=staff.role,
                encoded_password=encoded,
                is_active=True,
                portal_sync_enabled=True,
                branch_code=staff.branch.code if staff.branch else "",
            )
        return Response({"ok": True, "updated": True})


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
        now_dt = timezone.now()
        staff = (
            TabletStaff.objects.filter(is_active=True, updated_at__gt=since_dt)
            .filter(Q(portal_sync_enabled=True) | Q(must_change_password=True))
        )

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
                        "id": u.external_id or str(u.id),
                        "branchId": str(u.branch_id) if u.branch_id else None,
                        "username": getattr(u, "username", "") or u.full_name.lower().replace(" ", "."),
                        "fullName": u.full_name,
                        "role": u.role,
                        "pinHash": u.pin_hash,
                        "isActive": u.is_active,
                        "isTenantCreator": u.is_tenant_creator,
                        "syncToPortal": u.portal_sync_enabled,
                        "mustChangePassword": u.must_change_password,
                        "otpCode": u.otp_code if (u.must_change_password and u.otp_expires_at and u.otp_expires_at > now_dt) else "",
                        "otpExpiresAt": int(u.otp_expires_at.timestamp() * 1000) if u.otp_expires_at else 0,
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
                amt_cents = int(item.get("amountCents", 0))
                paid_raw = item.get("paidCents")
                paid_cents = int(paid_raw) if paid_raw is not None else amt_cents
                raw_status = str(item.get("status") or "").strip().upper()
                status_str = (raw_status or ("PAID" if paid_cents >= amt_cents else ("PARTIAL" if paid_cents > 0 else "UNPAID")))[:24]
                if status_str in ("REVERSED", "VOIDED"):
                    paid_cents = 0
                SyncedExpense.objects.update_or_create(
                    branch=terminal.branch,
                    external_id=ext_id[:96],
                    defaults={
                        "terminal": terminal,
                        "item": str(item.get("item", "Expense"))[:255],
                        "category": str(item.get("category", "Operations"))[:120],
                        "amount_cents": amt_cents,
                        "paid_cents": paid_cents,
                        "status": status_str,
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
                tx_status = str(item.get("status", "COMPLETED")).strip().upper()[:24] or "COMPLETED"
                profit_cents = 0 if tx_status == "VOIDED" else int(item.get("profitCents", total_cents - batch_cost))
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
                        "status": tx_status,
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
            with transaction.atomic():
                fresh_company = Company.objects.select_for_update().filter(id=tenant.id).first() or tenant
                pending_keys = list(
                    SubscriptionKey.objects.select_for_update()
                    .filter(company_id=tenant.id, is_redeemed=False)
                    .order_by("created_at")
                )
                grabbed_tokens = []
                now_dt = timezone.now()
                for key in pending_keys:
                    fresh_company.apply_subscription_days(key.duration_days)
                    key.is_redeemed = True
                    key.redeemed_at = now_dt
                    key.save(update_fields=["is_redeemed", "redeemed_at"])
                    grabbed_tokens.append(
                        {
                            "keyCode": key.key_code,
                            "planLabel": key.plan_label,
                            "appliedDays": key.duration_days,
                        }
                    )
                latest_key = (
                    SubscriptionKey.objects.filter(company_id=tenant.id, is_redeemed=True)
                    .order_by("-redeemed_at", "-created_at")
                    .first()
                )

        return Response(
            {
                "companyId": str(fresh_company.id),
                "companyName": fresh_company.name,
                "schemaName": fresh_company.schema_name,
                "grabbedTokens": grabbed_tokens,
                "latestTokenCode": latest_key.key_code if latest_key else "",
                "latestPlanLabel": latest_key.plan_label if latest_key else "",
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


class SyncDatabaseBackupView(APIView):
    authentication_classes = [TerminalTokenAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        terminal: Terminal = request.auth
        tenant = getattr(request, "tenant", None)
        uploaded = request.FILES.get("backupFile")
        if not uploaded:
            return Response({"error": "backupFile is required"}, status=status.HTTP_400_BAD_REQUEST)
        if uploaded.size <= 0:
            return Response({"error": "Uploaded backup file is empty"}, status=status.HTTP_400_BAD_REQUEST)
        if uploaded.size > 150 * 1024 * 1024:
            return Response({"error": "Backup file exceeds 150 MB limit"}, status=status.HTTP_400_BAD_REQUEST)

        # Verify ZIP (PK) or SQLite header before persisting
        pos = uploaded.tell() if hasattr(uploaded, "tell") else 0
        head = uploaded.read(16)
        if hasattr(uploaded, "seek"):
            uploaded.seek(pos)
        is_zip = head[:2] == b"PK"
        is_sqlite = head[:15] == b"SQLite format 3"
        if not (is_zip or is_sqlite):
            return Response({"error": "Invalid backup file format (expected ZIP or SQLite DB)"}, status=status.HTTP_400_BAD_REQUEST)

        sha256_input = str(request.data.get("checksumSha256", "")).strip()
        if not sha256_input:
            hasher = hashlib.sha256()
            for chunk in uploaded.chunks():
                hasher.update(chunk)
            sha256_input = hasher.hexdigest()
            if hasattr(uploaded, "seek"):
                uploaded.seek(0)

        try:
            schema_version = max(1, int(request.data.get("schemaVersion", 1)))
        except (TypeError, ValueError):
            schema_version = 1

        file_name = os.path.basename(str(request.data.get("fileName") or uploaded.name or "freshstock_backup.zip")).strip()
        trigger_type = str(request.data.get("triggerType", "AUTO_CLOUD")).strip().upper()[:32] or "AUTO_CLOUD"

        with transaction.atomic():
            terminal.last_seen_at = timezone.now()
            terminal.save(update_fields=["last_seen_at"])
            backup = TerminalDatabaseBackup.objects.create(
                branch=terminal.branch,
                terminal=terminal,
                file_name=file_name[:255],
                backup_file=uploaded,
                schema_version=schema_version,
                size_bytes=uploaded.size,
                checksum_sha256=sha256_input[:128],
                trigger_type=trigger_type,
            )
            stale = select_stale_terminal_backups(
                TerminalDatabaseBackup.objects.filter(terminal=terminal).order_by("-uploaded_at"),
                now=timezone.now(),
            )
            for old in stale:
                if old.backup_file:
                    old.backup_file.delete(save=False)
                old.delete()

        return Response(
            {
                "ok": True,
                "backupId": str(backup.id),
                "fileName": backup.file_name,
                "sizeBytes": backup.size_bytes,
                "schemaVersion": backup.schema_version,
                "checksumSha256": backup.checksum_sha256,
                "uploadedAt": backup.uploaded_at.isoformat(),
                "cloudRetentionPolicy": "Daily (7d), Weekly (5w), Monthly (3+ months)",
                "subscription": tenant.subscription_snapshot() if tenant else None,
            },
            status=status.HTTP_201_CREATED,
        )


def select_stale_terminal_backups(backups_desc, now=None):
    """
    Grandfather-Father-Son (GFS) cloud backup retention per terminal:
    - Always keeps the newest 4 uploads (today / intraday)
    - Keeps 1 backup per calendar day for the last 7 days (day-old coverage)
    - Keeps 1 backup per ISO week for the last 5 weeks (week-old coverage)
    - Keeps 1 backup per calendar month for the last 110 days (~3+ months coverage)
    """
    ref_now = now or timezone.now()
    day_cutoff = ref_now - timedelta(days=7)
    week_cutoff = ref_now - timedelta(days=35)
    month_cutoff = ref_now - timedelta(days=110)

    seen_days = set()
    seen_weeks = set()
    seen_months = set()
    stale = []

    for idx, b in enumerate(backups_desc):
        ts = getattr(b, "uploaded_at", None) or ref_now
        keep = False
        if idx < 4:
            keep = True
        if ts >= day_cutoff:
            day_key = ts.date()
            if day_key not in seen_days:
                seen_days.add(day_key)
                keep = True
        if ts >= week_cutoff:
            iso = ts.isocalendar()
            week_key = (iso[0], iso[1])
            if week_key not in seen_weeks:
                seen_weeks.add(week_key)
                keep = True
        if ts >= month_cutoff:
            month_key = (ts.year, ts.month)
            if month_key not in seen_months:
                seen_months.add(month_key)
                keep = True
        if not keep:
            stale.append(b)

    return stale
