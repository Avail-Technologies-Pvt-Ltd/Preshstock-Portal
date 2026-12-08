import json
import os
import re
import secrets
from datetime import timedelta
from functools import wraps
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db import transaction
from django.http import FileResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods
from django_tenants.utils import schema_context
from .models import AppRelease, Company, Domain, SubscriptionKey, TenantMembership


_IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def _port_suffix(request) -> str:
    host = request.get_host()
    if ":" in host:
        port = host.split(":", 1)[1]
        return "" if port in ("80", "443") else f":{port}"
    if getattr(settings, "DEBUG", False):
        port = getattr(settings, "PLATFORM_PORT", None)
        return f":{port}" if port and str(port) not in ("80", "443") else ""
    return ""


def _resolve_workspace_domain(request, comp: Company) -> str:
    host_only = request.get_host().split(":", 1)[0].lower()
    if _IPV4_RE.fullmatch(host_only):
        return f"{comp.schema_name}.{host_only}.nip.io"
    if host_only.endswith(".nip.io"):
        ip_match = re.search(r"(\d{1,3}(?:\.\d{1,3}){3})\.nip\.io$", host_only)
        if ip_match:
            return f"{comp.schema_name}.{ip_match.group(1)}.nip.io"
    primary = Domain.objects.filter(tenant=comp, is_primary=True).first() or Domain.objects.filter(tenant=comp).first()
    return primary.domain if primary else f"{comp.schema_name}.localhost"


def generate_tenant_sso_token(user: User, tenant_schema: str) -> str:
    signer = TimestampSigner(salt="freshstock_tenant_sso")
    return signer.sign(f"{user.id}:{tenant_schema}")


def landing_page(request):
    releases = list(AppRelease.objects.all()[:10])
    latest_release = next((r for r in releases if r.is_latest), releases[0] if releases else None)
    static_apk = os.path.join(settings.BASE_DIR, "static", "downloads", "freshstock-pos-latest.apk")
    has_apk = bool(
        (latest_release and (latest_release.apk_file or latest_release.download_url))
        or os.path.exists(static_apk)
    )
    return render(
        request,
        "tenants/landing.html",
        {
            "releases": releases,
            "latest_release": latest_release,
            "has_apk": has_apk,
        },
    )


def download_apk_view(request):
    latest = AppRelease.objects.filter(is_latest=True).first() or AppRelease.objects.first()
    if latest and latest.apk_file:
        fname = f"FreshStock-POS-v{latest.version_name}.apk"
        return FileResponse(latest.apk_file.open("rb"), as_attachment=True, filename=fname)
    if latest and latest.download_url:
        return redirect(latest.download_url)

    static_apk = os.path.join(settings.BASE_DIR, "static", "downloads", "freshstock-pos-latest.apk")
    if os.path.exists(static_apk):
        ver = latest.version_name if latest else "latest"
        return FileResponse(open(static_apk, "rb"), as_attachment=True, filename=f"FreshStock-POS-v{ver}.apk")

    return JsonResponse({"error": "No Android APK release is currently uploaded."}, status=404)


def _unique_schema_slug(raw_val: str) -> str:
    base = re.sub(r"[^a-z0-9_]", "_", str(raw_val or "").strip().lower()).strip("_")
    base = re.sub(r"_+", "_", base)[:48]
    if not base or base in ("public", "www", "admin"):
        base = "butchery"
    candidate = base
    suffix = 2
    while Company.objects.filter(schema_name=candidate).exists():
        candidate = f"{base[:44]}_{suffix}"
        suffix += 1
    return candidate


