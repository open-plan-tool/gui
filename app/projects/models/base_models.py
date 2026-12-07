import copy
import datetime
import json
import logging
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.forms.fields import FloatField
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from oemof.datapackage.datapackage import export_dp_to_json
from oemof.eesyplan.importer.cop import calculate_cop_simple
from users.models import CustomUser

from projects.constants import (
    ASSET_CATEGORY,
    ASSET_TYPE,
    BOOL_CHOICES,
    COP_MODES,
    COUNTRY,
    CURRENCY,
    ENERGY_VECTOR,
    FLOW_DIRECTION,
    MVS_TYPE,
    NO_INVEST_ASSETS,
    PENDING,
    SIMULATION_SERVERS,
    SIMULATION_STATUS,
    TIMESERIES_ASSET_TYPES,
    TIMESERIES_CATEGORIES,
    TIMESERIES_UNITS,
    TRUE_FALSE_CHOICES,
    TRUE_FALSE_STRICT_CHOICES,
    USER_RATING,
)


class Feedback(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField(max_length=200)
    subject = models.CharField(max_length=200)
    feedback = models.TextField()
    rating = models.PositiveSmallIntegerField(choices=USER_RATING, null=True)


class EconomicData(models.Model):
    duration = models.PositiveSmallIntegerField()
    currency = models.CharField(max_length=3, choices=CURRENCY)
    discount = models.FloatField(
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)]
    )
    tax = models.FloatField(
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)], default=0
    )


class Viewer(models.Model):
    share_rights = models.CharField(
        max_length=10, choices=(("edit", _("Edit")), ("read", _("Read")))
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)

    def __str__(self):
        return f"{self.user.email} [{self.share_rights}]"


class Project(models.Model):
    date_created = models.DateTimeField(auto_now_add=True)
    date_updated = models.DateTimeField(auto_now=True)
    name = models.CharField(max_length=120)
    description = models.TextField()
    country = models.CharField(max_length=50, choices=COUNTRY)
    latitude = models.FloatField()
    longitude = models.FloatField()
    economic_data = models.OneToOneField(
        EconomicData, on_delete=models.SET_NULL, null=True
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True
    )
    viewers = models.ManyToManyField(Viewer, related_name="viewer_projects")

    def __str__(self):
        return self.name

    def get_scenarios_with_results(self):
        return self.scenario_set.filter(simulation__isnull=False).filter(
            simulation__results__isnull=False
        )

    def export(self, bind_scenario_data=True):
        """
        Parameters
        ----------
        bind_scenario_data : bool
            when True, the scenarios of the project are saved
            Default: False.
        ...
        Returns
        -------
        A dict with the parameters describing a scenario model
        """
        dm = model_to_dict(self, exclude=["id", "user", "viewers"])
        dm["economic_data"] = model_to_dict(self.economic_data, exclude=["id"])
        if bind_scenario_data is True:
            scenario_data = []
            for scenario in self.scenario_set.all():
                scenario_data.append(scenario.export())
            dm["scenario_set_data"] = scenario_data
        return dm

    def to_datapackage(self):
        """"""
        dp = model_to_dict(self.economic_data, exclude=["id", "currency"])
        dp["name"] = self.name
        dp["type"] = "project"
        dp["discount_factor"] = dp.pop("discount")
        dp["economic_period"] = dp.pop("duration")
        return dp

    def add_viewer_if_not_exist(self, email=None, share_rights=""):
        user = None
        success = False
        if email is not None:
            users = CustomUser.objects.filter(email=email)
            if users.exists():
                user = users.first()
        else:
            message = _(
                f"No email address provided to find the user to share the project '{self.name}' with"
            )

        if user is not None:
            viewers = Viewer.objects.filter(user=user, share_rights=share_rights)
            if viewers.exists():
                viewer = viewers.get()
            elif user == self.user:
                viewer = None
                message = _("You cannot share a project with yourself")
            else:
                viewer = Viewer.objects.create(user=user, share_rights=share_rights)

            if viewer not in self.viewers.all() and viewer is not None:
                self.viewers.add(viewer)
                success = True
                message = _(
                    f"'{email}' belongs to a valid user, they will be able to {share_rights} the project '{self.name}'"
                )
            elif viewer is not None:
                if viewer.share_rights != share_rights:
                    success = True
                    message = _(
                        f"The share rights of the user registered under {email} for the project '{self.name}' have been changed from '{viewer.share_rights}' to '{share_rights}'"
                    )
                    viewer.share_rights = share_rights
                    viewer.save()
                else:
                    message = _(
                        f"The user registered under {email} for the project '{self.name}' already have '{share_rights}' access"
                    )

        else:
            message = (
                _(
                    "We could not find a user registered under the email address you provided: "
                )
                + email
            )
        return (success, message)

    def revoke_access(self, viewers=None):
        """Given a queryset of viewers or a list of viewers ids, remove those viewers from projects viewers"""
        success = False
        if isinstance(viewers, int):
            viewers = Viewer.objects.filter(id__in=[viewers])
        elif isinstance(viewers, list):
            viewers = Viewer.objects.filter(id__in=viewers)

        if viewers is not None:
            existing_viewers = viewers.intersection(self.viewers.all())
            if existing_viewers.exists():
                for viewer_id in existing_viewers.values_list("id", flat=True):
                    self.viewers.remove(viewer_id)
                success = True
                message = _(
                    f"The user(s) {','.join(existing_viewers.values_list('user__email', flat=True))} rights to the project '{self.name}' have been revoked"
                )
            else:
                message = _(
                    f"The user(s) {','.join(viewers.values_list('user__email', flat=True))} does not belong to the viewers of the project '{self.name}'"
                )
        else:
            message = _(
                "The user(s) you selected seems to not be registered in the OpenPlan Tool "
            )
        return success, message


class Comment(models.Model):
    name = models.CharField(max_length=60)
    body = models.TextField()
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True)

    def __str__(self):
        return self.name


FIELD_TYPES = {
    "installed_capacity": "number",
    "maximum_capacity": "number",
}


def infer_simple_type(value, field_name=None):
    """
    Infer a simple type for Tabular Data Package fields.

    Returns only:
    - "integer"
    - "number"
    - "string"
    """

    if field_name in FIELD_TYPES:
        return FIELD_TYPES[field_name]

    if value is None:
        return "string"

    if isinstance(value, bool):
        return "boolean"

    if isinstance(value, int):
        return "integer"

    if isinstance(value, float):
        return "number"

    if isinstance(value, str):
        text = value.strip()

        if text == "":
            return "string"

        if text == "True" or text == "False":
            return "boolean"

        try:
            as_int = int(text)
            if str(as_int) == text or text in {f"+{as_int}", f"-{abs(as_int)}"}:
                return "integer"
        except ValueError:
            pass

        try:
            float(text)
            return "number"
        except ValueError:
            return "string"

    return "string"


def merge_resource_records(resource_records):
    """Combine the records of one resource into one representative record.

    Each field gets the first non-empty value over all records. Inferring the
    schema from the first record only dropped foreign keys (e.g. the heat source
    bus ``bus_in_heat`` when the first heat pump has none) and typed numeric
    columns as string when the first value was empty.
    """
    merged = {}
    for record in resource_records:
        for field_name, field_value in record.items():
            if field_name not in merged or (
                merged[field_name] in (None, "") and field_value not in (None, "")
            ):
                merged[field_name] = field_value
    return merged


def infer_metadata(resource_records, bus_names=None, profile_names=None):
    """Helper function to generate the datapackage.json file for scenario's assets"""
    if bus_names is None:
        bus_names = []

    if profile_names is None:
        profile_names = []

    schema = {
        "fields": [],
        "foreignKeys": [],
    }
    for field_name, field_value in resource_records.items():
        # TODO here get the type from valuetype or similar
        schema["fields"].append(
            {
                "name": field_name,
                "type": infer_simple_type(field_value, field_name),
                "format": "default",
            }
        )
        if field_value in bus_names:
            schema["foreignKeys"].append(
                {
                    "fields": field_name,
                    "reference": {"resource": "bus", "fields": "name"},
                }
            )
        elif field_value in profile_names:
            schema["foreignKeys"].append(
                {
                    "fields": field_name,
                    "reference": {
                        "resource": "profiles",
                    },
                }
            )

        if field_name == "project_data":
            schema["foreignKeys"].append(
                {
                    "fields": field_name,
                    "reference": {"resource": "project", "fields": "name"},
                }
            )
    schema["foreignKeys"].sort(key=lambda x: x["fields"])
    if len(schema["foreignKeys"]) == 0:
        schema.pop("foreignKeys")

    return schema


