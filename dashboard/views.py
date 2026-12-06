import json
import logging
import uuid
from collections import defaultdict
from datetime import timedelta
from functools import wraps

logger = logging.getLogger(__name__)
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods
from catalog.models import Category, Product
from companies.models import Branch, PairingCode, Terminal
from sync_gateway.models import BranchStockValuation, DailySalesSummary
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

    summaries_list = list(summaries_qs)
    valuations_list = list(valuations_qs)

    net_sales = sum(_safe_int(s.net_sales_cents) for s in summaries_list)
    fifo_cogs = sum(_safe_int(s.fifo_cogs_cents) for s in summaries_list)
    gross_profit = sum(_safe_int(s.gross_profit_cents) for s in summaries_list)
    shrinkage_loss = sum(_safe_int(s.shrinkage_loss_cents) for s in summaries_list)
    customer_returns = sum(_safe_int(s.customer_returns_cents) for s in summaries_list)
    net_profit = sum(_effective_net_profit_cents(s) for s in summaries_list)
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

        bb = branch_buckets[s.branch.code]
        bb["branchName"] = s.branch.name
        bb["netSalesCents"] += _safe_int(s.net_sales_cents)
        bb["batchCostCents"] += _safe_int(s.fifo_cogs_cents)
        bb["shrinkageLossCents"] += _safe_int(s.shrinkage_loss_cents)
        bb["netProfitCents"] += s_net_profit
        bb["txCount"] += _safe_int(s.transaction_count)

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

    return JsonResponse(
        {
            "company": {
                "id": str(company.id),
                "schemaName": company.schema_name,
                "name": company.name,
                "currencyCode": company.currency_code,
            },
            "kpis": {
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
            },
            "analytics": {
                "days": days,
                "profitTrend": profit_trend,
                "categoryProfit": category_profit,
                "branchComparison": branch_comparison,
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
                    "stockCostValueCents": v.stock_cost_value,
                    "stockRetailValueCents": v.stock_retail_value,
                    "activeBatchCount": v.active_batch_count,
                    "isLowStock": v.qty_on_hand_milli <= low_stock_map.get(v.product_id, 0),
                }
                for v in valuations_list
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


@_api_login_required
@require_http_methods(["POST"])
def create_branch_api(request):
    membership = _membership_for(request)
    if not membership or membership.role != "OWNER":
        return JsonResponse({"error": "Only company owners can create branches"}, status=403)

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


@_api_login_required
@require_http_methods(["POST"])
def create_pairing_code_api(request):
    membership = _membership_for(request)
    if not membership:
        return JsonResponse({"error": "No tenant access"}, status=403)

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
    membership = _membership_for(request)
    if not membership:
        return JsonResponse({"error": "No tenant access"}, status=403)

    payload = json.loads(request.body.decode("utf-8") or "{}")
    product_id = payload.get("id")
    sku = str(payload.get("sku", "")).strip().upper()
    name = str(payload.get("name", "")).strip()
    description = str(payload.get("description", "")).strip()
    base_uom = str(payload.get("baseUom", "KG")).strip().upper()
    sell_price_cents = int(payload.get("sellPriceCents", 0))
    low_stock_base_qty = int(payload.get("lowStockBaseQty", 0))
    category_id = payload.get("categoryId") or None

    if not sku or not name or sell_price_cents < 0:
        return JsonResponse({"error": "Valid SKU, name, and price are required"}, status=400)
    if base_uom not in ("KG", "PIECE"):
        return JsonResponse({"error": "baseUom must be KG or PIECE"}, status=400)

    category = Category.objects.filter(id=category_id).first() if category_id else None

    if product_id:
        product = Product.objects.filter(id=product_id).first()
        if not product:
            return JsonResponse({"error": "Product not found"}, status=404)
        product.category = category
        product.sku = sku
        product.name = name
        product.description = description
        product.base_uom = base_uom
        product.sell_price_cents = sell_price_cents
        product.low_stock_base_qty = low_stock_base_qty
        product.save()
    else:
        if Product.objects.filter(sku=sku).exists():
            return JsonResponse({"error": f"SKU {sku} already exists"}, status=400)
        product = Product.objects.create(
            category=category,
            sku=sku,
            name=name,
            description=description,
            base_uom=base_uom,
            sell_price_cents=sell_price_cents,
            low_stock_base_qty=low_stock_base_qty,
        )

    return JsonResponse({"id": str(product.id), "sku": product.sku, "name": product.name}, status=201)
