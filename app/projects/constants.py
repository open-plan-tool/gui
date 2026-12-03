from django.utils.translation import gettext_lazy as _

STEP_LIST = [
    _("Scenario Setup"),
    _("Energy system design"),
    # _("Constraints"),
    _("Simulation"),
    _("Results"),
]

MAX_STEP = len(STEP_LIST)

COUNTRY = (
    ("", "Choose..."),
    ("AFGHANISTAN", "AFGHANISTAN"),
    ("ALBANIA", "ALBANIA"),
    ("ALGERIA", "ALGERIA"),
    ("AMERICAN SAMOA", "AMERICAN SAMOA"),
    ("ANDORRA", "ANDORRA"),
    ("ANGOLA", "ANGOLA"),
    ("ANGUILLA", "ANGUILLA"),
    ("ANTARCTICA", "ANTARCTICA"),
    ("ANTIGUA AND BARBUDA", "ANTIGUA AND BARBUDA"),
    ("ARGENTINA", "ARGENTINA"),
    ("ARMENIA", "ARMENIA"),
    ("ARUBA", "ARUBA"),
    ("AUSTRALIA", "AUSTRALIA"),
    ("AUSTRIA", "AUSTRIA"),
    ("AZERBAIJAN", "AZERBAIJAN"),
    ("BAHAMAS", "BAHAMAS"),
    ("BAHRAIN", "BAHRAIN"),
    ("BANGLADESH", "BANGLADESH"),
    ("BARBADOS", "BARBADOS"),
    ("BELARUS", "BELARUS"),
    ("BELGIUM", "BELGIUM"),
    ("BELIZE", "BELIZE"),
    ("BENIN", "BENIN"),
    ("BERMUDA", "BERMUDA"),
    ("BHUTAN", "BHUTAN"),
    ("BOLIVIA", "BOLIVIA"),
    ("BOSNIA AND HERZEGOVINA", "BOSNIA AND HERZEGOVINA"),
    ("BOTSWANA", "BOTSWANA"),
    ("BOUVET ISLAND", "BOUVET ISLAND"),
    ("BRAZIL", "BRAZIL"),
    ("BRITISH INDIAN OCEAN TERRITORY", "BRITISH INDIAN OCEAN TERRITORY"),
    ("BRUNEI DARUSSALAM", "BRUNEI DARUSSALAM"),
    ("BULGARIA", "BULGARIA"),
    ("BURKINA FASO", "BURKINA FASO"),
    ("BURUNDI", "BURUNDI"),
    ("CAMBODIA", "CAMBODIA"),
    ("CAMEROON", "CAMEROON"),
    ("CANADA", "CANADA"),
    ("CAPE VERDE", "CAPE VERDE"),
    ("CAYMAN ISLANDS", "CAYMAN ISLANDS"),
    ("CENTRAL AFRICAN REPUBLIC", "CENTRAL AFRICAN REPUBLIC"),
    ("CHAD", "CHAD"),
    ("CHILE", "CHILE"),
    ("CHINA", "CHINA"),
    ("CHRISTMAS ISLAND", "CHRISTMAS ISLAND"),
    ("COCOS (KEELING) ISLANDS", "COCOS (KEELING) ISLANDS"),
    ("COLOMBIA", "COLOMBIA"),
    ("COMOROS", "COMOROS"),
    ("CONGO", "CONGO"),
    ("CONGO, THE DEMOCRATIC REPUBLIC OF", "CONGO, THE DEMOCRATIC REPUBLIC OF"),
    ("COOK ISLANDS", "COOK ISLANDS"),
    ("COSTA RICA", "COSTA RICA"),
    ("CÃ”TE D'IVOIRE", "CÃ”TE D'IVOIRE"),
    ("CROATIA", "CROATIA"),
    ("CUBA", "CUBA"),
    ("CYPRUS", "CYPRUS"),
    ("CZECH REPUBLIC", "CZECH REPUBLIC"),
    ("DENMARK", "DENMARK"),
    ("DJIBOUTI", "DJIBOUTI"),
    ("DOMINICA", "DOMINICA"),
    ("DOMINICAN REPUBLIC", "DOMINICAN REPUBLIC"),
    ("ECUADOR", "ECUADOR"),
    ("EGYPT", "EGYPT"),
    ("EL SALVADOR", "EL SALVADOR"),
    ("EQUATORIAL GUINEA", "EQUATORIAL GUINEA"),
    ("ERITREA", "ERITREA"),
    ("ESTONIA", "ESTONIA"),
    ("ETHIOPIA", "ETHIOPIA"),
    ("FALKLAND ISLANDS (MALVINAS)", "FALKLAND ISLANDS (MALVINAS)"),
    ("FAROE ISLANDS", "FAROE ISLANDS"),
    ("FIJI", "FIJI"),
    ("FINLAND", "FINLAND"),
    ("FRANCE", "FRANCE"),
    ("FRENCH GUIANA", "FRENCH GUIANA"),
    ("FRENCH POLYNESIA", "FRENCH POLYNESIA"),
    ("FRENCH SOUTHERN TERRITORIES", "FRENCH SOUTHERN TERRITORIES"),
    ("GABON", "GABON"),
    ("GAMBIA", "GAMBIA"),
    ("GEORGIA", "GEORGIA"),
    ("GERMANY", "GERMANY"),
    ("GHANA", "GHANA"),
    ("GIBRALTAR", "GIBRALTAR"),
    ("GREECE", "GREECE"),
    ("GREENLAND", "GREENLAND"),
    ("GRENADA", "GRENADA"),
    ("GUADELOUPE", "GUADELOUPE"),
    ("GUAM", "GUAM"),
    ("GUATEMALA", "GUATEMALA"),
    ("GUINEA", "GUINEA"),
    ("GUINEA", "GUINEA"),
    ("GUYANA", "GUYANA"),
    ("HAITI", "HAITI"),
    ("HEARD ISLAND AND MCDONALD ISLANDS", "HEARD ISLAND AND MCDONALD ISLANDS"),
    ("HONDURAS", "HONDURAS"),
    ("HONG KONG", "HONG KONG"),
    ("HUNGARY", "HUNGARY"),
    ("ICELAND", "ICELAND"),
    ("INDIA", "INDIA"),
    ("INDONESIA", "INDONESIA"),
    ("IRAN, ISLAMIC REPUBLIC OF", "IRAN, ISLAMIC REPUBLIC OF"),
    ("IRAQ", "IRAQ"),
    ("IRELAND", "IRELAND"),
    ("ISRAEL", "ISRAEL"),
    ("ITALY", "ITALY"),
    ("JAMAICA", "JAMAICA"),
    ("JAPAN", "JAPAN"),
    ("JORDAN", "JORDAN"),
    ("KAZAKHSTAN", "KAZAKHSTAN"),
    ("KENYA", "KENYA"),
    ("KIRIBATI", "KIRIBATI"),
    (
        "KOREA, DEMOCRATIC PEOPLE'S REPUBLIC OF",
        "KOREA, DEMOCRATIC PEOPLE'S REPUBLIC OF",
    ),
    ("KOREA, REPUBLIC OF", "KOREA, REPUBLIC OF"),
    ("KUWAIT", "KUWAIT"),
    ("KYRGYZSTAN", "KYRGYZSTAN"),
    ("LAO PEOPLE'S DEMOCRATIC REPUBLIC", "LAO PEOPLE'S DEMOCRATIC REPUBLIC"),
    ("LATVIA", "LATVIA"),
    ("LEBANON", "LEBANON"),
    ("LESOTHO", "LESOTHO"),
    ("LIBERIA", "LIBERIA"),
    ("LIBYAN ARAB JAMAHIRIYA", "LIBYAN ARAB JAMAHIRIYA"),
    ("LIECHTENSTEIN", "LIECHTENSTEIN"),
    ("LITHUANIA", "LITHUANIA"),
    ("LUXEMBOURG", "LUXEMBOURG"),
    ("MACAO", "MACAO"),
    (
        "MACEDONIA, THE FORMER YUGOSLAV REPUBLIC OF",
        "MACEDONIA, THE FORMER YUGOSLAV REPUBLIC OF",
    ),
    ("MADAGASCAR", "MADAGASCAR"),
    ("MALAWI", "MALAWI"),
    ("MALAYSIA", "MALAYSIA"),
    ("MALDIVES", "MALDIVES"),
    ("MALI", "MALI"),
    ("MALTA", "MALTA"),
    ("MARSHALL ISLANDS", "MARSHALL ISLANDS"),
    ("MARTINIQUE", "MARTINIQUE"),
    ("MAURITANIA", "MAURITANIA"),
    ("MAURITIUS", "MAURITIUS"),
    ("MAYOTTE", "MAYOTTE"),
    ("MEXICO", "MEXICO"),
    ("MICRONESIA, FEDERATED STATES OF", "MICRONESIA, FEDERATED STATES OF"),
    ("MOLDOVA, REPUBLIC OF", "MOLDOVA, REPUBLIC OF"),
    ("MONACO", "MONACO"),
    ("MONGOLIA", "MONGOLIA"),
    ("MONTSERRAT", "MONTSERRAT"),
    ("MOROCCO", "MOROCCO"),
    ("MOZAMBIQUE", "MOZAMBIQUE"),
    ("MYANMAR", "MYANMAR"),
    ("NAMIBIA", "NAMIBIA"),
    ("NAURU", "NAURU"),
    ("NEPAL", "NEPAL"),
    ("NETHERLANDS", "NETHERLANDS"),
    ("NETHERLANDS ANTILLES", "NETHERLANDS ANTILLES"),
    ("NEW CALEDONIA", "NEW CALEDONIA"),
    ("NEW ZEALAND", "NEW ZEALAND"),
    ("NICARAGUA", "NICARAGUA"),
    ("NIGER", "NIGER"),
    ("NIGERIA", "NIGERIA"),
    ("NIUE", "NIUE"),
    ("NORFOLK ISLAND", "NORFOLK ISLAND"),
    ("NORTHERN MARIANA ISLANDS", "NORTHERN MARIANA ISLANDS"),
    ("NORWAY", "NORWAY"),
    ("OMAN", "OMAN"),
    ("PAKISTAN", "PAKISTAN"),
    ("PALAU", "PALAU"),
    ("PALESTINIAN TERRITORY, OCCUPIED", "PALESTINIAN TERRITORY, OCCUPIED"),
    ("PANAMA", "PANAMA"),
    ("PAPUA NEW GUINEA", "PAPUA NEW GUINEA"),
    ("PARAGUAY", "PARAGUAY"),
    ("PERU", "PERU"),
    ("PHILIPPINES", "PHILIPPINES"),
    ("PITCAIRN", "PITCAIRN"),
    ("POLAND", "POLAND"),
    ("PORTUGAL", "PORTUGAL"),
    ("PUERTO RICO", "PUERTO RICO"),
    ("QATAR", "QATAR"),
    ("REUNION", "REUNION"),
    ("ROMANIA", "ROMANIA"),
    ("RUSSIAN FEDERATION", "RUSSIAN FEDERATION"),
    ("RWANDA", "RWANDA"),
    ("SAINT HELENA", "SAINT HELENA"),
    ("SAINT KITTS AND NEVIS", "SAINT KITTS AND NEVIS"),
    ("SAINT LUCIA", "SAINT LUCIA"),
    ("SAINT PIERRE AND MIQUELON", "SAINT PIERRE AND MIQUELON"),
    ("SAINT VINCENT AND THE GRENADINES", "SAINT VINCENT AND THE GRENADINES"),
    ("SAMOA", "SAMOA"),
    ("SAN MARINO", "SAN MARINO"),
    ("SAO TOME AND PRINCIPE", "SAO TOME AND PRINCIPE"),
    ("SAUDI ARABIA", "SAUDI ARABIA"),
    ("SENEGAL", "SENEGAL"),
    ("SERBIA AND MONTENEGRO", "SERBIA AND MONTENEGRO"),
    ("SEYCHELLES", "SEYCHELLES"),
    ("SIERRA LEONE", "SIERRA LEONE"),
    ("SINGAPORE", "SINGAPORE"),
    ("SLOVAKIA", "SLOVAKIA"),
    ("SLOVENIA", "SLOVENIA"),
    ("SOLOMON ISLANDS", "SOLOMON ISLANDS"),
    ("SOMALIA", "SOMALIA"),
    ("SOUTH AFRICA", "SOUTH AFRICA"),
    (
        "SOUTH GEORGIA AND SOUTH SANDWICH ISLANDS",
        "SOUTH GEORGIA AND SOUTH SANDWICH ISLANDS",
    ),
    ("SPAIN", "SPAIN"),
    ("SRI LANKA", "SRI LANKA"),
    ("SUDAN", "SUDAN"),
    ("SURINAME", "SURINAME"),
    ("SVALBARD AND JAN MAYEN", "SVALBARD AND JAN MAYEN"),
    ("SWAZILAND", "SWAZILAND"),
    ("SWEDEN", "SWEDEN"),
    ("SWITZERLAND", "SWITZERLAND"),
    ("SYRIAN ARAB REPUBLIC", "SYRIAN ARAB REPUBLIC"),
    ("TAIWAN, PROVINCE OF CHINA", "TAIWAN, PROVINCE OF CHINA"),
    ("TAJIKISTAN", "TAJIKISTAN"),
    ("TANZANIA, UNITED REPUBLIC OF", "TANZANIA, UNITED REPUBLIC OF"),
    ("THAILAND", "THAILAND"),
    ("TIMOR", "TIMOR"),
    ("TOGO", "TOGO"),
    ("TOKELAU", "TOKELAU"),
    ("TONGA", "TONGA"),
    ("TRINIDAD AND TOBAGO", "TRINIDAD AND TOBAGO"),
    ("TUNISIA", "TUNISIA"),
    ("TURKEY", "TURKEY"),
    ("TURKMENISTAN", "TURKMENISTAN"),
    ("TURKS AND CAICOS ISLANDS", "TURKS AND CAICOS ISLANDS"),
    ("TUVALU", "TUVALU"),
    ("UGANDA", "UGANDA"),
    ("UKRAINE", "UKRAINE"),
    ("UNITED ARAB EMIRATES", "UNITED ARAB EMIRATES"),
    ("UNITED KINGDOM", "UNITED KINGDOM"),
    ("UNITED STATES", "UNITED STATES"),
    ("UNITED STATES MINOR OUTLYING ISLANDS", "UNITED STATES MINOR OUTLYING ISLANDS"),
    ("URUGUAY", "URUGUAY"),
    ("UZBEKISTAN", "UZBEKISTAN"),
    ("VANUATU", "VANUATU"),
    ("VIET NAM", "VIET NAM"),
    ("VIRGIN ISLANDS, BRITISH", "VIRGIN ISLANDS, BRITISH"),
    ("VIRGIN ISLANDS, U.S.", "VIRGIN ISLANDS, U.S."),
    ("WALLIS AND FUTUNA", "WALLIS AND FUTUNA"),
    ("WESTERN SAHARA", "WESTERN SAHARA"),
    ("YEMEN", "YEMEN"),
    ("ZIMBABWE", "ZIMBABWE"),
)

