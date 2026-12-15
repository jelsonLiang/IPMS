from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('assistant', '0004_remove_legacy_assistant_config'),
    ]

    operations = [
        migrations.AddField(
            model_name='assistantconfig',
            name='sort_order',
            field=models.PositiveIntegerField(db_index=True, default=0),
        ),
    ]
