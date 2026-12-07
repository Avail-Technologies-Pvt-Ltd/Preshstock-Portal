import hashlib
import secrets
import uuid
from django.db import models
from django.utils import timezone


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class Branch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=255, blank=True, default="")
    phone = models.CharField(max_length=80, blank=True, default="")
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} ({self.name})"


class Terminal(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="terminals")
    code = models.CharField(max_length=16)
    device_name = models.CharField(max_length=120)
    api_token_hash = models.CharField(max_length=64, db_index=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("branch", "code")]
        ordering = ["code"]

    def __str__(self):
        return f"{self.branch.code}-{self.code} ({self.device_name})"


class PairingCode(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="pairing_codes")
    code = models.CharField(max_length=12, unique=True)
    terminal_code = models.CharField(max_length=16)
    device_name = models.CharField(max_length=120, default="Shop Tablet")
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def generate_for_branch(cls, branch: Branch, terminal_code: str, device_name: str):
        raw_code = secrets.token_hex(3).upper()
        return cls.objects.create(
            branch=branch,
            code=raw_code,
            terminal_code=terminal_code.upper(),
            device_name=device_name,
            expires_at=timezone.now() + timezone.timedelta(minutes=30),
        )


class TabletStaff(models.Model):
    """Offline tablet staff PINs managed inside the tenant schema."""

    ROLE_CHOICES = [
        ("SYSTEM_ADMIN", "System Admin"),
        ("OWNER", "Owner"),
        ("BRANCH_MANAGER", "Branch Manager"),
        ("MANAGER", "Manager"),
        ("SUPERVISOR", "Supervisor"),
        ("TELLER", "Teller / Cashier"),
        ("CASHIER", "Cashier"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.SET_NULL, null=True, blank=True)
    external_id = models.CharField(max_length=120, blank=True, default="", db_index=True)
    username = models.CharField(max_length=80, blank=True, default="")
    full_name = models.CharField(max_length=150)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="CASHIER")
    pin_hash = models.CharField(max_length=128, default="1234")
    is_active = models.BooleanField(default=True)
    is_tenant_creator = models.BooleanField(default=False)
    portal_sync_enabled = models.BooleanField(default=True)
    must_change_password = models.BooleanField(default=False)
    otp_code = models.CharField(max_length=24, blank=True, default="")
    otp_expires_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.role})"