CURRENCY_SYMBOLS = {
    "EUR": "€",
    "USD": "$",
    "NOK": "\u006b\u0072",
    "INR": "\u20b9",
    "GBP": "\u00a3",
}
# TODO use https://gist.github.com/lokeb/785b3a1ad9c90e984ea4ddb61ced3066 and allow user input currencies

CURRENCY = tuple(
    [("", "Choose...")] + [(k, f"{k} ({v})") for k, v in CURRENCY_SYMBOLS.items()]
)

TRUE_FALSE_CHOICES = ((None, _("Choose")), (True, _("Yes")), (False, _("No")))

TRUE_FALSE_STRICT_CHOICES = ((True, _("True")), (False, _("False")))

BOOL_CHOICES = ((True, _("Yes")), (False, _("No")))

FLOW_DIRECTION = (("B2A", "Bus_to_Asset"), ("A2B", "Asset_to_Bus"))


TIMESERIES_FIELDS = (
    ("input_timeseries", "input_timeseries"),
    ("cop", "cop"),
    ("energy_price", "energy_price"),
    ("feedin_tariff", "feedin_tariff"),
)

TIMESERIES_FIELD_UNIT_MAPPING = {
    "input_timeseries": "kW",
    "cop": "kWth/kWel",
    "energy_price": "€/kWh",
    "feedin_tariff": "€/kWh",
}

