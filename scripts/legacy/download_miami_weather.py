"""
SUPERSEDED / LEGACY -- NOT PART OF THE CURRENT RESEARCH PIPELINE.

The project moved from Miami to the ESIF data centre (Golden, CO) in Dec 2026;
see docs/research_log.md. Kept for reference only. Known limitations:
  * Wet-bulb uses the Stull (2011) approximation, which assumes sea-level
    pressure (acceptable for Miami, NOT for Golden at ~1,700 m).
  * Output was produced (84,566 hourly rows, 2016-01-01 to 2025-08-27) but
    has never been validated.

Download and process NOAA Global Hourly (ISD) weather data
for Miami International Airport.

Raw files:
    data/raw/miami_{year}_raw.csv

Processed file:
    data/processed/miami_hourly_weather.csv

Requirements:
    pip install pandas numpy requests
"""

from io import BytesIO
from pathlib import Path
import time

import numpy as np
import pandas as pd
import requests


# ============================================================
# CONFIGURATION
# ============================================================

STATION_ID = "72202012839"  # Miami International Airport

START_YEAR = 2016
END_YEAR = 2025

# NOAA's AWS-hosted Global Hourly CSV archive
BASE_URL = (
    "https://noaa-global-hourly-pds.s3.amazonaws.com/"
    "{year}/{station}.csv"
)

ROOT = Path(__file__).resolve().parents[2]

RAW_DIR = ROOT / "data" / "raw" / "miami"
PROCESSED_DIR = ROOT / "data" / "processed"

RAW_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = PROCESSED_DIR / "miami_hourly_weather.csv"

# Initial quality screen for NOAA temperature/dew-point observations.
# Flag 3 = questionable, 4 = erroneous; these are excluded.
ACCEPTED_QUALITY_FLAGS = {"0", "1", "2", "5"}

REQUEST_TIMEOUT = 60
MAX_RETRIES = 3


# ============================================================
# DOWNLOAD DATA
# ============================================================

def download_year(year):
    """Download one station-year CSV from NOAA's AWS archive."""

    url = BASE_URL.format(year=year, station=STATION_ID)

    print(f"\nDownloading {year}...")

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(
                url,
                timeout=REQUEST_TIMEOUT,
            )

            if response.status_code == 404:
                print(f"No file available for {year}. Skipping.")
                return None

            response.raise_for_status()

            content = response.content

            if not content:
                raise ValueError("NOAA returned an empty response.")

            # Check that the response looks like a CSV file.
            first_line = content.splitlines()[0].decode(
                "utf-8", errors="replace"
            )

            if "DATE" not in first_line or "TMP" not in first_line:
                preview = content[:500].decode(
                    "utf-8", errors="replace"
                )
                raise ValueError(
                    "Response does not look like the expected NOAA CSV. "
                    f"Preview:\n{preview}"
                )

            # Save the original downloaded file.
            raw_path = RAW_DIR / f"miami_{year}_raw.csv"
            raw_path.write_bytes(content)

            # Read CSV.
            df = pd.read_csv(
                BytesIO(content),
                low_memory=False,
            )

            print(f"Downloaded {len(df):,} observations for {year}.")
            return df

        except Exception as error:
            print(
                f"Attempt {attempt}/{MAX_RETRIES} failed for "
                f"{year}: {error}"
            )

            if attempt < MAX_RETRIES:
                time.sleep(2 * attempt)

    print(f"Could not download {year}. Skipping.")
    return None


# ============================================================
# PARSE NOAA TEMPERATURE AND DEW-POINT FIELDS
# ============================================================

def parse_noaa_temperature(series):
    """
    Parse NOAA's compound TMP/DEW field.

    Typical format:
        +0250,1,0,1

    First field: temperature in tenths of degrees Celsius.
    Second field: quality code.

    Returns temperatures in degrees Celsius.
    """

    parts = series.astype("string").str.split(",", expand=True)

    if parts.shape[1] < 2:
        raise ValueError(
            "Unexpected NOAA TMP/DEW field format. "
            "Expected comma-separated value and quality flag."
        )

    raw_value = parts[0].str.strip()
    quality_flag = parts[1].str.strip()

    value = pd.to_numeric(
        raw_value,
        errors="coerce",
    )

    # NOAA uses +9999 / -9999 as missing-value indicators.
    valid = (
        value.notna()
        & raw_value.ne("+9999")
        & raw_value.ne("-9999")
        & quality_flag.isin(ACCEPTED_QUALITY_FLAGS)
    )

    value = value.where(valid)

    return value / 10.0


# ============================================================
# RELATIVE HUMIDITY
# ============================================================

def calculate_relative_humidity(temp_c, dew_c):
    """
    Calculate relative humidity using the Magnus approximation.

    Inputs:
        temp_c: air temperature in Celsius
        dew_c: dew-point temperature in Celsius

    Output:
        Relative humidity in percent.
    """

    exponent = (
        (17.625 * dew_c) / (243.04 + dew_c)
        - (17.625 * temp_c) / (243.04 + temp_c)
    )

    rh = 100.0 * np.exp(exponent)

    return rh.clip(lower=0, upper=100)