class Scenario(models.Model):
    name = models.CharField(max_length=60)

    start_date = models.DateTimeField()
    time_step = models.IntegerField(validators=[MinValueValidator(0)])
    capex_fix = models.FloatField(
        validators=[MinValueValidator(0.0)], default=0, blank=True
    )
    # The next 3 fields make no sense for a scenario, they are asset fields.
    # Removing them caused trouble with existing database though, so default values are used instead
    # related to https://github.com/open-plan-tool/gui/issues/32
    capex_var = models.FloatField(
        validators=[MinValueValidator(0.0)], default=0, blank=True
    )
    opex_fix = models.FloatField(
        validators=[MinValueValidator(0.0)], default=0, blank=True
    )
    opex_var = models.FloatField(
        validators=[MinValueValidator(0.0)], default=0, blank=True
    )
    evaluated_period = models.IntegerField(validators=[MinValueValidator(0)])
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True)

    description = models.TextField(default="", blank=True)
    datapackage = models.JSONField(null=True)

    def __str__(self):
        return self.name

    @property
    def get_num_timesteps(self):
        n_occurence_per_day = int((24 * 60) / self.time_step)
        return n_occurence_per_day * self.evaluated_period

    def get_timestamps(self, json_format=False):
        answer = []

        n_occurence_per_day = int((24 * 60) / self.time_step)

        for i in range(self.evaluated_period):
            for j in range(n_occurence_per_day):
                iter_date = self.start_date + timedelta(
                    days=i + 1, minutes=self.time_step * (j + 1)
                )
                if json_format is True:
                    iter_date = iter_date.isoformat().replace("T", " ")
                answer.append(iter_date)
        return answer

    def get_currency(self):
        return self.project.economic_data.currency

    @property
    def energy_vectors(self):
        """Return a list of energy vectors used in a scenario"""
        vectors = []
        for vector in self.bus_set.all().values_list("type", flat=True):
            if vector not in vectors:
                vectors.append(vector)
        return vectors

    def export(self, bind_project_data=False):
        """
        Parameters
        ----------
        bind_project_data : bool
            when True, the project data is saved along the scenario data
            Default: False.
        ...
        Returns
        -------
        A dict with the parameters describing a scenario model
        """
        dm = model_to_dict(self, exclude=["id"])
        dm["start_date"] = str(dm["start_date"])
        if bind_project_data is True:
            dm["project"] = self.project.export(bind_scenario_data=False)
        else:
            dm.pop("project")

        energy_model_assets = self.asset_set.all()
        dm["assets"] = []
        for asset in energy_model_assets:
            dm["assets"].append(asset.export())

        clinks = self.connectionlink_set.all()
        bus_ids = list(set(clinks.values_list("bus", flat=True)))
        busses = []
        for bus_id in bus_ids:
            bus = Bus.objects.get(id=bus_id)
            qs_hn = HeatingNetwork.objects.filter(id=bus.id)
            if qs_hn.exists():
                bus = qs_hn.get()
            busses.append(bus.export())
        dm["busses"] = busses
        return dm

    def to_datapackage(self, destination_path=None, n_timestamps=None):
        """

        Parameters
        ----------
        destination_path: Path
            Path where the datapackage should be saved
        n_timestamps: int
            Number of timesteps which should be considered for the exported datapackage
        Returns
        -------
        A Path to the scenario datapackage
        """

        if destination_path is None:
            with tempfile.TemporaryDirectory() as temp_dir:
                destination_path = Path(temp_dir)

        # Create a folder with a datapackage structure
        def clean_dir_str(name):
            # Remove spaces and slashes (can accidentally lead to subdirectories in datapackage)
            bad_chars = [" ", "/", "\\"]
            for char in bad_chars:
                name = name.replace(char, "_")

            return name

        clean_dir_name = clean_dir_str(self.name)

        scenario_folder = destination_path / f"scenario_{clean_dir_name}"

        datapackage_metadata_file = scenario_folder / "datapackage.json"

        data_folder = scenario_folder / "data"
        elements_folder = data_folder / "elements"
        sequences_folder = data_folder / "sequences"

        # create subfolders
        (scenario_folder / "scripts").mkdir(parents=True)
        elements_folder.mkdir(parents=True)
        sequences_folder.mkdir(parents=True)

        datapackage_metadata_dict = {
            "profile": "tabular-data-package",
            "name": f"scenario_{self.name}".replace(" ", "_"),
            "oemof_datapackage_version": "0.0.6b3",  # todo: update this one via a variable
            "resources": [],
        }

        # Save the project specifics
        proj = self.project
        proj_dp = proj.to_datapackage()
        resource_metadata = {
            "path": "data/project.csv",
            "profile": "tabular-data-resource",
            "name": "project",
            "format": "csv",
            "mediatype": "text/csv",
            "encoding": "utf-8",
            "schema": {"fields": [], "missingValues": [""]},
        }
        schema = infer_metadata(proj_dp)
        resource_metadata["schema"].update(schema)
        datapackage_metadata_dict["resources"].append(resource_metadata)

        out_path = data_folder / "project.csv"
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        df = pd.DataFrame([proj_dp])
        df.drop_duplicates("name").to_csv(out_path, index=False)

        # List all components of the scenario (except the busses)
        # TODO change this to get the Children Assets
        qs_assets = Asset.objects.filter(scenario=self)
        # List all distinct components' assettypes (or facade name) which are not children
        # The children assets are going to be processed by the parent asset `to_datapackage` method
        facade_names = (
            qs_assets.filter(parent_asset__isnull=True)
            .distinct()
            .values_list("asset_type__asset_type", flat=True)
        )

        bus_resource_records = []
        profile_resource_records = {}
        for facade_name in facade_names:
            resource_records = []
            bus_names = []
            profile_names = []
            resource_metadata = {
                "path": f"data/elements/{facade_name}.csv",
                "profile": "tabular-data-resource",
                "name": facade_name,
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "schema": {
                    "fields": [],
                    "missingValues": [""],
                    "primaryKey": "name",
                    "foreignKeys": [],
                },
            }

            AssetModel = ASSET_MAPPING.get(facade_name, Asset)

            for i, asset in enumerate(
                AssetModel.objects.filter(
                    asset_type__asset_type=facade_name, scenario=self
                )
            ):
                resource_rec, bus_resource_rec, profile_resource_rec = (
                    asset.to_datapackage()
                )
                resource_records.append(resource_rec)
                # those constitute the busses and sequences used by this asset
                bus_resource_records.extend(bus_resource_rec)
                bus_names.extend([b["name"] for b in bus_resource_rec])
                profile_resource_records.update(profile_resource_rec)
                profile_names.extend([k for k in profile_resource_rec.keys()])

            # Add the resource's instances to a file in the "elements" folder of the datapackage
            if resource_records:
                # TODO here we could write the schema explicitely, at least installed_capacity is erroneously taken as a string
                schema = infer_metadata(
                    merge_resource_records(resource_records), bus_names, profile_names
                )
                resource_metadata["schema"].update(schema)
                out_path = elements_folder / f"{facade_name}.csv"
                Path(out_path).parent.mkdir(parents=True, exist_ok=True)
                df_resource = pd.DataFrame(resource_records)
                df_resource.to_csv(out_path, index=False)

            datapackage_metadata_dict["resources"].append(resource_metadata)

        # Save all unique busses to a elements resource
        if bus_resource_records:
            resource_metadata = {
                "path": "data/elements/bus.csv",
                "profile": "tabular-data-resource",
                "name": "bus",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "schema": {
                    "fields": [],
                    "missingValues": [""],
                    "primaryKey": "name",
                    "foreignKeys": [],
                },
            }

            timeseries_foreign_keys = False
            for bus_resource_rec in bus_resource_records:
                absolute_losses = bus_resource_rec.get("absolute_losses", None)
                if isinstance(absolute_losses, Timeseries):
                    col = f"{absolute_losses.name}__{absolute_losses.id}"
                    bus_resource_rec["absolute_losses"] = col
                    profile_resource_records.update({col: absolute_losses.get_values})
                    timeseries_foreign_keys = True

            schema = infer_metadata(merge_resource_records(bus_resource_records))
            resource_metadata["schema"].update(schema)
            if timeseries_foreign_keys:
                resource_metadata["schema"]["foreignKeys"].append(
                    {"fields": "absolute_losses", "reference": {"resource": "profiles"}}
                )
            for field in resource_metadata["schema"]["fields"]:
                if field["name"] in (
                    "excess_cost",
                    "investment_fix_cost",
                    "annual_fix_cost",
                    "shortage_cost",
                ):
                    field["type"] = "number"
            resource_metadata
            datapackage_metadata_dict["resources"].append(resource_metadata)

            out_path = elements_folder / "bus.csv"
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            df_bus = pd.DataFrame(bus_resource_records)
            df_bus.drop_duplicates("name").to_csv(out_path, index=False)

        # Save all profiles to a sequences resource
        if profile_resource_records:
            resource_metadata = {
                "path": "data/sequences/profiles.csv",
                "profile": "tabular-data-resource",
                "name": "profiles",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "schema": {
                    "fields": [
                        {"name": "timeindex", "type": "string", "format": "default"}
                    ],
                    "missingValues": [""],
                },
            }
            for k in profile_resource_records:
                resource_metadata["schema"]["fields"].append(
                    {"name": k, "type": "number", "format": "default"}
                )
            datapackage_metadata_dict["resources"].append(resource_metadata)

            out_path = sequences_folder / "profiles.csv"
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            # add timestamps to the profiles
            profile_resource_records["timeindex"] = self.get_timestamps()
            try:
                df = pd.DataFrame(profile_resource_records)
            except ValueError as e:
                # If not all profiles have the same length we pad the shorter profiles with np.nan
                max_len = max(len(v) for v in profile_resource_records.values())
                profile_resource_records = {
                    k: v + [np.nan] * (max_len - len(v))
                    for k, v in profile_resource_records.items()
                }
                df = pd.DataFrame(profile_resource_records)
                logging.warning(
                    f"Some profiles have more timesteps that other profiles in scenario {self.name}({self.id}) --> the shorter profiles will be expanded with NaN values"
                )
            # TODO check if there are column duplicates

            # restrict the size of the profiles
            if n_timestamps is not None:
                df = df.iloc[:n_timestamps]
            df.set_index("timeindex").to_csv(out_path, index=True)

        datapackage_metadata_dict["resources"].sort(
            key=lambda x: (x["path"], x["name"])
        )
        # creating datapackage.json metadata file at the root of the datapackage
        with datapackage_metadata_file.open("w", encoding="utf-8") as file:
            json.dump(
                datapackage_metadata_dict, file, indent=4
            )  # , ensure_ascii=False)

        return scenario_folder

    def get_assets_timeseries(self):
        timeseries_ids = set()

        assets_list = []
        for asset_type, uuid in self.asset_set.all().values_list(
            "asset_type__asset_type", "unique_id"
        ):
            asset_type_model = ASSET_MAPPING.get(asset_type, Asset)
            concrete_asset = get_object_or_404(asset_type_model, unique_id=uuid)
            assets_list.append(concrete_asset)

        for hn in HeatingNetwork.objects.filter(scenario=self):
            assets_list.append(hn)

        for concrete_asset in assets_list:
            for field in concrete_asset._meta.get_fields():
                if (
                    isinstance(field, models.ForeignKey)
                    and field.related_model is Timeseries
                ):
                    timeseries = getattr(concrete_asset, field.name, None)

                    if timeseries is not None:
                        timeseries_ids.add(timeseries.pk)
        return timeseries_ids

    def to_jsonified_datapackage(
        self, destination_path=None, n_timestamps=None, store_database_record=False
    ):
        scenario_folder = self.to_datapackage(destination_path, n_timestamps)
        simulation_dp = json.loads(export_dp_to_json(scenario_folder))

        if store_database_record:
            ts_fks = {
                f"{k[0]}__{k[1]}": k[1]
                for k in Timeseries.objects.filter(
                    id__in=self.get_assets_timeseries()
                ).values_list("name", "id")
            }
            # Create a copy to store in the simulation field
            db_dp = copy.deepcopy(simulation_dp)
            # Replace timeseries data with Timeseries id references
            if "profiles" in db_dp.get("data", {}):
                # Remove foreignkey references that are not actually in the profile data
                unused_fks = [
                    key
                    for key in ts_fks
                    if key not in db_dp["data"]["profiles"]["columns_names"]
                ]
                for key in unused_fks:
                    ts_fks.pop(key)

                # Save the references in the profile data instead of all values
                db_dp["data"]["profiles"] = ts_fks

            # Save to datapackage field
            self.datapackage = db_dp
            self.save()
        return simulation_dp

    def rebuild_datapackage(self):
        """Rebuild datapackage including timeseries values from scenario datapackage saved to database, which
        only contains the timeseries foreignkeys instead of all values"""
        if not hasattr(self, "datapackage"):
            logging.warning(
                "Could not rebuild datapackage, as there is no previous datapackage data saved."
            )
            return None

        db_dp = self.datapackage
        ts_fks = db_dp["data"]["profiles"].values()
        ts_profiles = {
            f"{ts.name}__{ts.id}": ts.get_values
            for ts in Timeseries.objects.filter(id__in=ts_fks)
        }

        # Replace fks with timeseries data
        ts_df = pd.DataFrame(ts_profiles)

        df = ts_df.astype(str)

        # Check order of timeseries in dp schema (important for rebuilding)
        profiles_index = next(
            (
                ix
                for (ix, res) in enumerate(db_dp["metadata"]["resources"])
                if res["name"] == "profiles"
            ),
            None,
        )
        profiles_schema = db_dp["metadata"]["resources"][profiles_index]["schema"]
        profile_names_schema = [field["name"] for field in profiles_schema["fields"]]

        if "timeindex" in profile_names_schema:
            profile_names_schema.remove("timeindex")

        # Reorder dict columns to preserve datapackage order
        df = df[profile_names_schema]

        N = len(df.index)

        index = [str(idx) for idx in self.get_timestamps()]

        M = len(df.columns)

        if isinstance(df.columns, pd.MultiIndex):
            cols = [list(c) for c in df.columns]
        else:
            cols = list(df.columns)

        values = df.values.reshape((M * N,)).tolist()

        rebuilt_dp = copy.deepcopy(db_dp)
        rebuilt_dp["data"]["profiles"] = {
            "index": index,
            "columns_names": cols,
            "values": values,
        }
        return rebuilt_dp


