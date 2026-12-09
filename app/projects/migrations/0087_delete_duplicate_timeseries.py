from django.db import migrations
from django.db.models import Count

# Duplicate of ASSET_MAPPING from base_models.py at the time of the migration
ASSET_MAPPING = {
    "commodity": "Commodity",
    "chp": "CHP",
    "chp_fixed_ratio": "CHPFixedRatio",
    "heat_pump": "HeatPump",
    "electrolyzer": "Electrolyzer",
    "dso": "DSO",
    "gas_dso": "DSOGas",
    "heat_dso": "DSOHeat",
    "h2_dso": "DSOH2",
    "bess": "ElectricalStorage",
    "h2ess": "HydrogenStorage",
    "gess": "FuelStorage",
    "hess": "ThermalStorage",
    "heating_pipe": "HeatingPipe",
    "heating_network": "HeatingNetwork",
    "sink": "Sink",
    "auxiliary_heat": "AuxiliaryHeat",
}
# For timeseries by the same user, regarding the same field and having the same values, delete duplicated and assign all attached scenarios to a singular instance of the timeseries instead 
def forwards(apps, schema_editor):
    Timeseries = apps.get_model("projects", "Timeseries")

    # Find groups of duplicate timeseries by same asset_type, field, user_id, values
    duplicate_ts = Timeseries.objects.values("asset_type", "field", "user_id", "values").annotate(n=Count("id")).filter(n__gt=1)

    ts_to_delete = []
    for duplicate_values in duplicate_ts: 
        # Filter the duplicate timeseries
        # We want to keep only one timeseries but make sure all scenarios are correctly reassigned and the asset field gets the new timeseries assigned instead of being orphaned
        duplicate_values.pop("n")
        dupes = Timeseries.objects.filter(**duplicate_values)
        # We define one canonical timeseries that will be used to assign the fields/scenarios
        canonical_ts = dupes.order_by("id").only("id", "field", "asset_type").first()
        scenarios_to_assign = []
        dupe_cluster = []
        for dupe in dupes:
            # Keep track of the id timeseries we will bulk delete later and the scenarios to reassign
            if dupe.id != canonical_ts.id:
                dupe_cluster.append(dupe.id)
                ts_to_delete.append(dupe.id)
                scenarios_to_assign.extend(list(dupe.scenario.values_list("id", flat=True)))

        # Look up the assets that have the timeseries to be deleted attached to the fields and replace them with the canonical timeseries
        if canonical_ts.field is not None:
            asset_model = apps.get_model("projects", ASSET_MAPPING.get(canonical_ts.asset_type, "Asset"))
            asset_model.objects.filter(**{f"{canonical_ts.field}__in": dupe_cluster}).update(**{canonical_ts.field: canonical_ts.id})

        # Add the scenario data to the canonical timeseries
        canonical_ts.scenario.add(*scenarios_to_assign)

    # Delete all duplicate timeseries
    Timeseries.objects.filter(id__in=ts_to_delete).delete()

class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0086_assign_ts_scenarios_and_field_type")
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop)
    ]

