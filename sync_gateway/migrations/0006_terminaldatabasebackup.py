import django.db.models.deletion
import sync_gateway.models
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("companies", "0005_tabletstaff_otp_fields"),
        ("sync_gateway", "0005_expense_paid_status"),
    ]

    operations = [
        migrations.CreateModel(
            name="TerminalDatabaseBackup",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("file_name", models.CharField(max_length=255)),
                ("backup_file", models.FileField(upload_to=sync_gateway.models.terminal_backup_upload_path)),
                ("schema_version", models.IntegerField(default=1)),
                ("size_bytes", models.BigIntegerField(default=0)),
                ("checksum_sha256", models.CharField(blank=True, default="", max_length=128)),
                ("trigger_type", models.CharField(default="AUTO_CLOUD", max_length=32)),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "branch",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="db_backups",
                        to="companies.branch",
                    ),
                ),
                (
                    "terminal",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="db_backups",
                        to="companies.terminal",
                    ),
                ),
            ],
            options={
                "ordering": ["-uploaded_at"],
            },
        ),
    ]
