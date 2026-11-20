from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("restaurant", "0006_platform_audit_log"),
    ]

    operations = [
        migrations.AddField(
            model_name="restaurant",
            name="android_apk_url",
            field=models.URLField(
                blank=True,
                default="",
                help_text="Direct APK download or Play Store URL for this restaurant only",
            ),
        ),
        migrations.AddField(
            model_name="restaurant",
            name="android_app_version",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Displayed version string, e.g. 1.2.0",
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="restaurant",
            name="android_package_name",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Android applicationId, e.g. com.servora.foodieslounge",
                max_length=200,
            ),
        ),
    ]
