from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("restaurant", "0011_loyalty_rewards"),
    ]

    operations = [
        migrations.AddField(
            model_name="voucher",
            name="allow_customers",
            field=models.BooleanField(
                default=True,
                help_text="Signed-in customers with a real account can redeem",
            ),
        ),
        migrations.AddField(
            model_name="voucher",
            name="allow_guests",
            field=models.BooleanField(
                default=True,
                help_text="Guest / walk-up checkout can redeem",
            ),
        ),
    ]
