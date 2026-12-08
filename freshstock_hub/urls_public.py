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
    path("sso/admin/", tenant_views.sso_admin_login, name="sso_admin_login"),
    path("", tenant_views.landing_page, name="landing_page"),
    path("download/apk/", tenant_views.download_apk_view, name="download_apk"),
    path("login/", tenant_views.public_login, name="public_login"),
    path("logout/", tenant_views.public_logout, name="public_logout"),
    path("workspaces/", tenant_views.workspaces_list, name="workspaces_list"),
    path("workspaces/select/<str:schema_name>/", tenant_views.select_workspace, name="select_workspace"),
    path("platform-admin/", tenant_views.platform_admin, name="platform_admin"),
    path("api/public/register-pos/", tenant_views.register_pos_api, name="register_pos_api"),
    path("api/public/companies/", tenant_views.create_company_api, name="create_company_api"),
    path("api/public/admin/overview/", tenant_views.admin_overview_api, name="admin_overview_api"),
    path("api/public/admin/tenants/<str:schema_name>/toggle/", tenant_views.admin_toggle_tenant_api, name="admin_toggle_tenant_api"),
    path("api/public/admin/tenants/<str:schema_name>/delete/", tenant_views.admin_delete_tenant_api, name="admin_delete_tenant_api"),
    path("api/public/admin/tenants/<str:schema_name>/subscription-keys/", tenant_views.admin_issue_subscription_key_api, name="admin_issue_subscription_key_api"),
    path("api/public/admin/tenants/<str:schema_name>/staff-otp/", tenant_views.admin_issue_staff_otp_api, name="admin_issue_staff_otp_api"),
    path("api/public/admin/tenants/<str:schema_name>/branches/", tenant_views.admin_create_branch_api, name="admin_create_branch_api"),
    path("api/public/admin/tenants/<str:schema_name>/branches/<str:branch_id>/toggle/", tenant_views.admin_toggle_branch_api, name="admin_toggle_branch_api"),
    path("api/public/admin/tenants/<str:schema_name>/pairing-codes/", tenant_views.admin_create_pairing_code_api, name="admin_create_pairing_code_api"),
    path("api/public/admin/releases/", tenant_views.admin_publish_release_api, name="admin_publish_release_api"),
    path("api/public/admin/users/", tenant_views.admin_create_user_api, name="admin_create_user_api"),
    path("api/public/admin/users/<int:user_id>/update/", tenant_views.admin_update_user_api, name="admin_update_user_api"),
    path("api/public/admin/users/<int:user_id>/memberships/", tenant_views.admin_upsert_membership_api, name="admin_upsert_membership_api"),
    path("api/public/admin/users/<int:user_id>/memberships/<str:schema_name>/delete/", tenant_views.admin_remove_membership_api, name="admin_remove_membership_api"),
]
