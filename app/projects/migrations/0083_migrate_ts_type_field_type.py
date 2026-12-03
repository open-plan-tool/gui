from django.db import migrations

def forwards(apps, schema_editor):
    Timeseries = apps.get_model("projects", "Timeseries")

    all_ts = Timeseries.objects.only("id", "values", "ts_type")
    for ts in all_ts:
        if len(ts.values) == 1:
            ts.ts_type = "scalar"
        else:
            ts.ts_type = "vector"

    Timeseries.objects.bulk_update(all_ts, ["ts_type"], batch_size=1000)


class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0082_remove_timeseries_category_remove_timeseries_units_and_more")
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]

