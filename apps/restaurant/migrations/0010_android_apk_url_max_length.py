from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("restaurant", "0009_devices_vouchers_rider"),
    ]

    operations = [
        migrations.AlterField(
            model_name="restaurant",
            name="android_apk_url",
            field=models.URLField(
                blank=True,
                default="",
                help_text="Direct APK download or Play Store URL for this restaurant only",
                max_length=500,
            ),
        ),
    ]
