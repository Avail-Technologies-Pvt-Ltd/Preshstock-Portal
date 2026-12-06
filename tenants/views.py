import json
import re
from functools import wraps
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods
from django_tenants.utils import schema_context
from .models import Company, Domain, TenantMembership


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
    return render(request, "tenants/landing.html")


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
            from companies.models import Branch, Terminal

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

        tenant_rows.append(
            {
                "id": str(comp.id),
                "schemaName": comp.schema_name,
                "name": comp.name,
                "currencyCode": comp.currency_code,
                "isActive": comp.is_active,
                "domain": _resolve_workspace_domain(request, comp),
                "branchCount": len(branches),
                "terminalCount": len(terminals),
                "memberCount": len(memberships_by_company.get(comp.id, [])),
                "branches": branches,
                "terminals": terminals,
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

    return JsonResponse({"tenants": tenant_rows, "users": user_rows})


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
        if target.id == request.user.id and not new_active:
            return JsonResponse({"error": "You cannot deactivate your own account"}, status=400)
        target.is_active = new_active
    if "isSuperuser" in payload:
        new_super = bool(payload["isSuperuser"])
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
    comp = Company.objects.exclude(schema_name="public").filter(schema_name=schema_name).first()
    if not comp:
        return JsonResponse({"error": "Tenant not found"}, status=404)

    if action == "remove":
        TenantMembership.objects.filter(user=target, company=comp).delete()
        return JsonResponse({"removed": True})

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
