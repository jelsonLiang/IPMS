from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('assistant', '0002_assistant_type_general'),
    ]

    operations = [
        migrations.AddField(
            model_name='assistantconfig',
            name='widget_base_url',
            field=models.URLField(blank=True, default='http://127.0.0.1:8000'),
        ),
        migrations.AddField(
            model_name='assistantconfig',
            name='widget_app_id',
            field=models.CharField(blank=True, max_length=40),
        ),
        migrations.AlterField(
            model_name='assistantconfig',
            name='embed_mode',
            field=models.CharField(
                choices=[
                    ('menu', '菜单 iframe'),
                    ('sidebar', '侧边栏 iframe'),
                    ('floating', '右下角浮窗'),
                    ('api', 'API 接入'),
                    ('mcp', 'MCP接入'),
                    ('widget', '浮窗与侧边栏'),
                ],
                max_length=30,
            ),
        ),
    ]
