import secrets
import uuid
from datetime import timedelta
from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone
from django_tenants.models import DomainMixin, TenantMixin


def _default_subscription_end():
    return timezone.now() + timedelta(days=30)


class Company(TenantMixin):
    """
    Shared-schema Tenant model for FreshStock.
    Each company gets its own isolated PostgreSQL schema via django-tenants.
    """

    name = models.CharField(max_length=200)
    currency_code = models.CharField(max_length=10, default="USD")
    tax_number = models.CharField(max_length=64, blank=True, default="")
    phone = models.CharField(max_length=64, blank=True, default="")
    receipt_footer = models.CharField(max_length=255, default="Thank you for your business!")
    subscription_ends_at = models.DateTimeField(null=True, blank=True, default=_default_subscription_end)
    grace_period_days = models.IntegerField(default=30)
    is_active = models.BooleanField(default=True)
    created_on = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    auto_create_schema = True

    class Meta:
        ordering = ["name"]

    def subscription_snapshot(self, now=None) -> dict:
        now = now or timezone.now()
        ends_at = self.subscription_ends_at or (self.created_on + timedelta(days=30) if self.created_on else now + timedelta(days=30))
        grace_days = max(0, int(self.grace_period_days or 30))
        grace_ends_at = ends_at + timedelta(days=grace_days)

        if not self.is_active:
            status = "READ_ONLY"
            is_read_only = True
        elif now <= ends_at:
            status = "ACTIVE"
            is_read_only = False
        elif now <= grace_ends_at:
            status = "GRACE"
            is_read_only = False
        else:
            status = "READ_ONLY"
            is_read_only = True

        days_remaining = max(0, int((ends_at - now).total_seconds() // 86400) + (1 if (ends_at - now).total_seconds() % 86400 > 0 and ends_at > now else 0)) if ends_at > now else 0
        grace_days_remaining = max(0, int((grace_ends_at - now).total_seconds() // 86400) + (1 if (grace_ends_at - now).total_seconds() % 86400 > 0 and grace_ends_at > now else 0)) if grace_ends_at > now else 0

        return {
            "status": status,
            "isReadOnly": is_read_only,
            "subscriptionEndsAt": ends_at.isoformat(),
            "subscriptionEndsAtMs": int(ends_at.timestamp() * 1000),
            "graceEndsAt": grace_ends_at.isoformat(),
            "graceEndsAtMs": int(grace_ends_at.timestamp() * 1000),
            "gracePeriodDays": grace_days,
            "daysRemaining": days_remaining,
            "graceDaysRemaining": grace_days_remaining,
        }

    def apply_subscription_days(self, duration_days: int, now=None):
        now = now or timezone.now()
        base = self.subscription_ends_at if self.subscription_ends_at and self.subscription_ends_at > now else now
        self.subscription_ends_at = base + timedelta(days=max(1, int(duration_days)))
        self.save(update_fields=["subscription_ends_at", "updated_at"])
        return self.subscription_ends_at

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


_FEATURED_TOKEN_NAMES = (
    "MONALISA",
    "GREENPAPER",
    "GHOSTTOWN",
    "BADLUCK",
    "LOVELANGUAGE",
    "SILVERFOX",
    "BLUEMOON",
    "IRONWOLF",
    "GOLDLEAF",
    "WILDFIRE",
    "REDSTONE",
    "NIGHTHAWK",
    "STARLIGHT",
    "ROYALCROWN",
    "BLACKPEARL",
    "THUNDERBIRD",
    "EMERALDCITY",
    "BRIGHTSTAR",
)

_TOKEN_PREFIX_WORDS = (
    "MONA", "GREEN", "GHOST", "BAD", "LOVE", "SILVER", "BLUE", "IRON", "GOLD", "WILD",
    "RED", "NIGHT", "STAR", "ROYAL", "BLACK", "PURE", "BRIGHT", "SWIFT", "CRIMSON",
    "VELVET", "SOLAR", "LUNAR", "THUNDER", "SHADOW", "DIAMOND", "FRESH", "PRIME",
)

_TOKEN_SUFFIX_WORDS = (
    "LISA", "PAPER", "TOWN", "LUCK", "LANGUAGE", "FOX", "MOON", "WOLF", "LEAF", "FIRE",
    "STONE", "HAWK", "LIGHT", "CROWN", "PEARL", "BIRD", "CITY", "STAR", "TIDE",
    "SKY", "WATER", "FLAME", "HEART", "EYE", "STORM", "GOLD", "CUT",
)


def _generate_key_code() -> str:
    """Generates memorable uppercase name/word subscription tokens (e.g. MONALISA, GREENPAPER)."""
    candidates = list(_FEATURED_TOKEN_NAMES)
    secrets.SystemRandom().shuffle(candidates)
    for name in candidates:
        if not SubscriptionKey.objects.filter(key_code=name).exists():
            return name
    for _ in range(40):
        name = f"{secrets.choice(_TOKEN_PREFIX_WORDS)}{secrets.choice(_TOKEN_SUFFIX_WORDS)}"
        if len(name) <= 32 and not SubscriptionKey.objects.filter(key_code=name).exists():
            return name
    suffix = secrets.randbelow(900) + 100
    return f"{secrets.choice(_TOKEN_PREFIX_WORDS)}{secrets.choice(_TOKEN_SUFFIX_WORDS)}{suffix}"[:32]


class SubscriptionKey(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="subscription_keys")
    key_code = models.CharField(max_length=32, unique=True, default=_generate_key_code)
    plan_label = models.CharField(max_length=64, default="Monthly")
    duration_days = models.IntegerField(default=30)
    notes = models.CharField(max_length=255, blank=True, default="")
    is_redeemed = models.BooleanField(default=False)
    redeemed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="issued_keys")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.key_code} ({self.company.schema_name} +{self.duration_days}d)"


class AppRelease(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version_name = models.CharField(max_length=32)
    version_code = models.IntegerField(default=1)
    whats_new = models.TextField(blank=True, default="")
    apk_file = models.FileField(upload_to="releases/", null=True, blank=True)
    download_url = models.CharField(max_length=500, blank=True, default="")
    is_latest = models.BooleanField(default=True)
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version_code", "-published_at"]

    def __str__(self):
        return f"v{self.version_name} ({self.version_code})"
