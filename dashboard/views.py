import json
import logging
import math
import uuid
from collections import defaultdict
from datetime import timedelta
from functools import wraps

logger = logging.getLogger(__name__)
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Sum
from django.http import FileResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods
from catalog.models import Category, Product
from companies.models import Branch, PairingCode, Terminal
from sync_gateway.models import (
    BranchStockValuation,
    DailySalesSummary,
    SyncedBatchAlert,
    SyncedExpense,
    SyncedSaleTransaction,
    TerminalDatabaseBackup,
)
from tenants.models import TenantMembership


def _membership_for(request):
    tenant = getattr(request, "tenant", None)
    if not tenant or not request.user.is_authenticated:
        return None
    if request.user.is_superuser:
        return TenantMembership(user=request.user, company=tenant, role="OWNER", branch_code="")
    return TenantMembership.objects.filter(
        user=request.user, company=tenant, is_active=True
    ).first()


def _public_workspaces_url(request):
    host = request.get_host()
    port = ":" + host.split(":", 1)[1] if ":" in host else ""
    domain = getattr(settings, "PLATFORM_DOMAIN", "localhost")
    return f"{request.scheme}://{domain}{port}/workspaces/"


@require_http_methods(["GET", "POST"])
def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard-home")

    error = ""
    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")
        user = authenticate(request, username=email, password=password)
        if user is None:
            matched = User.objects.filter(email__iexact=email).first()
            if matched:
                user = authenticate(request, username=matched.username, password=password)
        if user is not None and user.is_active:
            tenant = getattr(request, "tenant", None)
            has_access = user.is_superuser or TenantMembership.objects.filter(
                user=user, company=tenant, is_active=True
            ).exists()
            if has_access:
                login(request, user)
                return redirect("dashboard-home")
            error = "Your account does not belong to this company workspace."
        else:
            error = "Invalid email or password."

    return render(
        request,
        "dashboard/login.html",
        {"error": error, "tenant": getattr(request, "tenant", None)},
    )


@require_http_methods(["POST"])
def logout_view(request):
    logout(request)
    return redirect("login")


def _superuser_api_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Session expired. Please sign in again."}, status=401)
        if not request.user.is_superuser:
            return JsonResponse({"error": "Superuser privileges required."}, status=403)
        return view_func(request, *args, **kwargs)

    return _wrapped


def _public_admin_sso_url(request) -> str:
    if not request.user.is_authenticated or not request.user.is_superuser:
        return ""
    host = request.get_host()
    port = ":" + host.split(":", 1)[1] if ":" in host else ""
    domain = getattr(settings, "PLATFORM_DOMAIN", "localhost")
    from django.core.signing import TimestampSigner

    token = TimestampSigner(salt="freshstock_admin_sso").sign(str(request.user.id))
    return f"{request.scheme}://{domain}{port}/sso/admin/?token={token}"


@login_required
def home_view(request):
    membership = _membership_for(request)
    if not membership:
        return redirect(_public_workspaces_url(request))

    locked_branch_id = ""
    if membership.branch_code:
        br = Branch.objects.filter(code=membership.branch_code).first()
        if br:
            locked_branch_id = str(br.id)

    return render(
        request,
        "dashboard/index.html",
        {
            "company": getattr(request, "tenant", None),
            "membership": membership,
            "is_superuser": request.user.is_superuser,
            "admin_url": _public_admin_sso_url(request),
            "user_branch_id": locked_branch_id,
            "workspaces_url": _public_workspaces_url(request),
        },
    )


