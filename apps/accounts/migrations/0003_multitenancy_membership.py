# Multi-tenant RBAC: platform_admin role + RestaurantMembership

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_favorites_loyalty_tip_rating"),
        ("restaurant", "0004_alter_restaurant_delivery_defaults"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[
                    ("platform_admin", "Platform Admin"),
                    ("customer", "Customer"),
                    ("admin", "Admin"),
                    ("staff", "Staff"),
                ],
                default="customer",
                max_length=20,
            ),
        ),
        migrations.CreateModel(
            name="RestaurantMembership",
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
                (
                    "role",
                    models.CharField(
                        choices=[
                            ("owner", "Owner"),
                            ("admin", "Admin"),
                            ("kitchen", "Kitchen"),
                            ("delivery", "Delivery"),
                            ("customer", "Customer"),
                        ],
                        max_length=20,
                    ),
                ),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "restaurant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="memberships",
                        to="restaurant.restaurant",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="memberships",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["restaurant_id", "role"],
                "unique_together": {("user", "restaurant")},
                "indexes": [
                    models.Index(
                        fields=["restaurant", "role"],
                        name="accounts_re_restaur_c2ab01_idx",
                    ),
                    models.Index(
                        fields=["user", "is_active"],
                        name="accounts_re_user_id_60f19f_idx",
                    ),
                ],
            },
        ),
    ]
