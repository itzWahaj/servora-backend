# Generated manually for JazzCash/EasyPaisa manual transfer + proof image

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0002_restaurant_payment_settings_remove_stripe"),
    ]

    operations = [
        migrations.AddField(
            model_name="payment",
            name="proof_image",
            field=models.ImageField(
                blank=True, null=True, upload_to="payment_proofs/%Y/%m/"
            ),
        ),
        migrations.AlterField(
            model_name="payment",
            name="method",
            field=models.CharField(
                choices=[
                    ("cod", "Cash on Delivery"),
                    ("jazzcash", "JazzCash"),
                    ("easypaisa", "EasyPaisa"),
                    ("jazzcash_transfer", "JazzCash Transfer"),
                    ("easypaisa_transfer", "EasyPaisa Transfer"),
                ],
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="restaurantpaymentsettings",
            name="easypaisa_account_number",
            field=models.CharField(blank=True, default="", max_length=40),
        ),
        migrations.AddField(
            model_name="restaurantpaymentsettings",
            name="easypaisa_account_title",
            field=models.CharField(blank=True, default="", max_length=120),
        ),
        migrations.AddField(
            model_name="restaurantpaymentsettings",
            name="easypaisa_transfer_enabled",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="restaurantpaymentsettings",
            name="jazzcash_account_number",
            field=models.CharField(blank=True, default="", max_length=40),
        ),
        migrations.AddField(
            model_name="restaurantpaymentsettings",
            name="jazzcash_account_title",
            field=models.CharField(blank=True, default="", max_length=120),
        ),
        migrations.AddField(
            model_name="restaurantpaymentsettings",
            name="jazzcash_transfer_enabled",
            field=models.BooleanField(default=False),
        ),
    ]
