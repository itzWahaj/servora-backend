from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0003_multitenancy_membership"),
    ]

    operations = [
        migrations.AlterField(
            model_name="staffprofile",
            name="staff_role",
            field=models.CharField(
                choices=[
                    ("admin", "Admin"),
                    ("kitchen", "Kitchen"),
                    ("waiter", "Waiter"),
                    ("delivery", "Delivery"),
                ],
                default="admin",
                max_length=10,
            ),
        ),
        migrations.AlterField(
            model_name="restaurantmembership",
            name="role",
            field=models.CharField(
                choices=[
                    ("owner", "Owner"),
                    ("admin", "Admin"),
                    ("kitchen", "Kitchen"),
                    ("waiter", "Waiter"),
                    ("delivery", "Delivery"),
                    ("customer", "Customer"),
                ],
                max_length=20,
            ),
        ),
    ]
