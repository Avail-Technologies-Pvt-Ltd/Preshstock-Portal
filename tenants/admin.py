from django.contrib import admin, messages
from django_tenants.utils import schema_context
from .models import Company, Domain, TenantMembership


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("name", "schema_name", "currency_code", "is_active", "created_on")
    search_fields = ("name", "schema_name")

    def delete_model(self, request, obj):
        if obj.schema_name == "public":
            self.message_user(request, "Cannot delete the public tenant schema.", level=messages.ERROR)
            return
        with schema_context("public"):
            obj.delete(force_drop=True)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            if obj.schema_name == "public":
                self.message_user(request, "Skipped deleting the public tenant schema.", level=messages.WARNING)
                continue
            with schema_context("public"):
                obj.delete(force_drop=True)


@admin.register(Domain)
class DomainAdmin(admin.ModelAdmin):
    list_display = ("domain", "tenant", "is_primary")
    search_fields = ("domain", "tenant__name", "tenant__schema_name")


@admin.register(TenantMembership)
class TenantMembershipAdmin(admin.ModelAdmin):
    list_display = ("user", "company", "role", "branch_code", "is_active")
    list_filter = ("role", "is_active", "company")
    search_fields = ("user__username", "user__email", "company__name", "company__schema_name")