def get_default_timeseries():
    return list([])


class Timeseries(models.Model):
    name = models.CharField(max_length=120, blank=True, default="")
    values = ArrayField(
        models.FloatField(), blank=False, default=get_default_timeseries
    )
    units = models.CharField(
        max_length=50, choices=TIMESERIES_UNITS, blank=True, null=True
    )
    category = models.CharField(
        max_length=50, choices=TIMESERIES_CATEGORIES, blank=True, null=True
    )
    asset_type = models.CharField(
        max_length=50,
        choices=TIMESERIES_ASSET_TYPES,
        blank=True,
        null=True,
    )
    generation_parameters = models.JSONField(
        blank=True,
        null=True,
    )
    description = models.TextField(
        blank=True,
        null=True,
    )

    # TODO user or scenario can be both null only if open_source attribute is True --> by way of saving
    # TODO if the timeseries is open_source and the user is deleted, the timeseries user should just be set to null,
    # otherwise the timeseries should be deleted
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True
    )
    # TODO check that if both a user and scenario are provided the scenario belongs to the user
    scenario = models.ForeignKey(
        Scenario, on_delete=models.CASCADE, null=True, blank=True
    )
    ts_type = models.CharField(max_length=12, choices=MVS_TYPE, blank=True, null=True)

    open_source = models.BooleanField(
        null=False, blank=False, choices=BOOL_CHOICES, default=False
    )

    # get this from the scenario
    start_date = models.DateTimeField(blank=True, default=None, null=True)
    end_date = models.DateTimeField(blank=True, default=None, null=True)
    time_step = models.IntegerField(
        blank=True, default=None, null=True, validators=[MinValueValidator(1)]
    )

    def __str__(self):
        return f"{self.name} ({self.pk})"

    def save(self, *args, **kwargs):
        # set time attributes
        # self.set_date_attributes_from_scenario()
        super().save(*args, **kwargs)

    def export(self):
        """
        Returns
        -------
        A dict with the parameters describing an asset type model
        """
        dm = model_to_dict(self, exclude=["id", "user", "scenario"])

        start_date = dm.get("start_date")
        end_date = dm.get("end_date")
        if isinstance(start_date, datetime.datetime):
            dm["start_date"] = str(start_date)
        if isinstance(end_date, datetime.datetime):
            dm["end_date"] = str(end_date)

        return dm

    @property
    def get_values(self):
        if self.ts_type == "scalar":
            n = self.scenario.get_num_timesteps
            answer = self.values * n
        else:
            answer = self.values
        return answer

    def compute_time_attribute_from_timestamps(self, timestamps):
        pass

    def compute_end_date_from_duration(self):
        duration = self.scenario.evaluated_period
        total_duration = timedelta(hours=self.time_step) * duration
        end_time = self.start_date + total_duration
        return end_time

    def set_date_attributes_from_scenario(self):
        if self.scenario is not None:
            self.start_date = self.scenario.start_date
            self.time_step = self.scenario.time_step
            self.end_date = self.compute_end_date_from_duration()


