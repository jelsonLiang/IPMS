from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('assistant', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.AlterField(
                    model_name='assistantconfig',
                    name='assistant_type',
                    field=models.CharField(
                        choices=[
                            ('general', '通用'),
                            ('sqlbot', 'SQLBot 智能问数'),
                            ('maxkb_extract', 'MaxKB 文档提取'),
                            ('maxkb_rag', 'MaxKB 知识问答'),
                        ],
                        default='general',
                        max_length=30,
                    ),
                ),
            ],
        ),
    ]
