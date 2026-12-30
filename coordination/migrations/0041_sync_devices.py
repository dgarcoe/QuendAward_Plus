from django.db import migrations, models


def classify(apps, schema_editor):
    rows = apps.get_model("coordination", "QSO").objects.using(schema_editor.connection.alias)
    batches = apps.get_model("coordination", "QSOUploadBatch").objects.using(schema_editor.connection.alias)
    rows.filter(live_id__isnull=False).update(origin="QuendaSync")
    rows.filter(live_id__isnull=False, batch_id__in=batches.filter(
        filename__startswith="LIVE · ").values("token")).update(origin="Manual")


class Migration(migrations.Migration):
    dependencies = [("coordination", "0040_reservation_presence")]
    operations = [
        migrations.AddField(model_name="award", name="sync_disabled",
                            field=models.BooleanField(default=False)),
        migrations.AddField(model_name="qso", name="origin",
                            field=models.CharField(max_length=16, default="ADIF", editable=False)),
        migrations.CreateModel(name="SyncDevice", fields=[
            ("id", models.BigAutoField(primary_key=True, serialize=False)),
            ("family", models.UUIDField(unique=True, editable=False)),
            ("label", models.CharField(max_length=64, blank=True)),
            ("seen", models.DateTimeField()),
            ("operator", models.ForeignKey(on_delete=models.CASCADE, to="coordination.operator")),
            ("last_qso", models.ForeignKey(null=True, on_delete=models.SET_NULL, to="coordination.qso")),
        ]),
        migrations.RunPython(classify, migrations.RunPython.noop),
    ]