ENERGY_VECTOR = (
    ("", "Choose..."),
    ("Electricity", _("Electricity")),
    ("Heat", _("Heat")),
    ("Gas", _("Gas")),
    ("H2", _("H2")),
    # ('Diesel', 'Diesel'),
)

COP_MODES = ((_("Heat pump"), "heat_pump"), (_("Chiller"), "chiller"))

PARAM_CATEGORY = (
    ("asset", "asset"),
    ("project", "project"),
    ("scenario", "scenario"),
    ("constraint", "constraint"),
)
PARAM_TYPE = (
    ("scalar", "scalar"),
    ("vector", "vector"),
    ("string", "string"),
    ("bool", "bool"),
)

MVS_TYPE = (
    ("", "Choose..."),
    ("source", "source"),
    ("sink", "sink"),
    ("transformer", "transformer"),
    ("storage", "storage"),
)

ASSET_CATEGORY = [
    ("", "Choose..."),
    ("energy_provider", "energy_provider"),
    ("energy_production", "energy_production"),
    ("energy_conversion", "energy_conversion"),
    ("energy_storage", "energy_storage"),
    ("energy_consumption", "energy_consumption"),
]

INPUT_POWER = "input_power"
OUTPUT_POWER = "output_power"
CAPACITY = "capacity"

