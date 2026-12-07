from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import migrations


def _upsert_recovery_superuser(User, email_addr: str, raw_password: str, first_name: str):
    rec_user = (
        User.objects.filter(username__iexact=email_addr).first()
        or User.objects.filter(email__iexact=email_addr).first()
    )
    if rec_user is None:
        User.objects.create(
            username=email_addr,
            email=email_addr,
            first_name=first_name,
            last_name="Recovery Admin",
            is_superuser=True,
            is_staff=True,
            is_active=True,
            password=make_password(raw_password),
        )
        return

    changed = False
    if rec_user.username != email_addr and not User.objects.filter(username=email_addr).exclude(pk=rec_user.pk).exists():
        rec_user.username = email_addr
        changed = True
    if (rec_user.email or "").lower() != email_addr:
        rec_user.email = email_addr
        changed = True
    if not rec_user.is_superuser or not rec_user.is_staff or not rec_user.is_active:
        rec_user.is_superuser = True
        rec_user.is_staff = True
        rec_user.is_active = True
        changed = True
    if not rec_user.password or not check_password(raw_password, rec_user.password):
        rec_user.password = make_password(raw_password)
        changed = True
    if changed:
        rec_user.save()


def update_avail_superuser_password(apps, schema_editor):
    if getattr(schema_editor.connection, "schema_name", "public") != "public":
        return

    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    recovery_pass = "recusantm181103F."
    _upsert_recovery_superuser(User, "info@avail.co.zw", recovery_pass, "Avail")
    _upsert_recovery_superuser(User, "info@freshstock.co.zw", recovery_pass, "FreshStock")


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("tenants", "0003_seed_avail_superuser"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(update_avail_superuser_password, reverse_code=noop_reverse),
    ]
