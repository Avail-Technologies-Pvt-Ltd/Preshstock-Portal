import os
import uuid
from django.db import models
from companies.models import Branch, Terminal


class DailySalesSummary(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="daily_summaries")
    terminal = models.ForeignKey(Terminal, on_delete=models.CASCADE, related_name="daily_summaries")
    business_date = models.DateField()
    transaction_count = models.IntegerField(default=0)
    void_count = models.IntegerField(default=0)
    gross_sales_cents = models.BigIntegerField(default=0)
    discount_cents = models.BigIntegerField(default=0)
    tax_cents = models.BigIntegerField(default=0)
    net_sales_cents = models.BigIntegerField(default=0)
    fifo_cogs_cents = models.BigIntegerField(default=0)
    gross_profit_cents = models.BigIntegerField(default=0)
    shrinkage_loss_cents = models.BigIntegerField(default=0)
    customer_returns_cents = models.BigIntegerField(default=0)
    net_profit_cents = models.BigIntegerField(null=True, blank=True)
    payment_breakdown = models.JSONField(default=dict)
    category_breakdown = models.JSONField(default=list)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("branch", "terminal", "business_date")]
        ordering = ["-business_date", "branch__code"]


class ShiftSummary(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="shift_summaries")
    terminal = models.ForeignKey(Terminal, on_delete=models.CASCADE, related_name="shift_summaries")
    shift_id = models.CharField(max_length=64)
    cashier_name = models.CharField(max_length=150)
    opening_float_cents = models.BigIntegerField(default=0)
    expected_cash_cents = models.BigIntegerField(default=0)
    counted_cash_cents = models.BigIntegerField(default=0)
    opened_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("branch", "terminal", "shift_id")]
        ordering = ["-opened_at"]


class BranchStockValuation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="stock_valuations")
    product_id = models.CharField(max_length=64)
    product_name = models.CharField(max_length=200)
    product_description = models.TextField(blank=True, default="")
    base_uom = models.CharField(max_length=16, default="KG")
    qty_on_hand_milli = models.BigIntegerField(default=0)
    stock_cost_value = models.BigIntegerField(default=0)
    stock_retail_value = models.BigIntegerField(default=0)
    active_batch_count = models.IntegerField(default=0)
    low_stock_base_qty = models.BigIntegerField(default=0)
    as_of_timestamp = models.DateTimeField()
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("branch", "product_id")]
        ordering = ["branch__code", "product_name"]


class SyncedBatchAlert(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="batch_alerts")
    batch_id = models.CharField(max_length=96)
    product_id = models.CharField(max_length=64)
    product_name = models.CharField(max_length=200)
    batch_code = models.CharField(max_length=80)
    base_uom = models.CharField(max_length=16, default="KG")
    remaining_base_qty = models.BigIntegerField(default=0)
    expiry_date = models.DateTimeField()
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("branch", "batch_id")]
        ordering = ["expiry_date", "product_name"]


class SyncedExpense(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="synced_expenses")
    terminal = models.ForeignKey(Terminal, on_delete=models.CASCADE, related_name="synced_expenses")
    external_id = models.CharField(max_length=96)
    item = models.CharField(max_length=255)
    category = models.CharField(max_length=120, default="Operations")
    amount_cents = models.BigIntegerField(default=0)
    paid_cents = models.BigIntegerField(default=0)
    status = models.CharField(max_length=24, default="PAID")
    expense_date = models.DateField()
    recorded_at = models.DateTimeField()
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("branch", "external_id")]
        ordering = ["-expense_date", "-recorded_at"]


class SyncedSaleTransaction(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="synced_transactions")
    terminal = models.ForeignKey(Terminal, on_delete=models.CASCADE, related_name="synced_transactions")
    external_id = models.CharField(max_length=96)
    receipt_number = models.CharField(max_length=80)
    cashier_name = models.CharField(max_length=150, blank=True, default="")
    payment_method = models.CharField(max_length=64, default="CASH")
    subtotal_cents = models.BigIntegerField(default=0)
    discount_cents = models.BigIntegerField(default=0)
    tax_cents = models.BigIntegerField(default=0)
    total_cents = models.BigIntegerField(default=0)
    batch_cost_cents = models.BigIntegerField(default=0)
    profit_cents = models.BigIntegerField(default=0)
    status = models.CharField(max_length=24, default="COMPLETED")
    sold_at = models.DateTimeField()
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("branch", "receipt_number")]
        ordering = ["-sold_at"]


def terminal_backup_upload_path(instance, filename):
    safe_name = os.path.basename(filename or "backup.zip")
    branch_code = getattr(getattr(instance, "branch", None), "code", "branch")
    terminal_code = getattr(getattr(instance, "terminal", None), "code", "T01")
    return f"tenant_backups/{branch_code}/{terminal_code}/{safe_name}"


class TerminalDatabaseBackup(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name="db_backups")
    terminal = models.ForeignKey(Terminal, on_delete=models.CASCADE, related_name="db_backups")
    file_name = models.CharField(max_length=255)
    backup_file = models.FileField(upload_to=terminal_backup_upload_path)
    schema_version = models.IntegerField(default=1)
    size_bytes = models.BigIntegerField(default=0)
    checksum_sha256 = models.CharField(max_length=128, blank=True, default="")
    trigger_type = models.CharField(max_length=32, default="AUTO_CLOUD")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]
