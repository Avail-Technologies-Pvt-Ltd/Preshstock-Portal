import uuid
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("companies", "0004_tabletstaff_sync_fields"),
        ("sync_gateway", "0003_expenses_and_transactions"),
    ]

    operations = [
        migrations.AddField(
            model_name="branchstockvaluation",
            name="low_stock_base_qty",
            field=models.BigIntegerField(default=0),
        ),
        migrations.CreateModel(
            name="SyncedBatchAlert",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("batch_id", models.CharField(max_length=96)),
                ("product_id", models.CharField(max_length=64)),
                ("product_name", models.CharField(max_length=200)),
                ("batch_code", models.CharField(max_length=80)),
                ("base_uom", models.CharField(default="KG", max_length=16)),
                ("remaining_base_qty", models.BigIntegerField(default=0)),
                ("expiry_date", models.DateTimeField()),
                ("synced_at", models.DateTimeField(auto_now=True)),
                (
                    "branch",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="batch_alerts",
                        to="companies.branch",
                    ),
                ),
            ],
            options={
                "ordering": ["expiry_date", "product_name"],
                "unique_together": {("branch", "batch_id")},
            },
        ),
    ]
