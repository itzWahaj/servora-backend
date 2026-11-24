from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("restaurant", "0007_android_apk_fields"),
    ]

    operations = [
        migrations.CreateModel(
            name="RestaurantTable",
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
                ("label", models.CharField(max_length=40)),
                ("is_active", models.BooleanField(default=True)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "restaurant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tables",
                        to="restaurant.restaurant",
                    ),
                ),
            ],
            options={
                "ordering": ["sort_order", "label"],
            },
        ),
        migrations.AlterUniqueTogether(
            name="restauranttable",
            unique_together={("restaurant", "label")},
        ),
        migrations.AddIndex(
            model_name="restauranttable",
            index=models.Index(
                fields=["restaurant", "is_active"],
                name="restaurant__restaur_7f1a2b_idx",
            ),
        ),
    ]
