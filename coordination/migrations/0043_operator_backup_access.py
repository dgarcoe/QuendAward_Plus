from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('coordination', '0042_sync_deletion')]
    operations = [
        migrations.AddField(
            model_name='operator',
            name='backup_access',
            field=models.BooleanField(
                'Descargar copias de seguridad', default=False,
                help_text='Solo para coordinadores. Permite descargar todos los datos de QuendAward Plus.',
            ),
        ),
    ]
