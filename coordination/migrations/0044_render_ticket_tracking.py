from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('coordination', '0043_operator_backup_access')]
    operations = [
        migrations.AddField(
            model_name='renderticket',
            name='tracking_key',
            field=models.CharField(max_length=64, blank=True, default='', editable=False),
        ),
    ]
