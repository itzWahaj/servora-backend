from django.db import migrations, models
import django.db.models.deletion


def forwards_remove_stripe(apps, schema_editor):
    Payment = apps.get_model("payments", "Payment")
    Payment.objects.filter(method="stripe").update(status="failed")


def create_settings_for_existing(apps, schema_editor):
    Restaurant = apps.get_model("restaurant", "Restaurant")
    RestaurantPaymentSettings = apps.get_model(
        "payments", "RestaurantPaymentSettings"
    )
    for restaurant in Restaurant.objects.all().iterator():
        RestaurantPaymentSettings.objects.get_or_create(restaurant=restaurant)


class Migration(migrations.Migration):

    dependencies = [
        ("restaurant", "0007_android_apk_fields"),
        ("payments", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="RestaurantPaymentSettings",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("jazzcash_enabled", models.BooleanField(default=False)),
                (
                    "jazzcash_merchant_id",
                    models.CharField(blank=True, default="", max_length=100),
                ),
                (
                    "jazzcash_password",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                (
                    "jazzcash_integrity_salt",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                ("easypaisa_enabled", models.BooleanField(default=False)),
                (
                    "easypaisa_store_id",
                    models.CharField(blank=True, default="", max_length=100),
                ),
                (
                    "easypaisa_hash_key",
                    models.CharField(blank=True, default="", max_length=255),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "restaurant",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="payment_settings",
                        to="restaurant.restaurant",
                    ),
                ),
            ],
            options={
                "verbose_name_plural": "restaurant payment settings",
            },
        ),
        migrations.RunPython(forwards_remove_stripe, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="payment",
            name="method",
            field=models.CharField(
                choices=[
                    ("cod", "Cash on Delivery"),
                    ("jazzcash", "JazzCash"),
                    ("easypaisa", "EasyPaisa"),
                ],
                max_length=15,
            ),
        ),
        migrations.RunPython(create_settings_for_existing, migrations.RunPython.noop),
    ]
