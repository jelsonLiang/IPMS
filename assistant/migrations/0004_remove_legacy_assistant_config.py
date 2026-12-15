from django.db import migrations, models


def delete_legacy_assistants(apps, schema_editor):
    AssistantConfig = apps.get_model('assistant', 'AssistantConfig')
    AssistantConfig.objects.filter(
        embed_mode__in=['menu', 'sidebar', 'floating', 'mcp']
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('assistant', '0003_assistant_widget_embed'),
    ]

    operations = [
        migrations.RunPython(delete_legacy_assistants, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='assistantconfig',
            name='domain_allowlist',
        ),
        migrations.RemoveField(
            model_name='assistantconfig',
            name='mcp_url',
        ),
        migrations.RemoveField(
            model_name='assistantconfig',
            name='token_mapping',
        ),
        migrations.AlterField(
            model_name='assistantconfig',
            name='description',
            field=models.TextField(blank=True, verbose_name='助手简介'),
        ),
        migrations.AlterField(
            model_name='assistantconfig',
            name='embed_mode',
            field=models.CharField(
                choices=[('link', 'URL 链接'), ('widget', '浮窗与侧边栏'), ('api', 'API 接入')],
                default='link',
                max_length=30,
            ),
        ),
        migrations.AlterField(
            model_name='assistantconfig',
            name='widget_base_url',
            field=models.URLField(blank=True),
        ),
    ]
