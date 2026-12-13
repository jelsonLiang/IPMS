from django.db import migrations


def fix_role_name(apps, schema_editor):
    Role = apps.get_model('core', 'Role')
    Role.objects.filter(name='一版用户').update(name='一般用户')


def reverse_role_name(apps, schema_editor):
    Role = apps.get_model('core', 'Role')
    Role.objects.filter(name='一般用户').update(name='一版用户')


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0007_userprofile_language'),
    ]

    operations = [
        migrations.RunPython(fix_role_name, reverse_role_name),
    ]
