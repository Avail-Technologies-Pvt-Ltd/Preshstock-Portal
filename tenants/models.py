from django.contrib.auth.models import User
from django.db import models
from django_tenants.models import DomainMixin, TenantMixin


class Company(TenantMixin):
    """
    Shared-schema Tenant model for FreshStock.
    Each company gets its own isolated PostgreSQL schema via django-tenants.
    """

    name = models.CharField(max_length=200)
    currency_code = models.CharField(max_length=10, default="USD")
    tax_number = models.CharField(max_length=64, blank=True, default="")
    receipt_footer = models.CharField(max_length=255, default="Thank you for your business!")
    is_active = models.BooleanField(default=True)
    created_on = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    auto_create_schema = True

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.schema_name})"


class Domain(DomainMixin):
    pass


class TenantMembership(models.Model):
    ROLE_CHOICES = [
        ("OWNER", "Company Owner (All Branches)"),
        ("MANAGER", "Branch Manager"),
        ("CASHIER", "Cashier"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tenant_memberships")
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="OWNER")
    branch_code = models.CharField(
        max_length=16,
        blank=True,
        default="",
        help_text="Optional branch code restriction for MANAGER role; blank = all branches.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("user", "company")]
        ordering = ["company__name"]

    def __str__(self):
        return f"{self.user.username} @ {self.company.schema_name} ({self.role})"