@csrf_exempt
@require_http_methods(["POST"])
def register_pos_api(request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    company_name = str(payload.get("companyName", "")).strip()
    owner_first_name = str(payload.get("ownerFirstName", "")).strip()
    owner_last_name = str(payload.get("ownerLastName", "")).strip()
    owner_name = str(payload.get("ownerName", "")).strip() or f"{owner_first_name} {owner_last_name}".strip()
    if not owner_first_name and owner_name:
        parts = owner_name.split(None, 1)
        owner_first_name = parts[0]
        if not owner_last_name and len(parts) > 1:
            owner_last_name = parts[1]
    email = str(payload.get("email", "")).strip().lower()
    username = str(payload.get("username", "")).strip().lower() or email
    password = str(payload.get("password", ""))
    branch_code = re.sub(r"[^A-Z0-9_-]", "", str(payload.get("branchCode", "BR01")).strip().upper()) or "BR01"
    branch_name = str(payload.get("branchName", "Main Branch")).strip() or "Main Branch"
    branch_address = str(payload.get("branchAddress", "")).strip()[:255]
    receipt_footer = str(payload.get("receiptFooter", "")).strip()[:255] or "Thank you for your business!"
    currency = str(payload.get("currencyCode", "USD")).strip().upper() or "USD"
    phone = str(payload.get("phone", "")).strip()
    tax_number = str(payload.get("taxNumber", "")).strip()
    terminal_code = re.sub(r"[^A-Z0-9_-]", "", str(payload.get("terminalCode", "T01")).strip().upper()) or "T01"
    device_name = str(payload.get("deviceName", "Counter Tablet")).strip() or "Counter Tablet"

    if not company_name or not owner_name or not email:
        return JsonResponse({"error": "companyName, ownerName, and email are required"}, status=400)
    if len(password) < 4:
        return JsonResponse({"error": "password must be at least 4 characters"}, status=400)

    is_pbkdf2_payload = password.startswith("pbkdf2_sha256$")
    existing_user = User.objects.filter(email__iexact=email).first() or User.objects.filter(username__iexact=email).first()
    if existing_user and not existing_user.is_superuser:
        matches_existing = (existing_user.password == password) if is_pbkdf2_payload else existing_user.check_password(password)
        if not matches_existing:
            return JsonResponse(
                {"error": "An account with this email already exists on the Portal. Use your Portal password or a different email."},
                status=409,
            )

    raw_slug = str(payload.get("schemaName") or company_name)
    slug = _unique_schema_slug(raw_slug)
    trial_end = timezone.now() + timedelta(days=30)

    with transaction.atomic():
        company = Company.objects.create(
            schema_name=slug,
            name=company_name,
            currency_code=currency[:10],
            tax_number=tax_number[:64],
            phone=phone[:64],
            receipt_footer=receipt_footer,
            subscription_ends_at=trial_end,
            grace_period_days=30,
        )
        base_domain = getattr(settings, "TENANT_BASE_DOMAIN", "localhost")
        req_host_only = request.get_host().split(":", 1)[0].lower()
        if req_host_only.startswith("www."):
            req_host_only = req_host_only[4:]
        if base_domain == "localhost" and req_host_only and req_host_only != "localhost" and not _IPV4_RE.fullmatch(req_host_only):
            base_domain = req_host_only
        host_slug = slug.replace("_", "-")
        primary_domain = f"{host_slug}.{base_domain}"
        Domain.objects.create(domain=primary_domain, tenant=company, is_primary=True)
        if base_domain != "localhost":
            Domain.objects.get_or_create(domain=f"{host_slug}.localhost", tenant=company, is_primary=False)

        user = existing_user
        if not user:
            if is_pbkdf2_payload:
                user = User(
                    username=email,
                    email=email,
                    password=password,
                    first_name=owner_first_name or owner_name,
                    last_name=owner_last_name,
                )
                user.save()
            else:
                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=password,
                    first_name=owner_first_name or owner_name,
                    last_name=owner_last_name,
                )
        TenantMembership.objects.get_or_create(user=user, company=company, defaults={"role": "OWNER"})

    raw_token = secrets.token_urlsafe(32)
    with schema_context(company.schema_name):
        from catalog.models import Category
        from companies.models import Branch, TabletStaff, Terminal, hash_token

        branch = Branch.objects.create(
            code=branch_code[:16],
            name=branch_name[:200],
            address=branch_address,
            phone=phone[:80],
        )
        terminal = Terminal.objects.create(
            branch=branch,
            code=terminal_code[:16],
            device_name=device_name[:120],
            api_token_hash=hash_token(raw_token),
            last_seen_at=timezone.now(),
        )
        TabletStaff.objects.create(
            branch=branch,
            username=username[:80],
            full_name=owner_name[:150],
            role="OWNER",
            pin_hash=password[:128] if is_pbkdf2_payload else make_password(password),
            is_active=True,
            is_tenant_creator=True,
            portal_sync_enabled=True,
        )
        if Category.objects.count() == 0:
            for sort_idx, cat_name in enumerate(["Beef", "Pork", "Poultry", "Sausages & Deli", "Offals"], start=1):
                Category.objects.create(name=cat_name, sort_order=sort_idx)

    port_suffix = _port_suffix(request)
    scheme = "https" if request.is_secure() else request.scheme
    portal_url = f"{scheme}://{primary_domain}{port_suffix}"

    return JsonResponse(
        {
            "companyId": str(company.id),
            "companyName": company.name,
            "schemaName": company.schema_name,
            "domain": primary_domain,
            "portalUrl": portal_url,
            "currencyCode": company.currency_code,
            "branchId": str(branch.id),
            "branchCode": branch.code,
            "branchName": branch.name,
            "terminalId": str(terminal.id),
            "terminalCode": terminal.code,
            "deviceToken": raw_token,
            "subscription": company.subscription_snapshot(),
        },
        status=201,
    )