def _safe_int(val, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _effective_net_profit_cents(summary: DailySalesSummary) -> int:
    if summary.net_profit_cents is not None:
        return _safe_int(summary.net_profit_cents)
    return _safe_int(summary.gross_profit_cents) - _safe_int(summary.shrinkage_loss_cents)


def _margin_pct(profit_cents: int, sales_cents: int) -> float:
    if sales_cents <= 0:
        return 0.0
    return round((profit_cents * 100.0) / sales_cents, 1)


def _api_login_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Session expired. Please sign in again."}, status=401)
        return view_func(request, *args, **kwargs)

    return _wrapped


@_api_login_required
@require_GET
def portal_overview_api(request):
    try:
        return _portal_overview_impl(request)
    except Exception as exc:
        logger.exception("portal_overview_api failed for host=%s", request.get_host())
        return JsonResponse({"error": f"Overview error ({type(exc).__name__}): {exc}"}, status=500)


def _portal_overview_impl(request):
    membership = _membership_for(request)
    if not membership:
        return JsonResponse({"error": "No membership for this tenant"}, status=403)

    company = getattr(request, "tenant", None)
    requested_branch = request.GET.get("branchId") or None
    if requested_branch:
        try:
            uuid.UUID(str(requested_branch))
        except (ValueError, TypeError):
            return JsonResponse({"error": "Invalid branchId"}, status=400)
    try:
        days = max(0, min(int(request.GET.get("days", "30")), 3650))
    except (TypeError, ValueError):
        days = 30
    since_date = timezone.now().date() - timedelta(days=days)

    branches_qs = Branch.objects.all().order_by("code")
    if membership.branch_code:
        branches_qs = branches_qs.filter(code=membership.branch_code)

    summaries_qs = DailySalesSummary.objects.filter(business_date__gte=since_date).select_related("branch", "terminal")
    valuations_qs = BranchStockValuation.objects.all().select_related("branch")
    terminals_qs = Terminal.objects.all().select_related("branch")
    expenses_qs = SyncedExpense.objects.filter(expense_date__gte=since_date).select_related("branch").order_by("-expense_date", "-recorded_at")
    transactions_qs = SyncedSaleTransaction.objects.filter(sold_at__date__gte=since_date).select_related("branch", "terminal").order_by("-sold_at")
    batch_alerts_qs = SyncedBatchAlert.objects.filter(remaining_base_qty__gt=0).select_related("branch").order_by("expiry_date")
    backups_qs = TerminalDatabaseBackup.objects.all().select_related("branch", "terminal").order_by("-uploaded_at")

    target_branch = None
    if membership.branch_code:
        target_branch = branches_qs.first()
    elif requested_branch:
        target_branch = branches_qs.filter(id=requested_branch).first()
        if not target_branch:
            return JsonResponse({"error": "Branch not found"}, status=404)

    if target_branch:
        summaries_qs = summaries_qs.filter(branch=target_branch)
        valuations_qs = valuations_qs.filter(branch=target_branch)
        terminals_qs = terminals_qs.filter(branch=target_branch)
        expenses_qs = expenses_qs.filter(branch=target_branch)
        transactions_qs = transactions_qs.filter(branch=target_branch)
        batch_alerts_qs = batch_alerts_qs.filter(branch=target_branch)
        backups_qs = backups_qs.filter(branch=target_branch)

    summaries_list = list(summaries_qs)
    valuations_list = list(valuations_qs)
    expenses_list = list(expenses_qs[:200])
    recent_txns = list(transactions_qs[:200])
    voided_qs = transactions_qs.filter(status__iexact="VOIDED")
    voided_qs_count = voided_qs.count()
    voided_sales_cents = _safe_int(voided_qs.aggregate(total=Sum("total_cents"))["total"])
    seen_tx_ids = {tx.id for tx in recent_txns}
    extra_voided_txns = [tx for tx in voided_qs[:100] if tx.id not in seen_tx_ids]
    transactions_list = sorted(recent_txns + extra_voided_txns, key=lambda tx: tx.sold_at, reverse=True)
    batch_alerts_list = list(batch_alerts_qs[:200])

    net_sales = sum(_safe_int(s.net_sales_cents) for s in summaries_list)
    fifo_cogs = sum(_safe_int(s.fifo_cogs_cents) for s in summaries_list)
    gross_profit = sum(_safe_int(s.gross_profit_cents) for s in summaries_list)
    shrinkage_loss = sum(_safe_int(s.shrinkage_loss_cents) for s in summaries_list)
    customer_returns = sum(_safe_int(s.customer_returns_cents) for s in summaries_list)
    net_profit = sum(_effective_net_profit_cents(s) for s in summaries_list)
    total_tx_count = sum(_safe_int(s.transaction_count) for s in summaries_list)
    summary_void_count = sum(_safe_int(s.void_count) for s in summaries_list)
    total_void_count = max(summary_void_count, voided_qs_count)
    stock_cost = sum(_safe_int(v.stock_cost_value) for v in valuations_list)
    stock_retail = sum(_safe_int(v.stock_retail_value) for v in valuations_list)

    trend_buckets = defaultdict(
        lambda: {
            "netSalesCents": 0,
            "batchCostCents": 0,
            "grossProfitCents": 0,
            "shrinkageLossCents": 0,
            "netProfitCents": 0,
            "txCount": 0,
            "voidCount": 0,
        }
    )
    category_buckets = defaultdict(
        lambda: {"salesCents": 0, "costCents": 0, "profitCents": 0, "qtyBaseMilli": 0, "uom": "KG"}
    )
    branch_buckets = defaultdict(
        lambda: {
            "branchName": "",
            "netSalesCents": 0,
            "batchCostCents": 0,
            "shrinkageLossCents": 0,
            "netProfitCents": 0,
            "txCount": 0,
            "voidCount": 0,
        }
    )

    for s in summaries_list:
        s_net_profit = _effective_net_profit_cents(s)
        day_key = s.business_date.isoformat()
        tb = trend_buckets[day_key]
        tb["netSalesCents"] += _safe_int(s.net_sales_cents)
        tb["batchCostCents"] += _safe_int(s.fifo_cogs_cents)
        tb["grossProfitCents"] += _safe_int(s.gross_profit_cents)
        tb["shrinkageLossCents"] += _safe_int(s.shrinkage_loss_cents)
        tb["netProfitCents"] += s_net_profit
        tb["txCount"] += _safe_int(s.transaction_count)
        tb["voidCount"] += _safe_int(s.void_count)

        bb = branch_buckets[s.branch.code]
        bb["branchName"] = s.branch.name
        bb["netSalesCents"] += _safe_int(s.net_sales_cents)
        bb["batchCostCents"] += _safe_int(s.fifo_cogs_cents)
        bb["shrinkageLossCents"] += _safe_int(s.shrinkage_loss_cents)
        bb["netProfitCents"] += s_net_profit
        bb["txCount"] += _safe_int(s.transaction_count)
        bb["voidCount"] += _safe_int(s.void_count)

        for entry in (s.category_breakdown or []):
            if not isinstance(entry, dict):
                continue
            cat_name = str(entry.get("category") or "Uncategorized")
            cb = category_buckets[cat_name]
            c_sales = _safe_int(entry.get("salesCents"))
            c_cost = _safe_int(entry.get("costCents"))
            c_profit = (
                _safe_int(entry.get("profitCents"))
                if entry.get("profitCents") not in (None, "")
                else (c_sales - c_cost if c_cost else 0)
            )
            cb["salesCents"] += c_sales
            cb["costCents"] += c_cost
            cb["profitCents"] += c_profit
            cb["qtyBaseMilli"] += _safe_int(entry.get("qtyBaseMilli"))
            if entry.get("uom"):
                cb["uom"] = str(entry["uom"])

    profit_trend = [
        {
            "date": day_key,
            "label": day_key[5:],
            **vals,
        }
        for day_key, vals in sorted(trend_buckets.items())
    ]
    category_profit = sorted(
        [
            {
                "category": cat_name,
                **vals,
                "marginPct": _margin_pct(vals["profitCents"], vals["salesCents"]),
            }
            for cat_name, vals in category_buckets.items()
        ],
        key=lambda row: (row["profitCents"], row["salesCents"]),
        reverse=True,
    )
    branch_comparison = sorted(
        [
            {
                "branchCode": code,
                **vals,
                "marginPct": _margin_pct(vals["netProfitCents"], vals["netSalesCents"]),
            }
            for code, vals in branch_buckets.items()
        ],
        key=lambda row: (row["netProfitCents"], row["netSalesCents"]),
        reverse=True,
    )

    products = Product.objects.select_related("category").order_by("name")
    categories = Category.objects.order_by("sort_order", "name")
    low_stock_map = {str(p.id): p.low_stock_base_qty for p in products}
    sell_price_map = {str(p.id): p.sell_price_cents for p in products}
    active_trend_day = next(
        (b for b in reversed(profit_trend) if b["netSalesCents"] > 0 or b["txCount"] > 0),
        profit_trend[-1] if profit_trend else None,
    )
    last_net_sales = active_trend_day["netSalesCents"] if active_trend_day else 0
    last_sales_date = active_trend_day["date"] if active_trend_day else ""

    expense_trend_buckets = defaultdict(lambda: {"incurredCents": 0, "paidCents": 0})
    expense_cat_buckets = defaultdict(lambda: {"incurredCents": 0, "paidCents": 0})
    total_expenses_cents = 0
    total_expenses_paid_cents = 0
    for e in expenses_list:
        exp_status = str(getattr(e, "status", "PAID") or "PAID").upper()
        if exp_status in ("REVERSED", "VOIDED"):
            continue
        incurred = _safe_int(e.amount_cents)
        raw_paid = _safe_int(e.paid_cents)
        paid = raw_paid if (exp_status != "PAID" or raw_paid > 0) else incurred
        paid = min(paid, incurred) if incurred > 0 else paid
        total_expenses_cents += incurred
        total_expenses_paid_cents += paid
        d_key = e.expense_date.isoformat()
        expense_trend_buckets[d_key]["incurredCents"] += incurred
        expense_trend_buckets[d_key]["paidCents"] += paid
        cat_key = str(e.category or "Operations")
        expense_cat_buckets[cat_key]["incurredCents"] += incurred
        expense_cat_buckets[cat_key]["paidCents"] += paid

    total_expenses_unpaid_cents = max(0, total_expenses_cents - total_expenses_paid_cents)
    expense_trend = [
        {
            "date": day_key,
            "label": day_key[5:],
            **vals,
        }
        for day_key, vals in sorted(expense_trend_buckets.items())
    ]
    expense_category_breakdown = sorted(
        [
            {
                "category": cat_name,
                **vals,
            }
            for cat_name, vals in expense_cat_buckets.items()
        ],
        key=lambda row: row["incurredCents"],
        reverse=True,
    )

    now_dt = timezone.now()
    alerts_list = []
    for ba in batch_alerts_list:
        diff_seconds = (ba.expiry_date - now_dt).total_seconds()
        days_left = math.ceil(diff_seconds / 86400.0)
        if days_left > 30:
            continue
        severity = "CRITICAL" if days_left <= 0 else ("WARNING" if days_left <= 5 else "NOTICE")
        badge = "EXPIRED" if days_left <= 0 else f"{days_left}d LEFT"
        alerts_list.append(
            {
                "kind": "EXPIRY",
                "severity": severity,
                "badgeText": badge,
                "title": f"{ba.product_name} ({ba.batch_code})",
                "branchCode": ba.branch.code,
                "branchName": ba.branch.name,
                "baseUom": ba.base_uom,
                "qtyMilli": ba.remaining_base_qty,
                "expiryDate": ba.expiry_date.date().isoformat(),
                "detail": f"Batch expires {ba.expiry_date.date().isoformat()}",
            }
        )

    for v in valuations_list:
        threshold = _safe_int(v.low_stock_base_qty) or _safe_int(low_stock_map.get(v.product_id, 0))
        on_hand = _safe_int(v.qty_on_hand_milli)
        if on_hand <= 0 or (threshold > 0 and on_hand <= threshold):
            severity = "CRITICAL" if on_hand <= 0 else ("WARNING" if threshold > 0 and on_hand <= threshold // 2 else "NOTICE")
            badge = "OUT OF STOCK" if on_hand <= 0 else "LOW STOCK"
            alerts_list.append(
                {
                    "kind": "STOCK",
                    "severity": severity,
                    "badgeText": badge,
                    "title": v.product_name,
                    "branchCode": v.branch.code,
                    "branchName": v.branch.name,
                    "baseUom": v.base_uom,
                    "qtyMilli": on_hand,
                    "thresholdMilli": threshold,
                    "detail": f"Threshold: {(threshold / 1000.0):.3f} {v.base_uom}" if threshold > 0 else "Out of stock",
                }
            )

    severity_rank = {"CRITICAL": 0, "WARNING": 1, "NOTICE": 2}
    alerts_list.sort(key=lambda a: (severity_rank.get(a["severity"], 9), 0 if a["kind"] == "EXPIRY" else 1, a["title"]))
    alerts_summary = {
        "total": len(alerts_list),
        "critical": sum(1 for a in alerts_list if a["severity"] == "CRITICAL"),
        "expiry": sum(1 for a in alerts_list if a["kind"] == "EXPIRY"),
        "lowStock": sum(1 for a in alerts_list if a["kind"] == "STOCK"),
    }

    return JsonResponse(
        {
            "company": {
                "id": str(company.id),
                "schemaName": company.schema_name,
                "name": company.name,
                "currencyCode": company.currency_code,
            },
            "kpis": {
                "lastNetSalesCents": last_net_sales,
                "lastSalesDate": last_sales_date,
                "netSalesCents": net_sales,
                "fifoCogsCents": fifo_cogs,
                "batchCostCents": fifo_cogs,
                "grossProfitCents": gross_profit,
                "shrinkageLossCents": shrinkage_loss,
                "customerReturnsCents": customer_returns,
                "netProfitCents": net_profit,
                "grossMarginPct": _margin_pct(gross_profit, net_sales),
                "netMarginPct": _margin_pct(net_profit, net_sales),
                "stockCostValueCents": stock_cost,
                "stockRetailValueCents": stock_retail,
                "totalExpensesCents": total_expenses_cents,
                "totalExpensesPaidCents": total_expenses_paid_cents,
                "totalExpensesUnpaidCents": total_expenses_unpaid_cents,
                "completedTxCount": total_tx_count,
                "voidCount": total_void_count,
                "voidedSalesCents": voided_sales_cents,
            },
            "analytics": {
                "days": days,
                "profitTrend": profit_trend,
                "categoryProfit": category_profit,
                "branchComparison": branch_comparison,
                "expenseTrend": expense_trend,
                "expenseCategoryBreakdown": expense_category_breakdown,
            },
            "branches": [
                {
                    "id": str(b.id),
                    "code": b.code,
                    "name": b.name,
                    "address": b.address,
                    "phone": b.phone,
                    "isActive": b.is_active,
                }
                for b in branches_qs
            ],
            "terminals": [
                {
                    "id": str(t.id),
                    "branchCode": t.branch.code,
                    "branchName": t.branch.name,
                    "code": t.code,
                    "deviceName": t.device_name,
                    "lastSeenAt": t.last_seen_at.isoformat() if t.last_seen_at else None,
                }
                for t in terminals_qs
            ],
            "cloudBackups": [
                {
                    "id": str(b.id),
                    "fileName": b.file_name,
                    "branchCode": b.branch.code,
                    "branchName": b.branch.name,
                    "terminalCode": b.terminal.code,
                    "deviceName": b.terminal.device_name,
                    "schemaVersion": b.schema_version,
                    "sizeBytes": b.size_bytes,
                    "checksumSha256": b.checksum_sha256,
                    "triggerType": b.trigger_type,
                    "uploadedAt": b.uploaded_at.isoformat(),
                    "downloadUrl": f"/api/portal/backups/{b.id}/download/",
                }
                for b in backups_qs[:30]
            ],
            "summaries": [
                {
                    "id": str(s.id),
                    "businessDate": s.business_date.isoformat(),
                    "branchCode": s.branch.code,
                    "branchName": s.branch.name,
                    "terminalCode": s.terminal.code,
                    "transactionCount": s.transaction_count,
                    "voidCount": s.void_count,
                    "netSalesCents": s.net_sales_cents,
                    "fifoCogsCents": s.fifo_cogs_cents,
                    "batchCostCents": s.fifo_cogs_cents,
                    "grossProfitCents": s.gross_profit_cents,
                    "shrinkageLossCents": s.shrinkage_loss_cents,
                    "customerReturnsCents": s.customer_returns_cents,
                    "netProfitCents": _effective_net_profit_cents(s),
                    "paymentBreakdown": s.payment_breakdown,
                }
                for s in summaries_list
            ],
            "stockValuations": [
                {
                    "branchCode": v.branch.code,
                    "branchName": v.branch.name,
                    "productId": v.product_id,
                    "productName": v.product_name,
                    "productDescription": v.product_description,
                    "baseUom": v.base_uom,
                    "qtyOnHandMilli": v.qty_on_hand_milli,
                    "sellingPriceCents": sell_price_map.get(v.product_id)
                    or (round((v.stock_retail_value * 1000) / v.qty_on_hand_milli) if v.qty_on_hand_milli > 0 else 0),
                    "avgBuyingCents": (
                        round((v.stock_cost_value * 1000) / v.qty_on_hand_milli) if v.qty_on_hand_milli > 0 else 0
                    ),
                    "stockCostValueCents": v.stock_cost_value,
                    "stockRetailValueCents": v.stock_retail_value,
                    "activeBatchCount": v.active_batch_count,
                    "lowStockBaseQty": _safe_int(v.low_stock_base_qty) or _safe_int(low_stock_map.get(v.product_id, 0)),
                    "isLowStock": (
                        _safe_int(v.qty_on_hand_milli) <= 0
                        or (
                            (_safe_int(v.low_stock_base_qty) or _safe_int(low_stock_map.get(v.product_id, 0))) > 0
                            and _safe_int(v.qty_on_hand_milli) <= (_safe_int(v.low_stock_base_qty) or _safe_int(low_stock_map.get(v.product_id, 0)))
                        )
                    ),
                }
                for v in valuations_list
            ],
            "alerts": alerts_list,
            "alertsSummary": alerts_summary,
            "expenses": [
                {
                    "id": str(e.id),
                    "branchCode": e.branch.code,
                    "branchName": e.branch.name,
                    "item": e.item,
                    "category": e.category,
                    "amountCents": e.amount_cents,
                    "paidCents": (
                        _safe_int(e.paid_cents)
                        if (getattr(e, "status", "PAID") != "PAID" or _safe_int(e.paid_cents) > 0)
                        else _safe_int(e.amount_cents)
                    ),
                    "unpaidCents": max(
                        0,
                        _safe_int(e.amount_cents)
                        - (
                            _safe_int(e.paid_cents)
                            if (getattr(e, "status", "PAID") != "PAID" or _safe_int(e.paid_cents) > 0)
                            else _safe_int(e.amount_cents)
                        ),
                    ),
                    "status": getattr(e, "status", "PAID") or "PAID",
                    "expenseDate": e.expense_date.isoformat(),
                }
                for e in expenses_list
            ],
            "transactions": [
                {
                    "id": str(tx.id),
                    "branchCode": tx.branch.code,
                    "branchName": tx.branch.name,
                    "terminalCode": tx.terminal.code,
                    "receiptNumber": tx.receipt_number,
                    "cashierName": tx.cashier_name,
                    "paymentMethod": tx.payment_method,
                    "totalCents": tx.total_cents,
                    "batchCostCents": tx.batch_cost_cents,
                    "profitCents": tx.profit_cents,
                    "status": tx.status,
                    "soldAt": tx.sold_at.isoformat(),
                }
                for tx in transactions_list
            ],
            "categories": [{"id": str(c.id), "name": c.name} for c in categories],
            "products": [
                {
                    "id": str(p.id),
                    "categoryId": str(p.category_id) if p.category_id else "",
                    "categoryName": p.category.name if p.category else "Uncategorized",
                    "sku": p.sku,
                    "name": p.name,
                    "description": p.description,
                    "baseUom": p.base_uom,
                    "sellPriceCents": p.sell_price_cents,
                    "lowStockBaseQty": p.low_stock_base_qty,
                    "isActive": p.is_active,
                }
                for p in products
            ],
        }
    )


@_superuser_api_required
@require_http_methods(["POST"])
def create_branch_api(request):
    payload = json.loads(request.body.decode("utf-8") or "{}")
    code = str(payload.get("code", "")).strip().upper()
    name = str(payload.get("name", "")).strip()
    address = str(payload.get("address", "")).strip()

    if not code or not name:
        return JsonResponse({"error": "Branch code and name are required"}, status=400)
    if Branch.objects.filter(code=code).exists():
        return JsonResponse({"error": f"Branch code {code} already exists"}, status=400)

    branch = Branch.objects.create(code=code, name=name, address=address)
    return JsonResponse({"id": str(branch.id), "code": branch.code, "name": branch.name}, status=201)


@_superuser_api_required
@require_http_methods(["POST"])
def create_pairing_code_api(request):
    payload = json.loads(request.body.decode("utf-8") or "{}")
    branch_id = str(payload.get("branchId", "")).strip()
    terminal_code = str(payload.get("terminalCode", "T01")).strip().upper()
    device_name = str(payload.get("deviceName", "Shop Tablet")).strip()

    branch = Branch.objects.filter(id=branch_id).first()
    if not branch:
        return JsonResponse({"error": "Branch not found"}, status=404)

    pairing = PairingCode.generate_for_branch(branch, terminal_code=terminal_code, device_name=device_name)
    return JsonResponse(
        {
            "code": pairing.code,
            "branchCode": branch.code,
            "terminalCode": pairing.terminal_code,
            "expiresAt": pairing.expires_at.isoformat(),
        },
        status=201,
    )


@_api_login_required
@require_http_methods(["POST"])
def upsert_product_api(request):
    return JsonResponse(
        {"error": "Online portal is read-only inside tenants. Manage catalog and prices from your POS tablet."},
        status=403,
    )


@_api_login_required
@require_GET
def download_cloud_backup_api(request, backup_id):
    membership = _membership_for(request)
    if not membership:
        return JsonResponse({"error": "No membership for this tenant"}, status=403)
    backup = TerminalDatabaseBackup.objects.select_related("branch", "terminal").filter(id=backup_id).first()
    if not backup:
        return JsonResponse({"error": "Backup not found"}, status=404)
    if membership.branch_code and backup.branch.code != membership.branch_code:
        return JsonResponse({"error": "Forbidden for this branch"}, status=403)
    if not backup.backup_file:
        return JsonResponse({"error": "Backup file missing on server"}, status=404)
    return FileResponse(
        backup.backup_file.open("rb"),
        as_attachment=True,
        filename=backup.file_name or f"freshstock_backup_{backup.id}.zip",
    )
