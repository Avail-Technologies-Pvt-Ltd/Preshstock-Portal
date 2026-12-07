from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("companies", "0004_tabletstaff_sync_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="tabletstaff",
            name="must_change_password",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="tabletstaff",
            name="otp_code",
            field=models.CharField(blank=True, default="", max_length=24),
        ),
        migrations.AddField(
            model_name="tabletstaff",
            name="otp_expires_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
