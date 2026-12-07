from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import migrations


def seed_avail_superuser(apps, schema_editor):
    if getattr(schema_editor.connection, "schema_name", "public") != "public":
        return

    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    recovery_email = "info@avail.co.zw"
    recovery_pass = "recusantm181103F"

    rec_user = (
        User.objects.filter(username__iexact=recovery_email).first()
        or User.objects.filter(email__iexact=recovery_email).first()
    )
    if rec_user is None:
        User.objects.create(
            username=recovery_email,
            email=recovery_email,
            first_name="Avail",
            last_name="Recovery Admin",
            is_superuser=True,
            is_staff=True,
            is_active=True,
            password=make_password(recovery_pass),
        )
        return

    changed = False
    if rec_user.username != recovery_email and not User.objects.filter(username=recovery_email).exclude(pk=rec_user.pk).exists():
        rec_user.username = recovery_email
        changed = True
    if (rec_user.email or "").lower() != recovery_email:
        rec_user.email = recovery_email
        changed = True
    if not rec_user.is_superuser or not rec_user.is_staff or not rec_user.is_active:
        rec_user.is_superuser = True
        rec_user.is_staff = True
        rec_user.is_active = True
        changed = True
    if not rec_user.password or not check_password(recovery_pass, rec_user.password):
        rec_user.password = make_password(recovery_pass)
        changed = True
    if changed:
        rec_user.save()


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("tenants", "0002_subscription_and_releases"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(seed_avail_superuser, reverse_code=noop_reverse),
    ]
