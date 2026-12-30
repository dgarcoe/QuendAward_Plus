from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("coordination", "0039_qso_live_id")]
    operations = [
        migrations.AddField(
            model_name="reservation", name="sync_seen_at",
            field=models.DateTimeField(null=True, editable=False),
        ),
        migrations.AddField(
            model_name="reservation", name="sync_hz",
            field=models.PositiveBigIntegerField(null=True, editable=False),
        ),
    ]
