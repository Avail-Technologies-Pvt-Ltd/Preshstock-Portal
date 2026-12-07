from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("companies", "0003_branch_phone_length"),
    ]

    operations = [
        migrations.AddField(
            model_name="tabletstaff",
            name="external_id",
            field=models.CharField(blank=True, db_index=True, default="", max_length=120),
        ),
        migrations.AddField(
            model_name="tabletstaff",
            name="is_tenant_creator",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="tabletstaff",
            name="portal_sync_enabled",
            field=models.BooleanField(default=True),
        ),
        migrations.AlterField(
            model_name="tabletstaff",
            name="role",
            field=models.CharField(
                choices=[
                    ("SYSTEM_ADMIN", "System Admin"),
                    ("OWNER", "Owner"),
                    ("BRANCH_MANAGER", "Branch Manager"),
                    ("MANAGER", "Manager"),
                    ("SUPERVISOR", "Supervisor"),
                    ("TELLER", "Teller / Cashier"),
                    ("CASHIER", "Cashier"),
                ],
                default="CASHIER",
                max_length=20,
            ),
        ),
    ]
