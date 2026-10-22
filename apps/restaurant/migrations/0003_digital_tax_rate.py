from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("restaurant", "0002_official_page_links"),
    ]

    operations = [
        migrations.AlterField(
            model_name="restaurant",
            name="tax_rate",
            field=models.DecimalField(
                decimal_places=4,
                default=0.16,
                help_text="Cash / standard sales tax rate (PRA Punjab restaurant: 16%)",
                max_digits=5,
            ),
        ),
        migrations.AddField(
            model_name="restaurant",
            name="digital_tax_rate",
            field=models.DecimalField(
                decimal_places=4,
                default=0.08,
                help_text="Digital payment sales tax rate (card/wallet/QR: 8% PRA)",
                max_digits=5,
            ),
        ),
    ]
