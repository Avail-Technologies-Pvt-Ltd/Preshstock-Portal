from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("companies", "0002_tabletstaff_username"),
    ]

    operations = [
        migrations.AlterField(
            model_name="branch",
            name="phone",
            field=models.CharField(blank=True, default="", max_length=80),
        ),
    ]
