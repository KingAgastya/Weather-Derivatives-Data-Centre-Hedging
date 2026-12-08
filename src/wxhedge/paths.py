"""Project paths, resolved relative to the repository root (no machine-specific paths)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_RAW = ROOT / "data" / "raw"
DATA_PROCESSED = ROOT / "data" / "processed"
RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"

RAW_NLR = DATA_RAW / "nlr"
RAW_NOAA = DATA_RAW / "noaa"
RAW_TARIFF = DATA_RAW / "tariff"
