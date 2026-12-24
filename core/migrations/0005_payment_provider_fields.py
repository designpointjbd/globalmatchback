# Adds NOWPayments tracking fields to Payment.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0004_landingpage'),
    ]

    operations = [
        migrations.AddField(
            model_name='payment',
            name='provider',
            field=models.CharField(blank=True, default='', max_length=32),
        ),
        migrations.AddField(
            model_name='payment',
            name='provider_ref',
            field=models.CharField(blank=True, db_index=True, default='', max_length=64),
        ),
    ]