class ConnectionPort(models.Model):
    IN = "input"
    OUT = "output"
    DIRECTION_CHOICES = [(IN, "Asset Input"), (OUT, "Asset Output")]

    asset_type = models.ForeignKey(
        "AssetType",
        on_delete=models.CASCADE,
        related_name="ports",
    )
    num = models.PositiveSmallIntegerField(help_text="Port number (0 … n)")
    direction = models.CharField(
        max_length=6, choices=DIRECTION_CHOICES, help_text="Input or output"
    )
    label = models.CharField(
        max_length=60,
        help_text="e.g. name of attribute of facade",
    )

    energy_vector = models.CharField(max_length=20, choices=ENERGY_VECTOR)

    class Meta:
        unique_together = ("asset_type", "direction", "num")
        ordering = ["asset_type", "direction", "num"]

    def __str__(self):
        return f"{self.asset_type.asset_type} {self.direction}_{self.num}: ({self.label}, {self.energy_vector})"

    @property
    def port_key(self):
        return f"{self.direction}_{self.num}"

    def to_dict(self):
        return {f"{self.port_key}": (self.label, self.energy_vector)}


class AssetType(models.Model):
    asset_type = models.CharField(
        max_length=30, choices=ASSET_TYPE, null=False, unique=True
    )
    asset_category = models.CharField(max_length=30, choices=ASSET_CATEGORY)
    energy_vector = models.CharField(max_length=20, choices=ENERGY_VECTOR)
    mvs_type = models.CharField(max_length=20, choices=MVS_TYPE)
    # TODO Could be listCharField ...
    asset_fields = models.TextField(null=True)
    unit = models.CharField(max_length=30, null=True)

    @property
    def connection_ports(self):
        port_mapping = {}
        for port in self.ports.all():
            port_mapping.update(port.to_dict())
        return port_mapping

    @property
    def n_inputs(self):
        return self.ports.filter(direction="input").count()

    @property
    def n_outputs(self):
        return self.ports.filter(direction="output").count()

    def export(self):
        """
        Returns
        -------
        A dict with the parameters describing an asset type model
        """
        dm = model_to_dict(self, exclude=["id"])
        return dm

    @property
    def visible_fields(self):
        return self.asset_fields.replace("[", "").replace("]", "").split(",")

    def add_field(self, field_name):
        temp = self.visible_fields
        if field_name not in temp:
            temp.append(field_name)
            self.asset_fields = "[" + ",".join(temp) + "]"

    def remove_field(self, field_name):
        temp = self.visible_fields
        if field_name in temp:
            temp.pop(temp.index(field_name))
            self.asset_fields = "[" + ",".join(temp) + "]"


class TopologyNode(models.Model):
    name = models.CharField(max_length=60, null=False, blank=False)
    pos_x = models.FloatField(default=0.0)
    pos_y = models.FloatField(default=0.0)
    scenario = models.ForeignKey(
        Scenario, on_delete=models.CASCADE, null=False, blank=False
    )
    parent_asset = models.ForeignKey(
        to="Asset", on_delete=models.CASCADE, null=True, blank=True
    )

    class Meta:
        abstract = True


class ValueType(models.Model):
    type = models.CharField(max_length=30, null=False, unique=True)
    unit = models.CharField(max_length=30, null=True)


class Bus(TopologyNode):
    type = models.CharField(max_length=20, choices=ENERGY_VECTOR)
    # TODO now these parameters are useless ...
    input_ports = models.IntegerField(null=False, default=1)
    output_ports = models.IntegerField(null=False, default=1)

    def to_datapackage(self):
        dm = model_to_dict(self, fields=["type", "name"])
        dm["carrier"] = dm["type"]
        dm["type"] = "Bus"
        dm["balanced"] = "True"
        dm["excess_cost"] = 0
        dm["shortage_cost"] = None
        dm["absolute_losses"] = None  # parameter from HeatingNetwork
        dm["investment_fix_cost"] = None  # parameter from HeatingNetwork
        dm["annual_fix_cost"] = None  # parameter from HeatingNetwork
        return dm

    def export(self):
        bus_data = model_to_dict(
            self, exclude=["id", "parent_asset", "scenario", "bus_ptr"]
        )
        bus_data["inputs"] = []
        bus_data["outputs"] = []
        for connection in self.connectionlink_set.all():
            if connection.flow_direction == "A2B":
                bus_data["inputs"].append(connection.export())
            elif connection.flow_direction == "B2A":
                bus_data["outputs"].append(connection.export())
        return bus_data


