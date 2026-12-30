from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("coordination", "0041_sync_devices")]
    operations = [
        migrations.CreateModel(name="SyncDeletion", fields=[
            ("live_id", models.UUIDField(primary_key=True, serialize=False)),
            ("operator", models.ForeignKey(on_delete=models.CASCADE, to="coordination.operator")),
            ("award", models.ForeignKey(on_delete=models.CASCADE, to="coordination.award")),
            ("deleted_at", models.DateTimeField(auto_now_add=True)),
        ]),
    ]
