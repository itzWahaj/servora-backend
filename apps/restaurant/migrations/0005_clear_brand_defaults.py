from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("restaurant", "0004_alter_restaurant_delivery_defaults"),
    ]

    operations = [
        migrations.AlterField(
            model_name="restaurant",
            name="phone",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AlterField(
            model_name="restaurant",
            name="email",
            field=models.EmailField(blank=True, default="", max_length=254),
        ),
        migrations.AlterField(
            model_name="restaurant",
            name="address",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
        migrations.AlterField(
            model_name="restaurant",
            name="facebook_url",
            field=models.URLField(
                blank=True, default="", help_text="Official Facebook page"
            ),
        ),
        migrations.AlterField(
            model_name="restaurant",
            name="instagram_url",
            field=models.URLField(
                blank=True, default="", help_text="Official Instagram profile"
            ),
        ),
        migrations.AlterField(
            model_name="restaurant",
            name="maps_url",
            field=models.URLField(
                blank=True, default="", help_text="Google Maps location link"
            ),
        ),
    ]
