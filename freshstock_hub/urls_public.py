from django.contrib import admin
from django.http import JsonResponse
from django.urls import path
from tenants import views as tenant_views


def health_view(_request):
    return JsonResponse({"ok": True, "service": "freshstock-portal", "schema": "public"})


urlpatterns = [
    path("health/", health_view, name="health"),
    path("admin/", admin.site.urls),
    path("sso/auth/", tenant_views.sso_tenant_login, name="sso_tenant_login"),
    path("", tenant_views.workspaces_list, name="workspaces_list"),
    path("login/", tenant_views.public_login, name="public_login"),
    path("logout/", tenant_views.public_logout, name="public_logout"),
    path("workspaces/", tenant_views.workspaces_list, name="workspaces_list_alt"),
    path("workspaces/select/<str:schema_name>/", tenant_views.select_workspace, name="select_workspace"),
    path("api/public/companies/", tenant_views.create_company_api, name="create_company_api"),
]