@require_http_methods(["GET", "POST"])
def public_login(request):
    if request.user.is_authenticated:
        return redirect("workspaces_list")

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
            login(request, user)
            return redirect("workspaces_list")
        error = "Invalid email or password."

    return render(request, "tenants/login.html", {"error": error})


@require_http_methods(["POST"])
def public_logout(request):
    logout(request)
    return redirect("public_login")


@login_required
def workspaces_list(request):
    if request.user.is_superuser:
        companies = Company.objects.exclude(schema_name="public").filter(is_active=True)
    else:
        company_ids = TenantMembership.objects.filter(
            user=request.user, is_active=True, company__is_active=True
        ).values_list("company_id", flat=True)
        companies = Company.objects.filter(id__in=company_ids).exclude(schema_name="public")

    items = []
    for comp in companies:
        items.append({"company": comp, "domain": _resolve_workspace_domain(request, comp)})

    return render(
        request,
        "tenants/workspaces.html",
        {"workspaces": items, "port_suffix": _port_suffix(request)},
    )


@login_required
def select_workspace(request, schema_name: str):
    company = Company.objects.filter(schema_name=schema_name, is_active=True).first()
    if not company or company.schema_name == "public":
        return redirect("workspaces_list")

    if not request.user.is_superuser:
        allowed = TenantMembership.objects.filter(user=request.user, company=company, is_active=True).exists()
        if not allowed:
            return redirect("workspaces_list")

    target_domain = _resolve_workspace_domain(request, company)
    token = generate_tenant_sso_token(request.user, company.schema_name)
    target_url = f"{request.scheme}://{target_domain}{_port_suffix(request)}/sso/auth/?token={token}"
    return redirect(target_url)


def sso_tenant_login(request):
    token = request.GET.get("token", "")
    if not token:
        return redirect("/login/")

    signer = TimestampSigner(salt="freshstock_tenant_sso")
    try:
        raw = signer.unsign(token, max_age=120)
        user_id_str, expected_schema = raw.split(":", 1)
        user_id = int(user_id_str)
    except (BadSignature, SignatureExpired, ValueError):
        return redirect("/login/")

    current_tenant = getattr(request, "tenant", None)
    if current_tenant and current_tenant.schema_name != expected_schema:
        return redirect("/login/")

    user = User.objects.filter(id=user_id, is_active=True).first()
    if not user:
        return redirect("/login/")

    if not user.is_superuser:
        has_access = TenantMembership.objects.filter(
            user=user, company__schema_name=expected_schema, is_active=True
        ).exists()
        if not has_access:
            return redirect("/login/")

    user.backend = "django.contrib.auth.backends.ModelBackend"
    login(request, user)

    response = render(
        request,
        "tenants/sso_transition.html",
        {"next_url": "/", "company": current_tenant, "user": user},
    )
    if request.session.session_key:
        response.set_cookie(
            settings.SESSION_COOKIE_NAME,
            request.session.session_key,
            max_age=settings.SESSION_COOKIE_AGE,
            path="/",
            httponly=True,
            samesite="Lax",
        )
    return response


def _superuser_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("public_login")
        if not request.user.is_superuser:
            return HttpResponseForbidden("Superuser access required.")
        return view_func(request, *args, **kwargs)

    return _wrapped


def _superuser_api_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Session expired. Please sign in again."}, status=401)
        if not request.user.is_superuser:
            return JsonResponse({"error": "Superuser privileges required."}, status=403)
        return view_func(request, *args, **kwargs)

    return _wrapped


