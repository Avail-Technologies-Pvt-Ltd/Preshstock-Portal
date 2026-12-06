import re
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.db import connection
from django.http import HttpResponseNotFound
from django.shortcuts import redirect
from django.urls import set_urlconf
from django_tenants.middleware.main import TenantMainMiddleware
from django_tenants.utils import get_tenant_domain_model, get_tenant_model

_IPV4_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
_NIP_TENANT_RE = re.compile(r"^([a-z0-9_-]+)\.(\d{1,3}(?:\.\d{1,3}){3})\.nip\.io$")


class FreshStockTenantMiddleware(TenantMainMiddleware):
    """
    Resolves tenants via subdomain (e.g. primecuts.localhost, primecuts.freshstock.co.zw,
    or primecuts.<ip>.nip.io) and reserves the root host / bare IP for the public workspace portal.
    """

    def process_request(self, request):
        connection.set_schema_to_public()
        try:
            hostname = self.hostname_from_request(request)
        except DisallowedHost:
            return HttpResponseNotFound()

        domain_model = get_tenant_domain_model()
        tenant_model = get_tenant_model()

        base_domain = getattr(settings, "TENANT_BASE_DOMAIN", "freshstock.co.zw")
        public_hosts = {
            "localhost",
            "127.0.0.1",
            "web",
            "freshstock.co.zw",
            "www.freshstock.co.zw",
            base_domain,
            f"www.{base_domain}",
        }
        is_nip_public = bool(re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}\.nip\.io", hostname))
        if hostname in public_hosts or bool(_IPV4_RE.fullmatch(hostname)) or is_nip_public:
            try:
                public_tenant = self.get_tenant(domain_model, hostname)
            except domain_model.DoesNotExist:
                try:
                    public_tenant = self.get_tenant(domain_model, "localhost")
                except domain_model.DoesNotExist:
                    public_tenant = tenant_model.objects.filter(schema_name="public").first()

            if public_tenant:
                public_tenant.domain_url = hostname
                request.tenant = public_tenant
                connection.set_tenant(request.tenant)
                if hasattr(settings, "PUBLIC_SCHEMA_URLCONF"):
                    request.urlconf = settings.PUBLIC_SCHEMA_URLCONF
                    set_urlconf(request.urlconf)
                return None

        nip_match = _NIP_TENANT_RE.fullmatch(hostname)
        if nip_match:
            schema_candidate = nip_match.group(1)
            tenant = tenant_model.objects.filter(schema_name=schema_candidate, is_active=True).exclude(schema_name="public").first()
            if tenant:
                tenant.domain_url = hostname
                request.tenant = tenant
                connection.set_tenant(request.tenant)
                request.urlconf = settings.ROOT_URLCONF
                set_urlconf(settings.ROOT_URLCONF)
                return None

        try:
            tenant = self.get_tenant(domain_model, hostname)
        except domain_model.DoesNotExist:
            return self.no_tenant_found(request, hostname)

        tenant.domain_url = hostname
        request.tenant = tenant
        connection.set_tenant(request.tenant)
        if tenant.schema_name == "public" and hasattr(settings, "PUBLIC_SCHEMA_URLCONF"):
            request.urlconf = settings.PUBLIC_SCHEMA_URLCONF
        else:
            request.urlconf = settings.ROOT_URLCONF
        set_urlconf(request.urlconf)


class HostNormalizationMiddleware:
    """Redirects 127.0.0.1 to localhost so cross-subdomain SSO links work cleanly."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host_header = request.get_host().split(":")[0]
        if host_header == "127.0.0.1" and not request.path.startswith("/health"):
            port = request.get_port() if hasattr(request, "get_port") else ""
            port_suffix = f":{port}" if port and port not in ("80", "443") else ""
            target_domain = getattr(settings, "PLATFORM_DOMAIN", "localhost")
            return redirect(f"{request.scheme}://{target_domain}{port_suffix}{request.get_full_path()}")
        return self.get_response(request)
