import django.db.models.deletion
import tenants.models
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tenants", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="company",
            name="grace_period_days",
            field=models.IntegerField(default=30),
        ),
        migrations.AddField(
            model_name="company",
            name="phone",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="company",
            name="subscription_ends_at",
            field=models.DateTimeField(blank=True, default=tenants.models._default_subscription_end, null=True),
        ),
        migrations.CreateModel(
            name="AppRelease",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("version_name", models.CharField(max_length=32)),
                ("version_code", models.IntegerField(default=1)),
                ("whats_new", models.TextField(blank=True, default="")),
                ("apk_file", models.FileField(blank=True, null=True, upload_to="releases/")),
                ("download_url", models.CharField(blank=True, default="", max_length=500)),
                ("is_latest", models.BooleanField(default=True)),
                ("published_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "ordering": ["-version_code", "-published_at"],
            },
        ),
        migrations.CreateModel(
            name="SubscriptionKey",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("key_code", models.CharField(default=tenants.models._generate_key_code, max_length=32, unique=True)),
                ("plan_label", models.CharField(default="Monthly", max_length=64)),
                ("duration_days", models.IntegerField(default=30)),
                ("notes", models.CharField(blank=True, default="", max_length=255)),
                ("is_redeemed", models.BooleanField(default=False)),
                ("redeemed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "company",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="subscription_keys",
                        to="tenants.company",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="issued_keys",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
    ]