# ============================================================
# WET-BULB TEMPERATURE
# ============================================================

def calculate_wet_bulb(temp_c, rh):
    """
    Estimate wet-bulb temperature using the Stull (2011)
    approximation.

    Inputs:
        temp_c: air temperature in Celsius
        rh: relative humidity in percent

    Output:
        Wet-bulb temperature in Celsius.

    Note:
        This is an empirical approximation, not an exact
        psychrometric calculation.
    """

    tw = (
        temp_c * np.arctan(
            0.151977 * np.sqrt(rh + 8.313659)
        )
        + np.arctan(temp_c + rh)
        - np.arctan(rh - 1.676331)
        + 0.00391838
        * rh ** 1.5
        * np.arctan(0.023101 * rh)
        - 4.686035
    )

    return tw


# ============================================================
# PROCESS A DOWNLOADED YEAR
# ============================================================

def process_data(df):
    """Parse and clean a downloaded NOAA dataframe."""

    required_columns = {"DATE", "TMP", "DEW"}

    missing_columns = required_columns - set(df.columns)

    if missing_columns:
        raise ValueError(
            f"Missing expected NOAA columns: {missing_columns}"
        )

    weather = pd.DataFrame()

    # NOAA timestamps are UTC.
    weather["timestamp"] = pd.to_datetime(
        df["DATE"],
        errors="coerce",
        utc=True,
    )

    weather["temperature_c"] = parse_noaa_temperature(
        df["TMP"]
    )

    weather["dew_point_c"] = parse_noaa_temperature(
        df["DEW"]
    )

    weather = weather.dropna(subset=["timestamp"])

    # A dew point materially above air temperature is physically
    # inconsistent for this purpose; exclude that dew-point value.
    invalid_dew = (
        weather["dew_point_c"]
        > weather["temperature_c"] + 0.5
    )

    weather.loc[invalid_dew, "dew_point_c"] = np.nan

    return weather


# ============================================================
# MAIN PIPELINE
# ============================================================

def main():

    yearly_data = []

    for year in range(START_YEAR, END_YEAR + 1):

        raw_df = download_year(year)

        if raw_df is None:
            continue

        try:
            processed = process_data(raw_df)

            if processed.empty:
                print(f"No usable observations for {year}.")
                continue

            yearly_data.append(processed)

            print(
                f"Processed {len(processed):,} observations "
                f"for {year}."
            )

        except Exception as error:
            print(f"Processing error in {year}: {error}")

    if not yearly_data:
        raise RuntimeError(
            "No observations were downloaded and processed. "
            "Check the station ID, NOAA response, and network connection."
        )

    # Combine all available years.
    weather = pd.concat(
        yearly_data,
        ignore_index=True,
    )

    weather = weather.drop_duplicates(
        subset=["timestamp"]
    )

    weather = weather.sort_values(
        "timestamp"
    )

    weather = weather.set_index("timestamp")

    # --------------------------------------------------------
    # HOURLY AGGREGATION
    # --------------------------------------------------------

    hourly = weather.resample("1h").agg(
        temperature_c=("temperature_c", "mean"),
        dew_point_c=("dew_point_c", "mean"),
        observations_count=("temperature_c", "count"),
    )

    # Keep hours with a temperature observation.
    # Do not interpolate missing hours.
    hourly = hourly.dropna(
        subset=["temperature_c"]
    )

    # --------------------------------------------------------
    # DERIVED WEATHER VARIABLES
    # --------------------------------------------------------

    hourly["relative_humidity_pct"] = (
        calculate_relative_humidity(
            hourly["temperature_c"],
            hourly["dew_point_c"],
        )
    )

    hourly["wet_bulb_c"] = calculate_wet_bulb(
        hourly["temperature_c"],
        hourly["relative_humidity_pct"],
    )

    # Round values for storage.
    numeric_columns = [
        "temperature_c",
        "dew_point_c",
        "relative_humidity_pct",
        "wet_bulb_c",
    ]

    hourly[numeric_columns] = hourly[numeric_columns].round(2)

    # Make timestamp an explicit UTC column.
    hourly = hourly.reset_index()

    hourly["timestamp"] = (
        hourly["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    )

    # --------------------------------------------------------
    # SAVE OUTPUT
    # --------------------------------------------------------

    hourly.to_csv(
        OUTPUT_FILE,
        index=False,
    )

    # --------------------------------------------------------
    # REPORT
    # --------------------------------------------------------

    print("\n" + "=" * 60)
    print("WEATHER DATA PIPELINE COMPLETED")
    print("=" * 60)

    print(f"\nOutput file: {OUTPUT_FILE}")
    print(f"Total hourly rows: {len(hourly):,}")

    print(
        f"Date range: {hourly['timestamp'].min()} "
        f"to {hourly['timestamp'].max()}"
    )

    print("\nMissing values:")
    print(hourly.isnull().sum())

    print("\nSummary statistics:")
    print(hourly[numeric_columns].describe().round(2))

    print("\nAverage observations per recorded hour:")
    print(hourly["observations_count"].mean())

    print("\nFirst five rows:")
    print(hourly.head().to_string(index=False))


if __name__ == "__main__":
    main()
