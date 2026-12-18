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

# --- Study 4: EIA ICE next-day on-peak daily prices (docs/study4_plan.md, section 4) ----
# File names checked against https://www.eia.gov/electricity/wholesale/ on 2026-12-18.
# Hold-out: only files whose deliveries fall before 2022-01-01 are listed here. The
# 2022final-2025final and the current-year (2026) files are confirmation data and are
# deliberately NOT catalogued, so discovery code cannot fetch them by accident.
ICE_ARCHIVE = "https://www.eia.gov/electricity/wholesale/xls/archive/"
ICE_DISCOVERY_YEARS = tuple(range(2014, 2022))


def ice_year_filename(year: int) -> str:
    return f"ice_electric-{year}final.{'xls' if year <= 2016 else 'xlsx'}"


ICE_HISTORICAL = Resource(
    filename="ice_electric-historical.zip",
    urls=(ICE_ARCHIVE + "ice_electric-historical.zip",),
    description="EIA/ICE next-day on-peak daily prices, per-hub historical files (to 2013)",
)
# (resource, request window start, request window end exclusive) for the hold-out check.
ICE_RESOURCES: tuple[tuple[Resource, str, str], ...] = (
    (ICE_HISTORICAL, "1990-01-01", "2014-01-01"),
) + tuple(
    (
        Resource(
            filename=ice_year_filename(y),
            urls=(ICE_ARCHIVE + ice_year_filename(y),),
            description=f"EIA/ICE next-day on-peak daily prices, {y} final",
        ),
        f"{y}-01-01",
        f"{y + 1}-01-01",
    )
    for y in ICE_DISCOVERY_YEARS
)

# --- Study 4: NYMEX Henry Hub natural gas futures, contracts 1-4 (EIA) ---------------
# Each file holds the full daily history to the present. That includes confirmation-period
# rows (2022+), which wxhedge.data.gas truncates via wxhedge.holdout.guard_frame on read.
EIA_NG_HIST = "https://www.eia.gov/dnav/ng/hist_xls/"
GAS_FUTURES_RESOURCES: tuple[Resource, ...] = tuple(
    Resource(
        filename=f"RNGC{k}d.xls",
        urls=(f"{EIA_NG_HIST}RNGC{k}d.xls",),
        description=f"EIA: NYMEX Henry Hub natural gas futures contract {k}, daily ($/MMBtu); "
        "full history, truncated to discovery period on read",
    )
    for k in range(1, 5)
)

# --- Study 4: GHCN-Daily stations (CME weather cities plus OTC alternatives) ----------
STUDY4_STATIONS = {
    "USW00013874": "Atlanta Hartsfield Intl AP",
    "USW00014739": "Boston Logan Intl AP",
    "USW00023152": "Burbank Bob Hope AP",
    "USW00094846": "Chicago O'Hare Intl AP",
    "USW00093814": "Cincinnati/Northern Kentucky Intl AP (CVG)",
    "USW00003927": "Dallas-Fort Worth Intl AP",
    "USW00012960": "Houston Intercontinental AP",
    "USW00023169": "Las Vegas McCarran/Harry Reid Intl AP",
    "USW00014922": "Minneapolis-St Paul Intl AP",
    "USW00014732": "New York LaGuardia AP",
    "USW00013739": "Philadelphia Intl AP",
    "USW00024229": "Portland Intl AP (Oregon)",
    "USW00023232": "Sacramento Executive AP",
    "USW00093738": "Washington Dulles Intl AP (OTC alternative)",
    "USW00013743": "Washington Reagan National AP (OTC alternative)",
    "USW00023183": "Phoenix Sky Harbor Intl AP (OTC alternative)",
}
STUDY4_NOAA_RESOURCES: tuple[Resource, ...] = tuple(
    ghcnd_station(sid, f"GHCN-Daily (NCEI access), {name}") for sid, name in STUDY4_STATIONS.items()
)
