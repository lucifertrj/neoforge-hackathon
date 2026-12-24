"""Read sizes, colours and materials out of WANDS's packed feature text, for display and
for the width filter. Search never sees any of this."""
import re
from functools import lru_cache

import numpy as np

from .data import load_products

WIDTH = ("overallwidth-sidetoside", "overalllength-endtoend", "overalllength-sidetoside", "overallwidth")
HEIGHT = ("overallheight-toptobottom",)
DEPTH = ("overalldepth-fronttoback", "overalllength-headtotoe", "overalllength-endtoend")
COLOUR = ("color", "upholsterycolor", "primarycolor", "framecolor", "finish", "topcolor", "basecolor")
MATERIAL = ("primarymaterial", "material", "upholsterymaterial", "framematerial", "topmaterial", "basematerial")

# First match wins, so the specific shapes come before the general ones.
KINDS = [(kind, re.compile(rx)) for kind, rx in (
    ("rug", r"\brugs?\b|\bmats?\b|chairmat"),
    ("chandelier", r"chandelier|pendant|flush mount|ceiling fan"),
    ("wall", r"wall art|mirror|wall clock|wall d|picture frame|wall mounted shel"),
    ("lamp", r"\blamps?\b"),
    ("sofa", r"sofas?\b(?! &)|loveseat|sectional|chaise|futon"),
    ("nightstand", r"nightstand|end table"),
    ("bed", r"\bbeds?\b|headboard|daybed"),
    ("stool", r"stool|ottoman|pouf"),
    ("chair", r"chair|recliner|rocker|glider"),
    ("shelf", r"bookcase|shel(?:f|ves|ving)|greenhouse|shoe storage"),
    ("drawers", r"dresser|chest|sideboard|buffet|cabinet|vanit|armoire|wardrobe|hamper|deck box|storage"),
    ("table", r"table|desk|island|\bbars?\b|bench|cart|stand"),
    ("plant", r"faux (?:floral|plant)|planter"),
    ("cushion", r"pillow|cushion"),
)]
NOT_THESE = re.compile(r"cover|bedding|pull|knob|lighting shade|linen|tablecloth|table top|hook")


def parse(text) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for part in str(text).split("|"):
        key, sep, value = part.partition(":")
        if sep and value.strip():
            out.setdefault(key.strip(), []).append(value.strip())
    return out


def _sizes(features, keys):
    for key in keys:
        found = sorted({float(v) for v in features.get(key, []) if re.fullmatch(r"\d+(\.\d+)?", v)} - {0.0})
        if found and found[-1] <= 300:  # over 25 feet is a typing error in the catalogue
            return found
    return []


def _words(features, keys, limit=3):
    for key in keys:
        found = list(dict.fromkeys(v for v in features.get(key, []) if v not in ("yes", "no") and len(v) < 40))
        if found:
            return found[:limit]
    return []


def kind_of(classes, product_name="") -> str:
    """Which outline to draw. The name stands in for the 7% of products with no class."""
    name = (" | ".join(classes) or product_name).lower()
    if not NOT_THESE.search(name):
        for kind, rx in KINDS:
            if rx.search(name):
                return kind
    return "box"


@lru_cache(maxsize=4096)
def details(row: int) -> dict:
    """Sizes are in inches. A product sold in several sizes lists them all."""
    p = load_products().iloc[row]
    f = parse(p.product_features)
    drawers = _sizes(f, ("numberofdrawers",))
    capacity = _sizes(f, ("weightcapacity",))
    return {
        "kind": kind_of(p.classes, p.product_name), "widths": _sizes(f, WIDTH), "heights": _sizes(f, HEIGHT),
        "depths": _sizes(f, DEPTH), "colours": _words(f, COLOUR), "materials": _words(f, MATERIAL),
        "style": (_words(f, ("dsprimaryproductstyle", "style"), 1) or [None])[0],
        "drawers": int(drawers[-1]) if drawers else None,
        "capacity": capacity[-1] if capacity else None,
    }


@lru_cache(maxsize=1)
def narrowest_widths() -> np.ndarray:
    """The smallest width each product is sold in, NaN if none is listed."""
    return np.array([(_sizes(parse(t), WIDTH) or [np.nan])[0] for t in load_products().product_features])