STORAGE_SUB_CATEGORIES = (INPUT_POWER, OUTPUT_POWER, CAPACITY)

ASSET_TYPE = (
    ("", "Choose..."),
    ("dso", "dso"),
    ("gas_dso", "gas_dso"),
    ("h2_dso", "h2_dso"),
    ("heat_dso", "heat_dso"),
    ("demand", "demand"),
    ("gas_demand", "gas_demand"),
    ("h2_demand", "h2_demand"),
    ("heat_demand", "heat_demand"),
    ("transformer_station_in", "transformer_station_in"),
    ("transformer_station_out", "transformer_station_out"),
    ("storage_charge_controller_in", "storage_charge_controller_in"),
    ("storage_charge_controller_out", "storage_charge_controller_out"),
    ("solar_inverter", "solar_inverter"),
    ("diesel_generator", "diesel_generator"),
    ("fuel_cell", "fuel_cell"),
    ("gas_boiler", "gas_boiler"),
    ("electrolyzer", "electrolyzer"),
    ("heat_pump", "heat_pump"),
    ("pv_plant", "pv_plant"),
    ("wind_plant", "wind_plant"),
    ("biogas_plant", "biogas_plant"),
    ("geothermal_conversion", "geothermal_conversion"),
    ("solar_thermal_plant", "solar_thermal_plant"),
    ("charging_power", "charging_power"),
    ("discharging_power", "discharging_power"),
    ("capacity", "capacity"),
    ("bess", "bess"),
    ("gess", "gess"),
    ("h2ess", "h2ess"),
    ("hess", "hess"),
)

