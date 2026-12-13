from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0005_listcolumnpreference_widths'),
    ]

    operations = [
        migrations.AddField(
            model_name='listcolumnpreference',
            name='width_locked',
            field=models.BooleanField(default=False),
        ),
    ]
