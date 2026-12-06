import json
import re
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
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


@login_required
@require_http_methods(["POST"])
def create_company_api(request):
    payload = json.loads(request.body.decode("utf-8") or "{}")
    name = str(payload.get("name", "")).strip()
    slug = re.sub(r"[^a-z0-9_]", "", str(payload.get("schemaName", "")).strip().lower())
    currency = str(payload.get("currencyCode", "USD")).strip().upper() or "USD"

    if not name or not slug or slug in ("public", "www", "admin"):
        return JsonResponse({"error": "Valid company name and schema slug (a-z, 0-9) are required"}, status=400)
    if Company.objects.filter(schema_name=slug).exists():
        return JsonResponse({"error": f"Workspace '{slug}' already exists"}, status=400)

    company = Company.objects.create(schema_name=slug, name=name, currency_code=currency)
    base_domain = getattr(settings, "TENANT_BASE_DOMAIN", "localhost")
    primary_domain = f"{slug}.{base_domain}"
    Domain.objects.create(domain=primary_domain, tenant=company, is_primary=True)
    if base_domain != "localhost":
        Domain.objects.get_or_create(domain=f"{slug}.localhost", tenant=company, is_primary=False)

    TenantMembership.objects.create(user=request.user, company=company, role="OWNER")

    # Seed initial default branch in the newly created tenant PostgreSQL schema
    with schema_context(company.schema_name):
        from companies.models import Branch
        Branch.objects.create(code="BR01", name="Main Branch")

    return JsonResponse({"schemaName": company.schema_name, "domain": primary_domain}, status=201)