ASSET_VERBOSE_NAMES = {
    # providers
    "dso": _("Electricity DSO"),
    "gas_dso": _("Fuel DSO"),
    "h2_dso": _("H2 DSO"),
    "heat_dso": _("Heat DSO"),
    # production
    "pv_plant": _("PV Plant"),
    "wind_plant": _("Wind Plant"),
    "biogas_plant": _("Biogas Plant"),
    "geothermal_conversion": _("Geothermal Conversion"),
    "solar_thermal_plant": _("Solar Thermal Plant"),
    "commodity": _("Commodity"),
    "shortage": _("Shortage"),
    # conversion
    "electrical_transformer": _("Electrical Transformer"),
    "diesel_generator": _("Diesel Generator"),
    "fuel_cell": _(" Fuel Cell"),
    "gas_boiler": _("Gas Boiler"),
    "electrolyzer": _("Electrolyzer"),
    "heat_pump": _("Heat Pump"),
    "chp": _("Combined Heat and Power"),
    "chp_fixed_ratio": _("CHP fixed ratio"),
    "auxiliary_heat": _("Auxiliary Heat"),
    # storage
    "bess": _("Electricity Storage"),
    "gess": _("Gas Storage"),
    "h2ess": _("H2 Storage"),
    "hess": _("Heat Storage"),
    # demand
    "demand": _("Electricity Demand"),
    "gas_demand": _("Gas Demand"),
    "h2_demand": _("H2 Demand"),
    "heat_demand": _("Heat Demand"),
    "sink": _("Sink"),
    "excess": _("Excess"),
    # transport
    "heating_network": _("Heating Network"),
    "heating_pipe": _("Heating pipe"),
    # bus
    "bus-electricity": _("Electricity Bus"),
    "bus-heat": _("Heat Bus"),
    "bus-gas": _("Fuel Bus"),
    "bus-h2": _("Hydrogen Bus"),
}