class Asset(TopologyNode):
    unique_id = models.CharField(
        max_length=120, default=uuid.uuid4, unique=True, editable=False
    )
    capex_fix = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )  # development_costs
    capex_spec = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )  # specific_costs
    opex_spec = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )  # specific_costs_om
    variable_costs = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )  # dispatch_price
    lifetime = models.IntegerField(
        null=True, blank=False, validators=[MinValueValidator(0)]
    )
    input_timeseries_old = models.TextField(
        null=True, blank=False
    )  # , validators=[validate_timeseries])
    input_timeseries = models.ForeignKey(
        Timeseries, on_delete=models.CASCADE, null=True, blank=False
    )
    crate_asset = models.FloatField(
        null=True, blank=False, default=1, validators=[MinValueValidator(0.0)]
    )
    efficiency = models.TextField(null=True, blank=False)
    # used in the case of transformers with one input and two outputs
    # or two inputs and one output
    efficiency_multiple = models.TextField(null=True, blank=False)

    soc_max_asset = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    soc_min_asset = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    dispatchable = models.BooleanField(
        null=True, blank=False, choices=TRUE_FALSE_CHOICES, default=None
    )
    maximum_capacity = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )
    energy_price_asset = models.TextField(null=True, blank=False)
    feedin_tariff_asset = models.TextField(null=True, blank=False)

    feedin_cap_asset = models.FloatField(
        default=None, null=True, blank=True, validators=[MinValueValidator(0.0)]
    )

    peak_demand_pricing_asset = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )
    peak_demand_pricing_period_asset = models.SmallIntegerField(
        null=True, blank=False, validators=[MinValueValidator(0)]
    )
    renewable_share_asset = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    renewable_asset = models.BooleanField(
        null=True, blank=False, choices=TRUE_FALSE_CHOICES, default=None
    )
    asset_type = models.ForeignKey(
        AssetType, on_delete=models.CASCADE, null=False, blank=True
    )
    optimize_cap = models.BooleanField(
        null=True, blank=False, choices=BOOL_CHOICES, default=False
    )
    installed_capacity = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )
    age_installed = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )

    thermal_loss_rate_asset = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )
    fixed_thermal_losses_relativeA = models.TextField(null=True, blank=False)
    fixed_thermal_losses_absoluteA = models.TextField(null=True, blank=False)

    full_load_hours_max_asset = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )

    @property
    def fields(self):
        return [f.name for f in self._meta.fields + self._meta.many_to_many]

    def get_field_value(self, field_name):
        # TODO adapt this
        answer = getattr(self, field_name)
        if field_name in (
            "efficiency",
            "efficiency_multiple",
            "input_timeseries_old",
        ):
            if answer:
                try:
                    answer = float(answer)
                except ValueError:
                    answer = json.loads(answer)
        return answer

    @property
    def visible_fields(self):
        visible_fields = self.asset_type.visible_fields
        # renaming the model variable might be too dangerous with existing database
        if "optimize_cap" in visible_fields:
            visible_fields[visible_fields.index("optimize_cap")] = "optimize_capacity"
        return visible_fields

    def has_parameter(self, param_name):
        return param_name in self.visible_fields

    def parameter_path(self, param_name):
        # TODO for storage
        if self.has_parameter(param_name):
            # TODO if (unit, value) formatting, add "value" at the end
            if self.asset_type.asset_category == "energy_provider":
                asset_category = "energy_providers"
            else:
                asset_category = self.asset_type.asset_category
            # renaming the model variable might be too dangerous with existing database
            if param_name == "optimize_cap":
                param_name = "optimize_capacity"
            answer = (asset_category, self.name, param_name)
        else:
            answer = None
        return answer

    @property
    def is_provider(self):
        return self.asset_type.asset_type in ["dso", "gas_dso", "h2_dso", "heat_dso"]

    @property
    def is_storage(self):
        return self.asset_type.asset_category == "energy_storage"

    @property
    def timestamps(self):
        return self.scenario.get_timestamps()

    @property
    def input_timeseries_values(self):
        if self.is_input_timeseries_empty() is False:
            answer = self.input_timeseries.get_values
        else:
            answer = []
        return answer

    @property
    def timeseries_fields(self):
        AssetModel = ASSET_MAPPING.get(self.asset_type.asset_type, Asset)
        return [
            field.name
            for field in AssetModel._meta.get_fields()
            if isinstance(field, models.ForeignKey)
            and field.related_model is Timeseries
        ]

    def to_datapackage(self):
        """Return the asset's attributes in a datapackage form"""
        dp = {"type": self.asset_type.asset_type}

        if (
            "demand" not in self.asset_type.asset_type
            and "dso" not in self.asset_type.asset_type
            and self.asset_type.asset_type not in NO_INVEST_ASSETS
        ):
            dp["project_data"] = self.scenario.project.name
        # to collect the timeseries used by the asset
        profile_resource_rec = {}

        # Storage assets are the only one to have children (namely `capacity`, `charge` and `discharge`
        qs_children = Asset.objects.filter(parent_asset__id=self.id)
        if qs_children.exists():
            print(
                f"There are still existing children for assets: {','.join([str(i) for i in qs_children.values_list('name')])}!"
            )

        attributes = self.asset_type.visible_fields

        asset_type = ASSET_MAPPING.get(self.asset_type.asset_type, Asset)
        existing_asset = get_object_or_404(asset_type, unique_id=self.unique_id)

        for field in attributes:
            # remove optimize cap from the datapackage -> only used for GUI setting, eesyplan only takes installed/maximum capacity
            if field not in [
                "dispatchable",
                "optimize_cap",
            ]:  # TODO remove this when `dispatchable` not a visible field anymore
                value = getattr(existing_asset, field)
                # if the field is a candidate for a scalar/list
                if isinstance(value, str) and field != "name":
                    try:
                        value = json.loads(value)
                        if isinstance(value, list):
                            col = f"{self.name}__{field}"
                            profile_resource_rec[col] = value
                            value = col
                    except json.decoder.JSONDecodeError:
                        pass

                elif isinstance(value, Timeseries):
                    col = f"{value.name}__{value.id}"
                    profile_resource_rec[col] = value.get_values
                    value = col

                dp[field] = value

        if "optimize_cap" in attributes:
            optimize_cap = existing_asset.optimize_cap

            if optimize_cap is True:
                if "installed_capacity" in attributes:
                    dp["installed_capacity"] = None
            elif "maximum_capacity" in attributes:
                dp["maximum_capacity"] = None
        # to collect the bus(ses) used by the asset
        bus_resource_rec = []

        qs_unmapped_ports = self.connectionlink_set.filter(
            asset_connection_port="no_mapping"
        )
        for connection in qs_unmapped_ports:
            connection.assign_port_if_missing()

        if hasattr(self.asset_type, "connection_ports"):
            # port mapping contains the information to what bus is expected to be connected to which port
            port_mapping = self.asset_type.connection_ports
            for port, info in port_mapping.items():
                field, energy_vector = info
                if "output" in port:
                    direction = "A2B"
                elif "input" in port:
                    direction = "B2A"
                # find out which bus is actually connected to the given asset's port on the GUI
                qs_bus = self.connectionlink_set.filter(
                    flow_direction=direction, asset_connection_port=port
                )
                if qs_bus.exists():
                    connection = qs_bus.get()
                    dp[field] = connection.bus.name
                    qs_hn = HeatingNetwork.objects.filter(id=connection.bus.id)
                    if qs_hn.exists():
                        bus_resource_rec.append(qs_hn.get().to_datapackage())
                    else:
                        bus_resource_rec.append(connection.bus.to_datapackage())
                else:
                    dp[field] = None
                    # TODO here for DSO one might need to make the in and out connexions explicit or arrange things here
        else:
            connections = self.connectionlink_set.all()
            # here assets only have maximum one input port and/or one output port in the GUI. One can still connect several link to a single port,
            # however the information to which port should be connected a given bus is not accessible.
            for i, c in enumerate(connections.filter(flow_direction="A2B")):
                field = f"output_{i + 1}"
                dp[field] = c.bus.name
                bus_resource_rec.append(c.bus.to_datapackage())

            for i, c in enumerate(connections.filter(flow_direction="B2A")):
                field = f"input_{i + 1}"
                dp[field] = c.bus.name
                bus_resource_rec.append(c.bus.to_datapackage())

        if self.asset_type.asset_type in ("shortage", "excess"):
            dp["cost"] = dp.pop("variable_costs")

        return dp, bus_resource_rec, profile_resource_rec

    def export(self, connections=False):
        """
        Returns
        -------
        A dict with the parameters describing an asset model
        """

        fields = (
            self.asset_type.asset_fields.replace("[", "").replace("]", "").split(",")
        )
        fields += ["name", "pos_x", "pos_y"]
        # TODO use get_asset_or_404 here (move if from projects/forms.py)
        AssetModel = ASSET_MAPPING.get(self.asset_type.asset_type, Asset)
        existing_asset = get_object_or_404(AssetModel, unique_id=self.unique_id)
        dm = model_to_dict(existing_asset, fields=fields)
        dm["asset_info"] = self.asset_type.export()

        cop_parameters = COPCalculator.objects.filter(asset=self)
        if cop_parameters.exists():
            dm["COP_parameters"] = cop_parameters.get().export()

        # check for parent assets
        if self.parent_asset is not None:
            dm["parent_asset"] = self.parent_asset.name

        for field in self.timeseries_fields:
            if getattr(existing_asset, field) is not None:
                input_ts = Timeseries.objects.filter(id=dm[field])
                if input_ts.exists():
                    dm[field] = input_ts.get().export()

        # TODO add connections here if True, then one can recreate the asset

        return dm

    def is_input_timeseries_empty(self):
        return self.input_timeseries is None


# PROTOCOL
# 1)
# a) write a new class which inherits from Asset with the new needed fields
# b) add the fields within the Asset class
# 2) add an asset_type for this new component with their visible fields (under static/resources/assettypes_list.csv)


class Commodity(Asset):
    full_load_time_max = models.FloatField(
        null=True, blank=True, validators=[MinValueValidator(0.0)]
    )
    commodity_type = models.CharField(max_length=30, null=True, blank=True)

    def to_datapackage(self):
        dm, bus_resource_rec, profile_resource_rec = super().to_datapackage()
        dm["capacity"] = dm.pop("installed_capacity")
        dm["variable_costs"] = dm.pop("capex_spec")
        dm["commodity"] = "Heat"  # dm.pop("commodity_type")
        dm["bus_out"] = dm.pop("bus_out_fuel")
        return dm, bus_resource_rec, profile_resource_rec


