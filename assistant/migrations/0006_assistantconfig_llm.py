from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('assistant', '0005_assistantconfig_sort_order'),
    ]

    operations = [
        migrations.AddField(
            model_name='assistantconfig',
            name='llm_api_base',
            field=models.URLField(blank=True),
        ),
        migrations.AddField(
            model_name='assistantconfig',
            name='llm_api_key',
            field=models.CharField(blank=True, max_length=500),
        ),
        migrations.AddField(
            model_name='assistantconfig',
            name='llm_model',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AlterField(
            model_name='assistantconfig',
            name='assistant_type',
            field=models.CharField(
                choices=[
                    ('general', '通用'), ('sqlbot', 'SQLBot 智能问数'),
                    ('maxkb_extract', 'MaxKB 文档提取'), ('maxkb_rag', 'MaxKB 知识问答'),
                    ('llm', '大模型'),
                ],
                default='general',
                max_length=30,
            ),
        ),
    ]
