from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from tenants import views as tenant_views


def health_view(request):
    tenant = getattr(request, "tenant", None)
    return JsonResponse(
        {
            "ok": True,
            "service": "freshstock-portal",
            "schema": tenant.schema_name if tenant else "unknown",
        }
    )


urlpatterns = [
    path("health/", health_view, name="health"),
    path("admin/", admin.site.urls),
    path("sso/auth/", tenant_views.sso_tenant_login, name="sso_tenant_login"),
    path("api/v1/sync/", include("sync_gateway.urls")),
    path("", include("dashboard.urls")),
]