class CHP(Asset):
    # mirrors the parameters of oemof.eesyplan ChpVariableRatio
    efficiency_electricity_state_a = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="efficiency_electricity_state_a_set",
    )
    efficiency_electricity_state_b = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="efficiency_electricity_state_b_set",
    )
    efficiency_heat_state_a = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="efficiency_heat_state_a_set",
    )
    efficiency_heat_state_b = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="efficiency_heat_state_b_set",
    )

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once chp drops MVS support for good.

        if self.efficiency_electricity_state_a is not None:
            el_efficiency_no_heat = np.squeeze(
                np.array(self.efficiency_electricity_state_a.get_values)
            )
        else:
            el_efficiency_no_heat = np.array([np.nan] * self.scenario.get_num_timesteps)

        if self.efficiency_heat_state_b is not None:
            th_efficiency_max_heat = np.squeeze(
                np.array(self.efficiency_heat_state_b.get_values)
            )
        else:
            th_efficiency_max_heat = np.array(
                [np.nan] * self.scenario.get_num_timesteps
            )

        if self.efficiency_electricity_state_b is not None:
            beta = (
                el_efficiency_no_heat
                - np.array(self.efficiency_electricity_state_b.get_values)
            ) / th_efficiency_max_heat
            beta = beta[0]
        else:
            beta = None

        self.efficiency = el_efficiency_no_heat.tolist()
        self.efficiency_multiple = th_efficiency_max_heat.tolist()
        self.thermal_loss_rate_asset = float(beta) if beta else None
        super().save(*args, **kwargs)

    @staticmethod
    def get_custom_form_fields():
        from projects.helpers import TimeseriesField

        return {
            "efficiency_heat_state_a": TimeseriesField(
                min=0,
                max=1,
                param_name="efficiency_heat_state_a",
            ),
            "efficiency_heat_state_b": TimeseriesField(
                min=0,
                max=1,
                param_name="efficiency_heat_state_b",
            ),
            "efficiency_electricity_state_b": TimeseriesField(
                min=0,
                max=1,
                param_name="efficiency_electricity_state_b",
            ),
            "efficiency_electricity_state_a": TimeseriesField(
                min=0,
                max=1,
                param_name="efficiency_electricity_state_a",
            ),
        }


class CHPFixedRatio(Asset):
    # mirrors the parameters of oemof.eesyplan ChpVariableRatio
    # previously conversion_factor_to_electricity
    efficiency_electricity_chp = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    # previously conversion_factor_to_electricity
    efficiency_heat_chp = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once chp drops MVS support for good.
        self.efficiency = self.efficiency_electricity_chp
        self.efficiency_multiple = self.efficiency_heat_chp
        super().save(*args, **kwargs)


class HeatPump(Asset):
    # mirrors the parameters of oemof.eesyplan ChpVariableRatio
    cop = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
    )

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once chp drops MVS support for good.
        self.efficiency = self.cop.values
        super().save(*args, **kwargs)

    @staticmethod
    def get_custom_form_fields():
        from projects.helpers import TimeseriesField

        return {
            "cop": TimeseriesField(
                min=1,
                param_name="cop",
            )
        }


class Electrolyzer(Asset):
    # mirrors the parameters of oemof.eesyplan ChpVariableRatio
    efficiency_heat = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once electrolyzer drops MVS support for good.
        self.efficiency_multiple = str(self.efficiency_heat)
        super().save(*args, **kwargs)

    @staticmethod
    def get_custom_form_fields():
        return {
            "efficiency_heat": FloatField(
                min_value=0,
                max_value=1.0,
            )
        }


class DSO(Asset):
    # mirrors the parameters of oemof.eesyplan dso
    energy_price = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="dso_energy_price_set",
    )

    feedin_tariff = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="dso_feedin_tariff_set",
    )

    maximum_feedin_capacity = models.FloatField(
        default=None, null=True, blank=True, validators=[MinValueValidator(0.0)]
    )

    peak_demand_pricing = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )
    peak_demand_pricing_period = models.SmallIntegerField(
        null=True,
        blank=False,
        choices=((1, 1), (2, 2), (3, 3), (4, 4), (6, 6), (12, 12)),
        validators=[MinValueValidator(0)],
    )
    renewable_share = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    energy_vector = models.CharField(
        max_length=20, choices=ENERGY_VECTOR, default="electricity"
    )

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once dso drops MVS support for good.
        if self.energy_price:
            energy_price = self.energy_price.get_values
        else:
            energy_price = None
        self.energy_price_asset = energy_price
        if self.feedin_tariff:
            feedin_tariff = self.feedin_tariff.get_values
        else:
            feedin_tariff = None
        self.feedin_tariff_asset = feedin_tariff
        self.feedin_cap_asset = self.maximum_feedin_capacity
        self.peak_demand_pricing_asset = self.peak_demand_pricing
        self.peak_demand_pricing_period_asset = self.peak_demand_pricing_period
        self.renewable_share_asset = self.renewable_share
        self.optimize_cap = False
        super().save(*args, **kwargs)

    @staticmethod
    def get_custom_form_fields():
        from projects.helpers import TimeseriesField

        return {
            "energy_price": TimeseriesField(
                param_name="energy_price",
            ),
            "feedin_tariff": TimeseriesField(
                param_name="feedin_tariff",
            ),
        }

    def to_datapackage(self):
        dm, bus_resource_rec, profile_resource_rec = super().to_datapackage()
        dm.pop("renewable_share")
        return dm, bus_resource_rec, profile_resource_rec


class DSOH2(Asset):
    # mirrors the parameters of oemof.eesyplan dso
    energy_price = models.FloatField(null=True, blank=False)
    feedin_tariff = models.FloatField(null=True, blank=False)

    renewable_share = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    energy_vector = models.CharField(max_length=20, choices=ENERGY_VECTOR, default="H2")

    def __init__(self, *args, **kwargs):
        if "energy_price" in kwargs:
            energy_price = kwargs["energy_price"]
            if isinstance(energy_price, Timeseries):
                if energy_price.ts_type != "scalar":
                    logging.warning(
                        "The energy_price recieved a list of value when it only expected a float, taking the first value"
                    )
                energy_price = energy_price.values[0]
            elif isinstance(energy_price, str):
                energy_price = float(energy_price)
            self.energy_price = energy_price
        super().__init__(*args, **kwargs)

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once dso drops MVS support for good.
        self.energy_price_asset = self.energy_price
        self.renewable_share_asset = self.renewable_share
        self.optimize_cap = False
        super().save(*args, **kwargs)

    def to_datapackage(self):
        dm, bus_resource_rec, profile_resource_rec = super().to_datapackage()
        dm.pop("renewable_share")
        return dm, bus_resource_rec, profile_resource_rec


class DSOGas(Asset):
    # mirrors the parameters of oemof.eesyplan dso
    energy_price = models.FloatField(null=True, blank=False)
    feedin_tariff = models.FloatField(null=True, blank=False)

    renewable_share = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    energy_vector = models.CharField(
        max_length=20, choices=ENERGY_VECTOR, default="Gas"
    )

    def __init__(self, *args, **kwargs):
        if "energy_price" in kwargs:
            energy_price = kwargs["energy_price"]
            if isinstance(energy_price, Timeseries):
                if energy_price.ts_type != "scalar":
                    logging.warning(
                        "The energy_price recieved a list of value when it only expected a float, taking the first value"
                    )
                energy_price = energy_price.values[0]
            elif isinstance(energy_price, str):
                energy_price = float(energy_price)
            self.energy_price = energy_price
        super().__init__(*args, **kwargs)

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once dso drops MVS support for good.
        self.energy_price_asset = self.energy_price
        self.renewable_share_asset = self.renewable_share
        self.optimize_cap = False
        super().save(*args, **kwargs)

    def to_datapackage(self):
        dm, bus_resource_rec, profile_resource_rec = super().to_datapackage()
        dm.pop("renewable_share")
        return dm, bus_resource_rec, profile_resource_rec


class DSOHeat(Asset):
    # mirrors the parameters of oemof.eesyplan dso
    energy_price = models.FloatField(null=True, blank=False)
    feedin_tariff = models.FloatField(null=True, blank=False)

    renewable_share = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    energy_vector = models.CharField(
        max_length=20, choices=ENERGY_VECTOR, default="Heat"
    )

    def __init__(self, *args, **kwargs):
        if "energy_price" in kwargs:
            energy_price = kwargs["energy_price"]
            if isinstance(energy_price, Timeseries):
                if energy_price.ts_type != "scalar":
                    logging.warning(
                        "The energy_price recieved a list of value when it only expected a float, taking the first value"
                    )
                energy_price = energy_price.values[0]
            elif isinstance(energy_price, str):
                energy_price = float(energy_price)
            self.energy_price = energy_price
        super().__init__(*args, **kwargs)

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once dso drops MVS support for good.
        self.energy_price_asset = self.energy_price
        self.renewable_share_asset = self.renewable_share
        self.optimize_cap = False
        super().save(*args, **kwargs)

    def to_datapackage(self):
        dm, bus_resource_rec, profile_resource_rec = super().to_datapackage()
        dm.pop("renewable_share")
        return dm, bus_resource_rec, profile_resource_rec