def sso_admin_login(request):
    token = request.GET.get("token", "")
    if not token:
        return redirect("public_login")

    signer = TimestampSigner(salt="freshstock_admin_sso")
    try:
        user_id = int(signer.unsign(token, max_age=120))
    except (BadSignature, SignatureExpired, ValueError):
        return redirect("public_login")

    user = User.objects.filter(id=user_id, is_active=True, is_superuser=True).first()
    if not user:
        return redirect("public_login")

    user.backend = "django.contrib.auth.backends.ModelBackend"
    login(request, user)
    return redirect("platform_admin")


@_superuser_required
def platform_admin(request):
    return render(
        request,
        "tenants/platform_admin.html",
        {
            "port_suffix": _port_suffix(request),
            "platform_domain": getattr(settings, "PLATFORM_DOMAIN", "localhost"),
        },
    )


def _provision_company(name: str, raw_slug: str, currency: str, branch_code: str = "BR01", branch_name: str = "Main Branch"):
    slug = re.sub(r"[^a-z0-9_]", "", raw_slug.strip().lower())
    if not name or not slug or slug in ("public", "www", "admin"):
        return None, None, JsonResponse(
            {"error": "Valid company name and schema slug (a-z, 0-9, _) are required"}, status=400
        )
    if Company.objects.filter(schema_name=slug).exists():
        return None, None, JsonResponse({"error": f"Workspace '{slug}' already exists"}, status=400)

    company = Company.objects.create(schema_name=slug, name=name, currency_code=currency or "USD")
    base_domain = getattr(settings, "TENANT_BASE_DOMAIN", "localhost")
    primary_domain = f"{slug}.{base_domain}"
    Domain.objects.create(domain=primary_domain, tenant=company, is_primary=True)
    if base_domain != "localhost":
        Domain.objects.get_or_create(domain=f"{slug}.localhost", tenant=company, is_primary=False)

    with schema_context(company.schema_name):
        from companies.models import Branch

        Branch.objects.create(
            code=(branch_code or "BR01").strip().upper(),
            name=(branch_name or "Main Branch").strip(),
        )
    return company, primary_domain, None


@_superuser_api_required
@require_http_methods(["POST"])
def create_company_api(request):
    payload = json.loads(request.body.decode("utf-8") or "{}")
    name = str(payload.get("name", "")).strip()
    raw_slug = str(payload.get("schemaName", ""))
    currency = str(payload.get("currencyCode", "USD")).strip().upper() or "USD"
    branch_code = str(payload.get("branchCode", "BR01")).strip().upper() or "BR01"
    branch_name = str(payload.get("branchName", "Main Branch")).strip() or "Main Branch"

    company, primary_domain, err_res = _provision_company(name, raw_slug, currency, branch_code, branch_name)
    if err_res:
        return err_res

    TenantMembership.objects.get_or_create(user=request.user, company=company, defaults={"role": "OWNER"})
    return JsonResponse({"schemaName": company.schema_name, "domain": primary_domain}, status=201)


