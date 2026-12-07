from django.urls import path
from . import views

urlpatterns = [
    path("", views.home_view, name="dashboard-home"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("api/portal/overview/", views.portal_overview_api, name="portal-overview-api"),
    path("api/portal/branches/", views.create_branch_api, name="portal-create-branch"),
    path("api/portal/pairing-codes/", views.create_pairing_code_api, name="portal-create-pairing-code"),
    path("api/portal/products/", views.upsert_product_api, name="portal-upsert-product"),
    path("api/portal/backups/<uuid:backup_id>/download/", views.download_cloud_backup_api, name="portal-download-cloud-backup"),
]