class ElectricalStorage(Asset):
    soc_max = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    soc_min = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    loss_rate = models.FloatField(
        null=True,
        blank=False,
        default=0,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    efficiency_charge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    efficiency_discharge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    c_rate_charge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    c_rate_discharge = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )

    initial_storage_level = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )

    end_storage_level = models.BooleanField(
        default=True,
        blank=True,
        choices=BOOL_CHOICES,
        verbose_name=_("Balance end storage level"),
    )

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once storage drops MVS support for good.
        self.soc_min_asset = self.soc_min
        self.soc_max_asset = self.soc_max
        self.crate_asset = self.c_rate_charge
        super().save(*args, **kwargs)


class FuelStorage(Asset):
    soc_max = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    soc_min = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    loss_rate = models.FloatField(
        null=True,
        blank=False,
        default=0,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    efficiency_charge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    efficiency_discharge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    c_rate_charge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    c_rate_discharge = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once storage drops MVS support for good.
        self.soc_min_asset = self.soc_min
        self.soc_max_asset = self.soc_max
        self.crate_asset = self.c_rate_charge
        super().save(*args, **kwargs)


class HydrogenStorage(Asset):
    soc_max = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    soc_min = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    loss_rate = models.FloatField(
        null=True,
        blank=False,
        default=0,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    efficiency_charge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    efficiency_discharge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    c_rate_charge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    c_rate_discharge = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once storage drops MVS support for good.
        self.soc_min_asset = self.soc_min
        self.soc_max_asset = self.soc_max
        self.crate_asset = self.c_rate_charge
        super().save(*args, **kwargs)


class ThermalStorage(Asset):
    soc_max = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    soc_min = models.FloatField(
        null=True,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    # sqrt of efficiency in asset
    efficiency_charge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    # sqrt of efficiency in asset
    efficiency_discharge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    c_rate_charge = models.FloatField(
        null=True,
        blank=False,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    c_rate_discharge = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    # previously thermal_loss_rate
    loss_rate = models.FloatField(
        null=True, blank=False, validators=[MinValueValidator(0.0)]
    )
    # previously fixed_thermal_losses_relative
    fixed_losses_relative = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="fixed_losses_relative_set",
    )
    # previously fixed_thermal_losses_absolute
    fixed_losses_absolute = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="fixed_losses_absolute_set",
    )

    initial_storage_level = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )

    end_storage_level = models.BooleanField(
        default=True,
        blank=True,
        choices=BOOL_CHOICES,
        verbose_name=_("Balance end storage level"),
    )

    def save(self, *args, **kwargs):
        # keep the MVS-era Asset fields in sync so the MVS dto export path
        # (projects/dtos.py, which reads these directly off the base Asset)
        # keeps working. Remove once storage drops MVS support for good.
        self.soc_min_asset = self.soc_min
        self.soc_max_asset = self.soc_max
        self.crate_asset = self.c_rate_charge
        self.thermal_loss_rate_asset = self.loss_rate

        if self.fixed_losses_relative:
            fixed_losses_relative = self.fixed_losses_relative.get_values
        else:
            fixed_losses_relative = None

        self.fixed_thermal_losses_relativeA = fixed_losses_relative
        super().save(*args, **kwargs)

    @staticmethod
    def get_custom_form_fields():
        from projects.helpers import TimeseriesField

        return {
            "fixed_losses_absolute": TimeseriesField(
                min=0.0,
                param_name="fixed_losses_absolute",
            ),
            "fixed_losses_relative": TimeseriesField(
                min=0.0,
                max=1.0,
                param_name="fixed_losses_relative",
            ),
        }


class HeatingNetwork(Bus):
    absolute_losses = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
    )

    unique_id = models.CharField(
        max_length=120, default=uuid.uuid4, unique=True, editable=False
    )

    asset_type = models.ForeignKey(
        AssetType, on_delete=models.CASCADE, null=False, blank=True
    )

    investment_fix_cost = models.FloatField(
        null=True,
        default=0.0,
    )
    annual_fix_cost = models.FloatField(
        null=True,
        default=0.0,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.asset_type = AssetType.objects.get(asset_type="heating_network")
        self.type = "Heat"

    def to_datapackage(self):
        dm = super().to_datapackage()
        dm["carrier"] = None
        dm["balanced"] = None
        dm["type"] = "HeatingNetwork"
        dm["absolute_losses"] = self.absolute_losses
        dm["investment_fix_cost"] = self.investment_fix_cost
        dm["annual_fix_cost"] = self.annual_fix_cost
        return dm

    def export(self):
        """
        Returns
        -------
        A dict with the parameters describing an asset type model
        """
        dm = super().export()
        field = "absolute_losses"
        input_ts = Timeseries.objects.filter(id=dm[field])
        if input_ts.exists():
            dm[field] = input_ts.get().export()
        dm["asset_type"] = self.asset_type.asset_type
        return dm

    @staticmethod
    def get_custom_form_fields():
        from projects.helpers import TimeseriesField

        return {
            "absolute_losses": TimeseriesField(
                default=0.0,
                min=0.0,
                param_name="absolute_losses",
            )
        }

    @property
    def is_provider(self):
        return False

    @property
    def is_storage(self):
        return False


class HeatingPipe(Asset):
    absolute_losses = models.FloatField(
        null=True,
        blank=True,
        # validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )

    relative_losses = models.FloatField(
        null=True,
        default=0.0,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    return_pipe = models.BooleanField(
        default=True,
        blank=True,
        choices=BOOL_CHOICES,
        # verbose_name=_("Balance end storage level"),
    )


class Sink(Asset):
    minimum = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="minimum_set",
    )
    maximum = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="maximum_set",
    )
    fix = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
        related_name="fix_set",
    )
    positive_gradient_limit = models.FloatField(
        null=True,
        blank=True,
    )
    negative_gradient_limit = models.FloatField(
        null=True,
        blank=True,
    )
    full_load_time_max = models.FloatField(
        null=True,
        blank=True,
    )
    full_load_time_min = models.FloatField(
        null=True,
        blank=True,
    )

    integer = models.BooleanField(
        default=False,
        blank=True,
        choices=TRUE_FALSE_STRICT_CHOICES,
    )

    @staticmethod
    def get_custom_form_fields():
        from projects.helpers import TimeseriesField

        return {
            "minimum": TimeseriesField(
                default=0.0,
                min=0.0,
                max=1.0,
                param_name="minimum",
            ),
            "maximum": TimeseriesField(
                default=1.0,
                min=0.0,
                max=1.0,
                param_name="maximum",
            ),
            "fix": TimeseriesField(
                default=1.0,
                min=0.0,
                max=1.0,
                param_name="fix",
                required=False,
            ),
        }


class AuxiliaryHeat(Asset):
    auxiliary_heat_fraction = models.ForeignKey(
        Timeseries,
        on_delete=models.CASCADE,
        null=True,
        blank=False,
    )

    @staticmethod
    def get_custom_form_fields():
        from projects.helpers import TimeseriesField

        return {
            "auxiliary_heat_fraction": TimeseriesField(
                param_name="auxiliary_heat_fraction",
            )
        }


# TODO here add the models mapping (maybe there is a smarter way to do this)
ASSET_MAPPING = {
    "commodity": Commodity,
    "chp": CHP,
    "chp_fixed_ratio": CHPFixedRatio,
    "heat_pump": HeatPump,
    "electrolyzer": Electrolyzer,
    "dso": DSO,
    "gas_dso": DSOGas,
    "heat_dso": DSOHeat,
    "h2_dso": DSOH2,
    "bess": ElectricalStorage,
    "h2ess": HydrogenStorage,
    "gess": FuelStorage,
    "hess": ThermalStorage,
    "heating_pipe": HeatingPipe,
    "heating_network": HeatingNetwork,
    "sink": Sink,
    "auxiliary_heat": AuxiliaryHeat,
}

