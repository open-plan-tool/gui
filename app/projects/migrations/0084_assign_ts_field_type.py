from django.db import migrations

from projects.constants import TIMESERIES_FIELDS, TIMESERIES_UNIT_MAPPING

def forwards(apps, schema_editor):
    Timeseries = apps.get_model("projects", "Timeseries")

    # get the fields associated with the timeseries model
    reverse_fks = [
        f for f in Timeseries._meta.get_fields()
        if f.one_to_many
    ]

    for rel in reverse_fks:
        field_name = rel.field.name
        if field_name not in [f[0] for f in TIMESERIES_FIELDS]:
            print(f"Warning: Field {field_name} contains a timeseries, but is not defined in TIMESERIES_FIELDS")

        # Check the model attached to the timeseries field
        related_model = rel.related_model

        # Filter the timeseries that are attached to the specific model and specific field
        ts_ids = related_model.objects.filter(
            **{f"{field_name}__isnull": False}
        ).values_list(field_name, flat=True)

        # Add the info about the field to the affected timeseries
        Timeseries.objects.filter(id__in=list(ts_ids)).update(field=field_name)


class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0083_migrate_ts_type_field_type")
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
