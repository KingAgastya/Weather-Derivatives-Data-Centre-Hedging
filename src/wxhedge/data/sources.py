"""Catalogue of remote data resources used by the project (see docs/data_sources.md)."""

from wxhedge.data.acquisition import Resource

# --- NLR ESIF PUE dataset (OpenEI submission 8616 / NLR submission 300) -----
# OpenEI lists files on data.nrel.gov; the lab now uses data.nlr.gov. Both are tried.
_NLR_HOSTS = ("https://data.nlr.gov/system/files/300/", "https://data.nrel.gov/system/files/300/")


def _nlr(filename: str, description: str, binary: bool = True) -> Resource:
    return Resource(
        filename=filename,
        urls=tuple(h + filename for h in _NLR_HOSTS),
        description=description,
        expect_binary=binary,
    )


ESIF_RESOURCES: tuple[Resource, ...] = (
    _nlr("1769711385-README.md", "ESIF PUE dataset README", binary=False),
    _nlr("1757103411-esif.influx.buildingData.PUE.combined.parquet", "ESIF DC power metrics (Parquet)"),
    _nlr("1757105566-esif.influx.buildingData.outside.combined_2.parquet", "ESIF outside weather station (Parquet)"),
    _nlr("1757105566-esif.influx.buildingData.PUE.combined.csv.zip", "ESIF DC power metrics (zipped CSV)"),
    _nlr("1757105566-esif.influx.buildingData.outside.combined.csv.zip", "ESIF outside weather station (zipped CSV)"),
)

# --- NOAA GHCN-Daily ----------------------------------------------------------
# Primary: NCEI direct access (current). The AWS mirror (noaa-ghcn-pds/csv/by_station)
# was found stale on 2026-12-07 (Last-Modified 2025-02-09; data end 2025-02-06), so it
# is not used. Raw AWS copies from that check remain in data/raw/noaa/ (ghcnd_USW*.csv).
GHCND_NCEI = "https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/"


def ghcnd_station(station_id: str, description: str) -> Resource:
    return Resource(
        filename=f"ghcnd_ncei_{station_id}.csv",
        urls=(f"{GHCND_NCEI}{station_id}.csv",),
        description=description,
        expect_binary=False,
    )


SETTLEMENT_STATION = "USW00003017"  # Denver Intl AP; rationale in docs/research_log.md
ROBUSTNESS_STATION = "USW00000160"  # Boulder Muni AP (2017+)

NOAA_DAILY_RESOURCES: tuple[Resource, ...] = (
    ghcnd_station(SETTLEMENT_STATION, "GHCN-Daily (NCEI access), Denver Intl AP (settlement station)"),
    ghcnd_station(ROBUSTNESS_STATION, "GHCN-Daily (NCEI access), Boulder Muni AP (robustness station)"),
)

# --- NOAA GHCN-hourly (GHCNh), period-of-record file per station --------------
# Pipe-separated; ~426 MB for Denver Intl. Used for hourly temperature, humidity,
# station pressure and wind (hourly and wet-bulb indices).
GHCNH_POR = "https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-station/"

NOAA_HOURLY_RESOURCES: tuple[Resource, ...] = (
    Resource(
        filename=f"GHCNh_{SETTLEMENT_STATION}_por.psv",
        urls=(f"{GHCNH_POR}GHCNh_{SETTLEMENT_STATION}_por.psv",),
        description="GHCNh hourly period of record, Denver Intl AP (settlement station)",
        expect_binary=False,
    ),
)

# --- Comparison sites (docs/chiller_site_design.md) -----------------------------
# settle = contract settlement airport; plant = where the simulated facility sits.
COMPARISON_STATIONS = {
    "miami_settle": ("USW00012839", "Miami Intl AP"),
    "miami_plant": ("USW00012888", "Kendall-Tamiami Executive AP"),
    "denver_plant": ("USW00093067", "Centennial AP, Denver"),
    "dallas_settle": ("USW00003927", "Dallas-Fort Worth Intl AP"),
    "houston_settle": ("USW00012960", "Houston Intercontinental AP"),
}
COMPARISON_RESOURCES: tuple[Resource, ...] = tuple(
    ghcnd_station(sid, f"GHCN-Daily (NCEI access), {name}")
    for key, (sid, name) in COMPARISON_STATIONS.items()
    if key.endswith("settle")
) + tuple(
    Resource(
        filename=f"GHCNh_{sid}_por.psv",
        urls=(f"{GHCNH_POR}GHCNh_{sid}_por.psv",),
        description=f"GHCNh hourly period of record, {name}",
        expect_binary=False,
    )
    for sid, name in COMPARISON_STATIONS.values()
)

# --- Electricity tariff (manual download: Salesforce-hosted, needs a browser) --
TARIFF_RESOURCES: tuple[Resource, ...] = (
    Resource(
        filename="Electric_Summation_Sheet_All_Rates_10.19.2026.pdf",
        urls=("https://www.xcelenergy.com/company/rates_and_regulations/rates/rate_books",),
        description="Xcel Energy (PSCo) Colorado electric rate summary as of 2026-10-19; downloaded manually by user",
    ),
)
