"""Bangladesh ADM0, geoBoundaries / Wikimedia Commons, CC0 (BGD-ADM0-71232402).
https://www.geoboundaries.org/api/current/gbOpen/BGD/ADM0/
"""
import json
from itertools import pairwise
from pathlib import Path

_boundary = json.loads(Path(__file__).with_name("bangladesh.geojson").read_text(encoding="utf8"))
_polygons = _boundary["features"][0]["geometry"]["coordinates"]


def _inside_ring(x, y, ring):
    # Odd crossings of a ray running east from the pin indicate the interior.
    inside = False
    for (x1, y1), (x2, y2) in pairwise(ring):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def in_bangladesh(latitude, longitude):
    return any(
        _inside_ring(longitude, latitude, outer)
        and not any(_inside_ring(longitude, latitude, hole) for hole in holes)
        for outer, *holes in _polygons
    )
