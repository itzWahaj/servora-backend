from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("restaurant", "0008_restaurant_table"),
        ("orders", "0002_favorites_loyalty_tip_rating"),
    ]

    operations = [
        migrations.AlterField(
            model_name="order",
            name="order_type",
            field=models.CharField(
                choices=[
                    ("delivery", "Delivery"),
                    ("pickup", "Pickup"),
                    ("dine_in", "Dine-in"),
                ],
                default="delivery",
                max_length=10,
            ),
        ),
        migrations.AddField(
            model_name="order",
            name="table",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="orders",
                to="restaurant.restauranttable",
            ),
        ),
        migrations.AddField(
            model_name="order",
            name="table_label",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Snapshot of table label at order time",
                max_length=40,
            ),
        ),
        migrations.AddField(
            model_name="order",
            name="placed_by",
            field=models.ForeignKey(
                blank=True,
                help_text="Staff user who placed a dine-in / counter order",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="orders_placed",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
