"""Run every data-prep step in order:  python prep/run_all.py
Needs the raw data blocks unpacked under data/raw (see config.py)."""
import runpy, sys
from pathlib import Path
here = Path(__file__).parent
sys.path.insert(0, str(here))
for s in ["01_taluks", "02_terrain", "03_rainfall", "04_hazard", "05_roads", "06_centres", "07_master"]:
    print(f"\n=== {s} ===")
    runpy.run_path(str(here / f"{s}.py"), run_name="__main__")