@_superuser_api_required
@require_GET
def admin_overview_api(request):
    companies = Company.objects.exclude(schema_name="public").order_by("name")
    memberships_by_company = {}
    for m in TenantMembership.objects.select_related("user", "company").all():
        memberships_by_company.setdefault(m.company_id, []).append(m)

    tenant_rows = []
    for comp in companies:
        with schema_context(comp.schema_name):
            from companies.models import Branch, TabletStaff, Terminal

            branches = [
                {
                    "id": str(b.id),
                    "code": b.code,
                    "name": b.name,
                    "address": b.address,
                    "phone": b.phone,
                    "isActive": b.is_active,
                }
                for b in Branch.objects.order_by("code")
            ]
            terminals = [
                {
                    "id": str(t.id),
                    "branchCode": t.branch.code,
                    "branchName": t.branch.name,
                    "code": t.code,
                    "deviceName": t.device_name,
                    "lastSeenAt": t.last_seen_at.isoformat() if t.last_seen_at else None,
                }
                for t in Terminal.objects.select_related("branch").order_by("branch__code", "code")
            ]
            now_dt = timezone.now()
            tablet_staff = [
                {
                    "id": str(s.id),
                    "externalId": s.external_id,
                    "username": s.username,
                    "fullName": s.full_name,
                    "role": s.role,
                    "branchCode": s.branch.code if s.branch else "",
                    "isActive": s.is_active,
                    "portalSyncEnabled": s.portal_sync_enabled,
                    "mustChangePassword": s.must_change_password,
                    "otpPending": bool(s.must_change_password and s.otp_code and s.otp_expires_at and s.otp_expires_at > now_dt),
                }
                for s in TabletStaff.objects.select_related("branch").order_by("full_name")
            ]

        tenant_rows.append(
            {
                "id": str(comp.id),
                "schemaName": comp.schema_name,
                "name": comp.name,
                "currencyCode": comp.currency_code,
                "phone": comp.phone,
                "isActive": comp.is_active,
                "domain": _resolve_workspace_domain(request, comp),
                "subscription": comp.subscription_snapshot(),
                "subscriptionKeys": [
                    {
                        "id": str(k.id),
                        "keyCode": k.key_code,
                        "planLabel": k.plan_label,
                        "durationDays": k.duration_days,
                        "notes": k.notes,
                        "isRedeemed": k.is_redeemed,
                        "redeemedAt": k.redeemed_at.isoformat() if k.redeemed_at else None,
                        "createdAt": k.created_at.isoformat(),
                    }
                    for k in comp.subscription_keys.all()[:15]
                ],
                "branchCount": len(branches),
                "terminalCount": len(terminals),
                "memberCount": len(memberships_by_company.get(comp.id, [])),
                "branches": branches,
                "terminals": terminals,
                "tabletStaff": tablet_staff,
            }
        )

    users = User.objects.prefetch_related("tenant_memberships__company").order_by("-is_superuser", "username")
    user_rows = [
        {
            "id": u.id,
            "username": u.username,
            "email": u.email or u.username,
            "fullName": f"{u.first_name} {u.last_name}".strip(),
            "isSuperuser": u.is_superuser,
            "isActive": u.is_active,
            "memberships": [
                {
                    "id": m.id,
                    "schemaName": m.company.schema_name,
                    "companyName": m.company.name,
                    "role": m.role,
                    "branchCode": m.branch_code,
                    "isActive": m.is_active,
                }
                for m in u.tenant_memberships.all()
                if m.company.schema_name != "public"
            ],
        }
        for u in users
    ]

    releases = [
        {
            "id": str(r.id),
            "versionName": r.version_name,
            "versionCode": r.version_code,
            "whatsNew": r.whats_new,
            "hasApkFile": bool(r.apk_file),
            "downloadUrl": r.download_url,
            "isLatest": r.is_latest,
            "publishedAt": r.published_at.isoformat(),
        }
        for r in AppRelease.objects.all()[:20]
    ]

    return JsonResponse({"tenants": tenant_rows, "users": user_rows, "releases": releases})


@_superuser_api_required
@require_http_methods(["POST"])
def admin_toggle_tenant_api(request, schema_name: str):
    comp = Company.objects.exclude(schema_name="public").filter(schema_name=schema_name).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)
    comp.is_active = not comp.is_active
    comp.save(update_fields=["is_active", "updated_at"])
    return JsonResponse({"schemaName": comp.schema_name, "isActive": comp.is_active})


@_superuser_api_required
@require_http_methods(["POST", "DELETE"])
def admin_delete_tenant_api(request, schema_name: str):
    clean_schema = str(schema_name or "").strip()
    if not clean_schema or clean_schema.lower() == "public":
        return JsonResponse({"error": "Cannot delete the public tenant schema"}, status=400)
    comp = Company.objects.exclude(schema_name="public").filter(schema_name=clean_schema).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)
    comp_name = comp.name
    comp_schema = comp.schema_name
    with schema_context("public"):
        comp.delete(force_drop=True)
    return JsonResponse({"deleted": True, "schemaName": comp_schema, "name": comp_name})


@_superuser_api_required
@require_http_methods(["POST"])
def admin_create_branch_api(request, schema_name: str):
    comp = Company.objects.exclude(schema_name="public").filter(schema_name=schema_name).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)

    payload = json.loads(request.body.decode("utf-8") or "{}")
    code = str(payload.get("code", "")).strip().upper()
    name = str(payload.get("name", "")).strip()
    address = str(payload.get("address", "")).strip()
    phone = str(payload.get("phone", "")).strip()

    if not code or not name:
        return JsonResponse({"error": "Branch code and name are required"}, status=400)

    with schema_context(comp.schema_name):
        from companies.models import Branch

        if Branch.objects.filter(code=code).exists():
            return JsonResponse({"error": f"Branch code {code} already exists in {comp.schema_name}"}, status=400)
        branch = Branch.objects.create(code=code, name=name, address=address, phone=phone)
        return JsonResponse({"id": str(branch.id), "code": branch.code, "name": branch.name}, status=201)


