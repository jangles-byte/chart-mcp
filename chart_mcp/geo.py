"""Country and US state spellings, mapped to the names used in the map outlines."""
import json
from pathlib import Path

_g = json.loads((Path(__file__).parent / "geo.json").read_text())
COUNTRIES, STATES = _g["countries"], _g["states"]
