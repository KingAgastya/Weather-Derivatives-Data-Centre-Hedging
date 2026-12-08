import pandas as pd

from wxhedge.data.ghcnh import to_hourly


def test_hour_assignment_and_preference():
    t = pd.to_datetime(
        ["2020-06-01 00:53", "2020-06-01 01:00", "2020-06-01 01:10", "2020-06-01 03:53"], utc=True
    )
    r = pd.DataFrame(
        {
            "time_utc": t,
            # :53 routine (-> 01:00, offset 7), :00 routine without dew point,
            # :10 special with full pair, 03:53 routine (-> 04:00)
            "report_type": ["FM15", "FM12", "FM16", "FM15"],
            "temp_c": [20.0, 21.0, 22.0, 18.0],
            "dewpoint_c": [5.0, None, 6.0, 4.0],
            "station_pressure_hpa": [840.0, None, None, 841.0],
            "rh_noaa_pct": [None] * 4,
            "twb_noaa_c": [None] * 4,
            "wind_ms": [2.0, 3.0, None, 1.0],
        }
    )
    h = to_hourly(r)
    one = h.loc[pd.Timestamp("2020-06-01 01:00", tz="UTC")]
    # complete T/Td pair preferred, then routine over special -> the :53 report
    assert one["temp_c"] == 20.0 and one["dewpoint_c"] == 5.0
    assert list(h.index.hour) == [1, 2, 3, 4]  # 02:00 and 03:00 exist as empty hours
    assert h.loc[pd.Timestamp("2020-06-01 02:00", tz="UTC")].isna().all()
