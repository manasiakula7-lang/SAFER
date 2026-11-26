"""Shared paths for the RESPONDA v2 data-prep scripts.

RAW points at the folder holding the unpacked data blocks A, B, C, D:
  RAW/A    KERALA_MASTER_DATA.zip
  RAW/B18  Block B 2018 additions
  RAW/B6   Block B v6 flood/weather
  RAW/C    Kerala_14_District_Organized (population/vulnerability)
  RAW/D    relief-centre items 25-31 (D/kaggle = Kaggle archive.zip)
  RAW/D30  Item 30 hazard maps
  RAW/ext  downloaded DEM / land cover tiles
Set the RESPONDA_RAW environment variable to override.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = Path(os.environ.get("RESPONDA_RAW", ROOT / "data" / "raw"))
OUT = ROOT / "data" / "processed"
OUT.mkdir(parents=True, exist_ok=True)

# Metric CRS for areas/distances (UTM 43N covers Kerala)
METRIC = "EPSG:32643"
WGS84 = "EPSG:4326"

DISTRICTS = ["Thiruvananthapuram", "Kollam", "Pathanamthitta", "Alappuzha", "Kottayam",
             "Idukki", "Ernakulam", "Thrissur", "Palakkad", "Malappuram", "Kozhikode",
             "Wayanad", "Kannur", "Kasaragod"]
