from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sync_gateway", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="dailysalessummary",
            name="customer_returns_cents",
            field=models.BigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="dailysalessummary",
            name="net_profit_cents",
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="dailysalessummary",
            name="shrinkage_loss_cents",
            field=models.BigIntegerField(default=0),
        ),
    ]
