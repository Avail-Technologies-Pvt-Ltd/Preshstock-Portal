from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sync_gateway", "0004_branch_alerts_and_low_stock"),
    ]

    operations = [
        migrations.AddField(
            model_name="syncedexpense",
            name="paid_cents",
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="syncedexpense",
            name="status",
            field=models.CharField(default="PAID", max_length=24),
        ),
    ]
