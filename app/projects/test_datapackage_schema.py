from django.test import SimpleTestCase

from projects.models.base_models import infer_metadata, merge_resource_records


class DatapackageSchemaTests(SimpleTestCase):
    """The schema of a resource must reflect all its records, not only the first."""

    records = [
        # air source heat pump: no heat source bus, no maximum capacity
        {"name": "hp_air", "bus_in_heat": None, "maximum_capacity": None,
         "bus_out_heat": "network"},
        # ground source heat pump: heat source bus and maximum capacity
        {"name": "hp_ground", "bus_in_heat": "ground", "maximum_capacity": 250.0,
         "bus_out_heat": "network"},
    ]

    def test_foreign_key_of_later_record_is_kept(self):
        schema = infer_metadata(
            merge_resource_records(self.records), bus_names=["network", "ground"]
        )
        fk_fields = {fk["fields"] for fk in schema["foreignKeys"]}
        self.assertIn("bus_in_heat", fk_fields)
        self.assertIn("bus_out_heat", fk_fields)

    def test_first_non_empty_value_is_used(self):
        merged = merge_resource_records(self.records)
        self.assertEqual(merged["bus_in_heat"], "ground")
        self.assertEqual(merged["maximum_capacity"], 250.0)
        self.assertEqual(merged["name"], "hp_air")

    def test_field_order_is_kept(self):
        merged = merge_resource_records(self.records)
        self.assertEqual(
            list(merged), ["name", "bus_in_heat", "maximum_capacity", "bus_out_heat"]
        )