# Map every asset type to its eesyplan component. Used primarily to correctly assign the parameters metadata from eesyplan-parameters-list.csv
ASSET_TYPE_TO_EESYPLAN_COMPONENT = {
    "dso": "DsoElectricity",
    "gas_dso": "DsoFuel",
    "h2_dso": "DsoHydrogen",
    "heat_dso": "DsoHeat",
    "demand": "ElectricityDemand",
    "gas_demand": "FuelDemand",
    "h2_demand": "H2Demand",
    "heat_demand": "HeatDemand",
    "electrical_transformer": "ElectricalTransformator",
    "diesel_generator": "FuelGenerator",
    "fuel_cell": "FuelCell",
    "gas_boiler": "Boiler",
    "electrolyzer": "Electrolyzer",
    "heat_pump": "HeatPump",
    "pv_plant": "PvPlant",
    "wind_plant": "WindTurbine",
    "biogas_plant": "BiogasPlant",
    "geothermal_conversion": "GeothermalPlant",
    "solar_thermal_plant": "SolarThermalPlant",
    "bess": "ElectricalStorage",
    "gess": "FuelStorage",
    "h2ess": "HydrogenStorage",
    "hess": "ThermalStorage",
    "chp_fixed_ratio": "ChpFixedRatio",
    "chp": "ChpVariableRatio",
    "commodity": "Commodity",
    "heating_pipe": "HeatingPipe",
    "heating_network": "HeatingNetwork",
    "sink": "Sink",
    "auxiliary_heat": "AuxiliaryHeat",
    "excess": "Excess",
    "shortage": "Shortage",
}


def get_assets_timeseries(scenario):
    timeseries_ids = set()

    for asset_type, uuid in scenario.asset_set.all().values_list(
        "asset_type__asset_type", "unique_id"
    ):
        asset_type_model = ASSET_MAPPING.get(asset_type, Asset)
        concrete_asset = get_object_or_404(asset_type_model, unique_id=uuid)
        for field in concrete_asset._meta.get_fields():
            if (
                isinstance(field, models.ForeignKey)
                and field.related_model is Timeseries
            ):
                timeseries = getattr(concrete_asset, field.name, None)

                if timeseries is not None:
                    timeseries_ids.add(timeseries.pk)

    return timeseries_ids


class COPCalculator(models.Model):
    scenario = models.ForeignKey(
        Scenario, on_delete=models.CASCADE, null=False, blank=False
    )
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, null=True, blank=True)

    temperature_high = models.TextField(null=False, blank=False)
    temperature_low = models.TextField(null=False, blank=False)

    temp_threshold_icing = quality_grade = models.FloatField(
        null=True, default=2, validators=[MinValueValidator(-273.15)]
    )

    quality_grade = models.FloatField(
        null=True,
        default=1,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    factor_icing = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )

    mode = models.CharField(max_length=20, choices=COP_MODES)

    @property
    def temp_high(self):
        try:
            answer = json.loads(self.temperature_high)
        except json.decoder.JSONDecodeError:
            answer = []
        if isinstance(answer, float):
            answer = [answer]
        return answer

    @property
    def temp_low(self):
        try:
            answer = json.loads(self.temperature_low)
        except json.decoder.JSONDecodeError:
            answer = []
        if isinstance(answer, float):
            answer = [answer]
        return answer

    def calc_cops(self):
        cops = calculate_cop_simple(
            temperature_source=self.temp_low,
            temperature_supply=self.temp_high,
            quality_factor=self.quality_grade,
        )
        if len(cops) == 1:
            cops = cops[0]
        else:
            cops = cops.tolist()
        return cops

    def export(self):
        dm = model_to_dict(self, exclude=["id", "scenario", "asset"])
        return dm


class ConnectionLink(models.Model):
    bus = models.ForeignKey(Bus, on_delete=models.CASCADE, null=False)
    bus_connection_port = models.CharField(null=False, max_length=12)
    asset = models.ForeignKey(Asset, on_delete=models.CASCADE, null=False)
    asset_connection_port = models.CharField(
        null=False, default="no_mapping", max_length=12
    )
    flow_direction = models.CharField(max_length=15, choices=FLOW_DIRECTION, null=False)
    scenario = models.ForeignKey(Scenario, on_delete=models.CASCADE, null=False)

    def export(self):
        """
        Returns
        -------
        A dict with the parameters describing a connectionlink model
        """
        dm = model_to_dict(self, exclude=["id", "scenario", "bus"])
        dm["asset"] = self.asset.name
        return dm

    def __str__(self):
        asset_connection_port = self.asset_connection_port
        if self.flow_direction == "A2B":
            if asset_connection_port == "no_mapping":
                asset_connection_port = "output_1"
            return f"{self.asset.name}.{asset_connection_port} → {self.bus.name}.{self.bus_connection_port} (scenario {self.scenario.name})"
        else:
            if asset_connection_port == "no_mapping":
                asset_connection_port = "input_1"
            return f"{self.bus.name}.{self.bus_connection_port} → {self.asset.name}.{asset_connection_port} (scenario {self.scenario.name})"

    def assign_port_if_missing(self):
        asset_connection_port = self.asset_connection_port
        flow_direction = self.flow_direction
        if asset_connection_port == "no_mapping":
            logging.warning(
                "A connection had no mapping to asset port, probably old scenario, assigning a mapping ..."
            )

            energy_vector = self.bus.type
            asset_type = self.asset.asset_type
            if flow_direction == "A2B":
                asset_connection_port = "output_1"
                if asset_type.n_outputs > 1:
                    qs = asset_type.ports.filter(
                        energy_vector=energy_vector, direction="output"
                    )
                    if qs.exists():
                        asset_connection_port = qs.first().port_key
                    else:
                        logging.warning(
                            f"No output port with energy carrier for {energy_vector} found within the port mapping of the component {db_connection.asset.name}"
                        )

            elif flow_direction == "B2A":
                asset_connection_port = "input_1"
                if asset_type.n_inputs > 1:
                    qs = asset_type.ports.filter(
                        energy_vector=energy_vector, direction="input"
                    )
                    if qs.exists():
                        asset_connection_port = qs.first().port_key
                    else:
                        logging.warning(
                            f"No input port with energy carrier for {energy_vector} found within the port mapping of the component {db_connection.asset.name}"
                        )
            self.asset_connection_port = asset_connection_port
            self.save(update_fields=["asset_connection_port"])
            logging.warning(
                f"... the asset {self.asset.name} port to connect to the bus {self.bus.name} was set to {asset_connection_port}"
            )
        return asset_connection_port


class Constraint(models.Model):
    scenario = models.ForeignKey(Scenario, on_delete=models.CASCADE, null=False)
    activated = models.BooleanField(
        null=True, blank=False, choices=BOOL_CHOICES, default=False
    )

    class Meta:
        abstract = True


class MinRenewableConstraint(Constraint):
    value = models.FloatField(
        null=False,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
        default=0.2,
    )
    unit = models.CharField(max_length=6, default="factor", editable=False)
    name = models.CharField(
        max_length=30, default="minimal_renewable_factor", editable=False
    )


class MaxEmissionConstraint(Constraint):
    value = models.FloatField(
        null=False, blank=False, validators=[MinValueValidator(0.0)], default=0.0
    )
    unit = models.CharField(max_length=9, default="kgCO2eq/a", editable=False)
    name = models.CharField(max_length=30, default="maximum_emissions", editable=False)


class MinDOAConstraint(Constraint):
    value = models.FloatField(
        null=False,
        blank=False,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
        default=0.3,
    )
    unit = models.CharField(max_length=6, default="factor", editable=False)
    name = models.CharField(
        max_length=30, default="minimal_degree_of_autonomy", editable=False
    )


class NZEConstraint(Constraint):
    value = models.BooleanField(
        null=True, blank=False, choices=BOOL_CHOICES, default=False
    )
    unit = models.CharField(max_length=4, default="bool", editable=False)
    name = models.CharField(max_length=30, default="net_zero_energy", editable=False)


class ScenarioFile(models.Model):
    title = models.CharField(max_length=50)
    file = models.FileField(upload_to="tempFiles/", null=True, blank=True)


class AbstractSimulation(models.Model):
    start_date = models.DateTimeField(auto_now_add=True, null=False)
    end_date = models.DateTimeField(null=True)
    elapsed_seconds = models.FloatField(null=True)
    mvs_token = models.CharField(max_length=200, null=True)
    mvs_version = models.CharField(max_length=15, null=True)
    server = models.CharField(
        max_length=3, choices=SIMULATION_SERVERS, null=False, default="EZP"
    )
    status = models.CharField(
        max_length=20, choices=SIMULATION_STATUS, null=False, default=PENDING
    )
    results = models.TextField(null=True, max_length=30e6)
    errors = models.TextField(null=True)

    class Meta:
        abstract = True