@_superuser_api_required
@require_http_methods(["POST"])
def admin_toggle_branch_api(request, schema_name: str, branch_id: str):
    comp = Company.objects.exclude(schema_name="public").filter(schema_name=schema_name).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)
    with schema_context(comp.schema_name):
        from companies.models import Branch

        branch = Branch.objects.filter(id=branch_id).first()
        if not branch:
            return JsonResponse({"error": "Branch not found"}, status=404)
        branch.is_active = not branch.is_active
        branch.save(update_fields=["is_active"])
        return JsonResponse({"id": str(branch.id), "code": branch.code, "isActive": branch.is_active})


@_superuser_api_required
@require_http_methods(["POST"])
def admin_create_pairing_code_api(request, schema_name: str):
    comp = Company.objects.exclude(schema_name="public").filter(schema_name=schema_name).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)

    payload = json.loads(request.body.decode("utf-8") or "{}")
    branch_id = str(payload.get("branchId", "")).strip()
    terminal_code = str(payload.get("terminalCode", "T01")).strip().upper() or "T01"
    device_name = str(payload.get("deviceName", "Shop Tablet")).strip() or "Shop Tablet"

    with schema_context(comp.schema_name):
        from companies.models import Branch, PairingCode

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


@_superuser_api_required
@require_http_methods(["POST"])
def admin_create_user_api(request):
    payload = json.loads(request.body.decode("utf-8") or "{}")
    email = str(payload.get("email", "")).strip().lower()
    full_name = str(payload.get("fullName", "")).strip()
    password = str(payload.get("password", ""))
    is_superuser = bool(payload.get("isSuperuser", False))
    schema_name = str(payload.get("schemaName", "")).strip()
    role = str(payload.get("role", "OWNER")).strip().upper()
    branch_code = str(payload.get("branchCode", "")).strip().upper()

    if not email or "@" not in email:
        return JsonResponse({"error": "A valid email address is required"}, status=400)
    if len(password) < 6:
        return JsonResponse({"error": "Password must be at least 6 characters"}, status=400)
    if User.objects.filter(username__iexact=email).exists():
        return JsonResponse({"error": f"User '{email}' already exists"}, status=400)
    if role not in ("OWNER", "MANAGER", "CASHIER"):
        return JsonResponse({"error": "Role must be OWNER, MANAGER, or CASHIER"}, status=400)

    user = User.objects.create_user(
        username=email,
        email=email,
        password=password,
        first_name=full_name,
        is_superuser=is_superuser,
        is_staff=is_superuser,
    )

    if schema_name:
        comp = Company.objects.exclude(schema_name="public").filter(schema_name=schema_name).first()
        if not comp:
            return JsonResponse({"error": f"Tenant '{schema_name}' not found"}, status=404)
        TenantMembership.objects.create(
            user=user,
            company=comp,
            role=role,
            branch_code=branch_code if role == "MANAGER" else "",
        )

    return JsonResponse({"id": user.id, "email": user.email, "isSuperuser": user.is_superuser}, status=201)


@_superuser_api_required
@require_http_methods(["POST"])
def admin_update_user_api(request, user_id: int):
    target = User.objects.filter(id=user_id).first()
    if not target:
        return JsonResponse({"error": "User not found"}, status=404)

    payload = json.loads(request.body.decode("utf-8") or "{}")
    if "isActive" in payload:
        new_active = bool(payload["isActive"])
        if target.email.lower() in ("info@avail.co.zw", "info@freshstock.co.zw") and not new_active:
            return JsonResponse({"error": "System recovery account cannot be deactivated"}, status=400)
        if target.id == request.user.id and not new_active:
            return JsonResponse({"error": "You cannot deactivate your own account"}, status=400)
        target.is_active = new_active
    if "isSuperuser" in payload:
        new_super = bool(payload["isSuperuser"])
        if target.email.lower() in ("info@avail.co.zw", "info@freshstock.co.zw") and not new_super:
            return JsonResponse({"error": "System recovery account must remain a superuser"}, status=400)
        if target.id == request.user.id and not new_super:
            return JsonResponse({"error": "You cannot remove your own superuser privileges"}, status=400)
        target.is_superuser = new_super
        target.is_staff = new_super
    if "fullName" in payload:
        target.first_name = str(payload["fullName"]).strip()
    if payload.get("newPassword"):
        pwd = str(payload["newPassword"])
        if len(pwd) < 6:
            return JsonResponse({"error": "Password must be at least 6 characters"}, status=400)
        target.set_password(pwd)

    target.save()
    return JsonResponse(
        {
            "id": target.id,
            "isActive": target.is_active,
            "isSuperuser": target.is_superuser,
            "fullName": target.first_name,
        }
    )


