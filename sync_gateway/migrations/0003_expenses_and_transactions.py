import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("companies", "0001_initial"),
        ("sync_gateway", "0002_meat_profit_fields"),
    ]

    operations = [
        migrations.CreateModel(
            name="SyncedExpense",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("external_id", models.CharField(max_length=96)),
                ("item", models.CharField(max_length=255)),
                ("category", models.CharField(default="Operations", max_length=120)),
                ("amount_cents", models.BigIntegerField(default=0)),
                ("expense_date", models.DateField()),
                ("recorded_at", models.DateTimeField()),
                ("synced_at", models.DateTimeField(auto_now=True)),
                (
                    "branch",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="synced_expenses",
                        to="companies.branch",
                    ),
                ),
                (
                    "terminal",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="synced_expenses",
                        to="companies.terminal",
                    ),
                ),
            ],
            options={
                "ordering": ["-expense_date", "-recorded_at"],
                "unique_together": {("branch", "external_id")},
            },
        ),
        migrations.CreateModel(
            name="SyncedSaleTransaction",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("external_id", models.CharField(max_length=96)),
                ("receipt_number", models.CharField(max_length=80)),
                ("cashier_name", models.CharField(blank=True, default="", max_length=150)),
                ("payment_method", models.CharField(default="CASH", max_length=64)),
                ("subtotal_cents", models.BigIntegerField(default=0)),
                ("discount_cents", models.BigIntegerField(default=0)),
                ("tax_cents", models.BigIntegerField(default=0)),
                ("total_cents", models.BigIntegerField(default=0)),
                ("batch_cost_cents", models.BigIntegerField(default=0)),
                ("profit_cents", models.BigIntegerField(default=0)),
                ("status", models.CharField(default="COMPLETED", max_length=24)),
                ("sold_at", models.DateTimeField()),
                ("synced_at", models.DateTimeField(auto_now=True)),
                (
                    "branch",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="synced_transactions",
                        to="companies.branch",
                    ),
                ),
                (
                    "terminal",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="synced_transactions",
                        to="companies.terminal",
                    ),
                ),
            ],
            options={
                "ordering": ["-sold_at"],
                "unique_together": {("branch", "receipt_number")},
            },
        ),
    ]
