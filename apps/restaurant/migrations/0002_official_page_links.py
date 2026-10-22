from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("restaurant", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="restaurant",
            name="website",
            field=models.URLField(
                blank=True,
                default="",
                help_text="Official website (optional)",
            ),
        ),
        migrations.AddField(
            model_name="restaurant",
            name="facebook_url",
            field=models.URLField(
                blank=True,
                default="https://www.facebook.com/thefoodieslounge/",
                help_text="Official Facebook page",
            ),
        ),
        migrations.AddField(
            model_name="restaurant",
            name="instagram_url",
            field=models.URLField(
                blank=True,
                default="https://www.instagram.com/thefoodieslounge/",
                help_text="Official Instagram profile",
            ),
        ),
        migrations.AddField(
            model_name="restaurant",
            name="maps_url",
            field=models.URLField(
                blank=True,
                default="https://maps.app.goo.gl/ftQdHcoZFtX1iciy5",
                help_text="Google Maps location link",
            ),
        ),
        # Preserve existing Facebook URL that lived in `website`
        migrations.RunSQL(
            sql="""
                UPDATE restaurant_restaurant
                SET facebook_url = website
                WHERE website IS NOT NULL
                  AND website != ''
                  AND (facebook_url IS NULL OR facebook_url = '' OR facebook_url = 'https://www.facebook.com/thefoodieslounge/');
            """,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