@_superuser_api_required
@require_http_methods(["POST"])
def admin_upsert_membership_api(request, user_id: int):
    target = User.objects.filter(id=user_id).first()
    if not target:
        return JsonResponse({"error": "User not found"}, status=404)

    payload = json.loads(request.body.decode("utf-8") or "{}")
    schema_name = str(payload.get("schemaName", "")).strip()
    action = str(payload.get("action", "upsert")).strip().lower()

    if action == "remove_all":
        deleted_count, _ = TenantMembership.objects.filter(user=target).exclude(company__schema_name="public").delete()
        return JsonResponse({"removed": True, "userId": target.id, "schemaName": "__ALL__", "removedCount": deleted_count})

    comp = Company.objects.exclude(schema_name="public").filter(schema_name=schema_name).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)

    if action == "remove":
        deleted_count, _ = TenantMembership.objects.filter(user=target, company=comp).delete()
        return JsonResponse({"removed": True, "userId": target.id, "schemaName": comp.schema_name, "removedCount": deleted_count})

    role = str(payload.get("role", "OWNER")).strip().upper()
    branch_code = str(payload.get("branchCode", "")).strip().upper()
    if role not in ("OWNER", "MANAGER", "CASHIER"):
        return JsonResponse({"error": "Role must be OWNER, MANAGER, or CASHIER"}, status=400)

    membership, _created = TenantMembership.objects.update_or_create(
        user=target,
        company=comp,
        defaults={
            "role": role,
            "branch_code": branch_code if role == "MANAGER" else "",
            "is_active": True,
        },
    )
    return JsonResponse(
        {
            "id": membership.id,
            "schemaName": comp.schema_name,
            "role": membership.role,
            "branchCode": membership.branch_code,
        }
    )


@_superuser_api_required
@require_http_methods(["POST", "DELETE"])
def admin_remove_membership_api(request, user_id: int, schema_name: str):
    target = User.objects.filter(id=user_id).first()
    if not target:
        return JsonResponse({"error": "User not found"}, status=404)
    clean_schema = str(schema_name or "").strip()
    if not clean_schema or clean_schema.lower() == "public":
        return JsonResponse({"error": "Invalid tenant schema"}, status=400)
    comp = Company.objects.exclude(schema_name="public").filter(schema_name=clean_schema).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)
    deleted_count, _ = TenantMembership.objects.filter(user=target, company=comp).delete()
    return JsonResponse(
        {
            "removed": True,
            "userId": target.id,
            "schemaName": comp.schema_name,
            "removedCount": deleted_count,
        }
    )


@_superuser_api_required
@require_http_methods(["POST"])
def admin_issue_staff_otp_api(request, schema_name: str):
    comp = Company.objects.exclude(schema_name="public").filter(schema_name=schema_name).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)

    payload = json.loads(request.body.decode("utf-8") or "{}")
    staff_id = str(payload.get("staffId") or "").strip()
    username = str(payload.get("username") or "").strip().lower()
    full_name = str(payload.get("fullName") or "").strip()
    create_if_missing = bool(payload.get("createIfMissing", False))

    if not staff_id and not username:
        return JsonResponse({"error": "Select a user or enter a username"}, status=400)
    if username in ("info@avail.co.zw", "info@freshstock.co.zw"):
        return JsonResponse({"error": "System recovery account uses built-in credentials"}, status=400)

    otp_code = f"{secrets.randbelow(900000) + 100000}"
    expires_at = timezone.now() + timedelta(hours=24)

    with schema_context(comp.schema_name):
        from companies.models import Branch, TabletStaff

        staff = None
        if staff_id:
            staff = TabletStaff.objects.filter(id=staff_id).first()
        if not staff and username:
            staff = TabletStaff.objects.filter(username__iexact=username).first()

        if not staff:
            if not create_if_missing or not username:
                return JsonResponse({"error": "POS user not found in tenant"}, status=404)
            default_branch = Branch.objects.order_by("code").first()
            staff = TabletStaff.objects.create(
                branch=default_branch,
                username=username[:80],
                full_name=(full_name or username)[:150],
                role="TELLER",
                pin_hash=otp_code,
                is_active=True,
                portal_sync_enabled=True,
                must_change_password=True,
                otp_code=otp_code,
                otp_expires_at=expires_at,
            )
        else:
            staff.otp_code = otp_code
            staff.otp_expires_at = expires_at
            staff.must_change_password = True
            staff.is_active = True
            staff.portal_sync_enabled = True
            staff.save()

        return JsonResponse(
            {
                "id": str(staff.id),
                "username": staff.username,
                "fullName": staff.full_name,
                "role": staff.role,
                "otpCode": otp_code,
                "expiresAt": expires_at.isoformat(),
            },
            status=200,
        )


