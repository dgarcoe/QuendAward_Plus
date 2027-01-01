from django.core.validators import URLValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('coordination', '0044_render_ticket_tracking')]
    operations = [
        migrations.AddField(
            model_name='award',
            name='activity_url',
            field=models.URLField(
                max_length=500, blank=True, validators=[URLValidator(schemes=['http', 'https'])]
            ),
        ),
    ]