ASSET_TO_TIMESERIES_ASSET_TYPE = {}

TIMESERIES_TYPES = (("scalar", "scalar"), ("vector", "vector"))
TIMESERIES_ASSET_TYPES = (
    ("demand", ASSET_VERBOSE_NAMES["demand"]),
    ("dso", ASSET_VERBOSE_NAMES["dso"]),
    ("dso_heat", ASSET_VERBOSE_NAMES["heat_dso"]),
    ("dso_h2", ASSET_VERBOSE_NAMES["h2_dso"]),
    ("dso_gas", ASSET_VERBOSE_NAMES["gas_dso"]),
    ("gas_demand", ASSET_VERBOSE_NAMES["gas_demand"]),
    ("h2_demand", ASSET_VERBOSE_NAMES["h2_demand"]),
    ("heat_demand", ASSET_VERBOSE_NAMES["heat_demand"]),
    ("pv_plant", ASSET_VERBOSE_NAMES["pv_plant"]),
    ("wind_plant", ASSET_VERBOSE_NAMES["wind_plant"]),
    ("biogas_plant", ASSET_VERBOSE_NAMES["biogas_plant"]),
    ("geothermal_conversion", ASSET_VERBOSE_NAMES["geothermal_conversion"]),
    ("solar_thermal_plant", ASSET_VERBOSE_NAMES["solar_thermal_plant"]),
    ("chp", ASSET_VERBOSE_NAMES["chp"]),
)

RENEWABLE_ASSETS = (
    "electrolyzer",
    "heat_pump",
    "pv_plant",
    "wind_plant",
    "biogas_plant",
    "geothermal_conversion",
    "solar_thermal_plant",
)
BUS_TYPE = (
    ("bus_electricity", "bus_electricity"),
    ("bus_heat", "bus_heat"),
    ("bus_gas", "bus_gas"),
)

DONE = "DONE"
PENDING = "PENDING"
ERROR = "ERROR"
MODIFIED = "MODIFIED"

SIMULATION_STATUS = (
    (ERROR, ERROR),
    (DONE, DONE),
    (PENDING, PENDING),
    (MODIFIED, MODIFIED),
)

SIMULATION_SERVERS = (
    ("MVS", "MVS"),  # legacy, no longer in use
    ("EZP", "EZP"),
)

USER_RATING = ((1, "1"), (2, "2"), (3, "3"), (4, "4"), (5, "5"))

COMPARE_VIEW = "compare"

NO_INVEST_ASSETS = ["shortage", "excess", "heating_pipe", "commodity"]