@_superuser_api_required
@require_http_methods(["POST"])
def admin_issue_subscription_key_api(request, schema_name: str):
    comp = Company.objects.exclude(schema_name="public").filter(schema_name=schema_name).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)

    payload = json.loads(request.body.decode("utf-8") or "{}")
    try:
        duration_days = int(payload.get("durationDays", 30))
    except (TypeError, ValueError):
        return JsonResponse({"error": "durationDays must be a valid integer"}, status=400)
    if duration_days < 1 or duration_days > 3650:
        return JsonResponse({"error": "durationDays must be between 1 and 3650"}, status=400)

    plan_label = str(payload.get("planLabel") or ("Annual" if duration_days >= 360 else "Monthly")).strip()[:64]
    notes = str(payload.get("notes", "")).strip()[:255]
    apply_now = bool(payload.get("applyNow", True))

    with transaction.atomic():
        key = SubscriptionKey.objects.create(
            company=comp,
            plan_label=plan_label,
            duration_days=duration_days,
            notes=notes,
            is_redeemed=apply_now,
            redeemed_at=timezone.now() if apply_now else None,
            created_by=request.user,
        )
        if apply_now:
            comp.apply_subscription_days(duration_days)

    return JsonResponse(
        {
            "id": str(key.id),
            "keyCode": key.key_code,
            "planLabel": key.plan_label,
            "durationDays": key.duration_days,
            "isRedeemed": key.is_redeemed,
            "subscription": comp.subscription_snapshot(),
        },
        status=201,
    )


@_superuser_api_required
@require_http_methods(["POST"])
def admin_publish_release_api(request):
    if request.content_type and "multipart/form-data" in request.content_type:
        version_name = str(request.POST.get("versionName", "")).strip()
        raw_code = request.POST.get("versionCode", "1")
        whats_new = str(request.POST.get("whatsNew", "")).strip()
        download_url = str(request.POST.get("downloadUrl", "")).strip()
        is_latest = str(request.POST.get("isLatest", "true")).lower() in ("true", "1", "yes", "on")
        apk_file = request.FILES.get("apkFile")
    else:
        payload = json.loads(request.body.decode("utf-8") or "{}")
        version_name = str(payload.get("versionName", "")).strip()
        raw_code = payload.get("versionCode", 1)
        whats_new = str(payload.get("whatsNew", "")).strip()
        download_url = str(payload.get("downloadUrl", "")).strip()
        is_latest = bool(payload.get("isLatest", True))
        apk_file = None

    if not version_name:
        return JsonResponse({"error": "versionName is required (e.g. 1.0.23)"}, status=400)
    try:
        version_code = max(1, int(raw_code))
    except (TypeError, ValueError):
        return JsonResponse({"error": "versionCode must be an integer"}, status=400)

    with transaction.atomic():
        if is_latest:
            AppRelease.objects.filter(is_latest=True).update(is_latest=False)
        rel = AppRelease.objects.create(
            version_name=version_name[:32],
            version_code=version_code,
            whats_new=whats_new,
            apk_file=apk_file,
            download_url=download_url[:500],
            is_latest=is_latest,
        )

    return JsonResponse(
        {
            "id": str(rel.id),
            "versionName": rel.version_name,
            "versionCode": rel.version_code,
            "isLatest": rel.is_latest,
        },
        status=201,
    )
