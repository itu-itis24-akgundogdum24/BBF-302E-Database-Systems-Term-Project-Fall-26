"""Shared helper for reading the Kaggle ``styles.csv`` file.

Responsible: Hasan Basri Ayvat

Dataset: "Fashion Product Images (Small)" on Kaggle
https://www.kaggle.com/datasets/paramaggarwal/fashion-product-images-small

Download it and place ``styles.csv`` at ``seed/styles.csv`` (and, optionally,
the ``images/`` folder at ``seed/images/``). Both are ignored by Git.

The file has these columns:
    id, gender, masterCategory, subCategory, articleType,
    baseColour, season, year, usage, productDisplayName

Some rows of the original file contain commas inside productDisplayName
without quotes, so they have more than 10 fields. ``read_styles`` joins the
extra fields back into the product name instead of dropping those rows.

Usage from any seed script (run from the project folder):

    from seed.kaggle_styles import read_styles

    for row in read_styles():
        if row.is_clothing:
            print(row.product_id, row.display_name, row.season)
"""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_STYLES_CSV = PROJECT_ROOT / "seed" / "styles.csv"
DEFAULT_IMAGES_DIR = PROJECT_ROOT / "seed" / "images"
KAGGLE_URL = "https://www.kaggle.com/datasets/paramaggarwal/fashion-product-images-small"

COLUMNS = (
    "id", "gender", "masterCategory", "subCategory", "articleType",
    "baseColour", "season", "year", "usage", "productDisplayName",
)

# Only clothing-related groups are used (Milestone 2, Section 7).
CLOTHING_MASTER_CATEGORIES = ("Apparel", "Footwear", "Accessories")

# Season names used in the Season table. The dataset calls autumn "Fall".
SEASONS = ("Spring", "Summer", "Autumn", "Winter")
_SEASON_ALIASES = {"fall": "Autumn"}

# Values that mean "unknown" in the dataset.
_MISSING = {"", "na", "n/a", "nan", "none", "null"}


@dataclass(frozen=True)
class StyleRow:
    """One cleaned product row of styles.csv. Missing values are None."""

    product_id: int
    gender: Optional[str]
    master_category: Optional[str]
    sub_category: Optional[str]
    article_type: Optional[str]
    base_colour: Optional[str]
    season: Optional[str]          # Spring / Summer / Autumn / Winter
    year: Optional[int]
    usage: Optional[str]
    display_name: Optional[str]

    @property
    def is_clothing(self) -> bool:
        return self.master_category in CLOTHING_MASTER_CATEGORIES

    @property
    def image_name(self) -> str:
        """File name of the product photo inside the dataset's images/ folder."""
        return f"{self.product_id}.jpg"

    def image_file(self, images_dir: Path | str = DEFAULT_IMAGES_DIR) -> Path:
        return Path(images_dir) / self.image_name


def clean(value: Optional[str]) -> Optional[str]:
    """Strip spaces; return None for empty or 'NA'-like values."""
    if value is None:
        return None
    value = " ".join(value.split())
    return None if value.casefold() in _MISSING else value


def normalize_season(value: Optional[str]) -> Optional[str]:
    """'Fall' -> 'Autumn', 'summer' -> 'Summer'. Unknown values -> None."""
    value = clean(value)
    if value is None:
        return None
    season = _SEASON_ALIASES.get(value.casefold(), value.title())
    return season if season in SEASONS else None


def _to_int(value: Optional[str]) -> Optional[int]:
    value = clean(value)
    if value is None:
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def read_styles(path: Path | str = DEFAULT_STYLES_CSV) -> Iterator[StyleRow]:
    """Yield every valid product of styles.csv as a StyleRow.

    Rows without a numeric id or with too few fields are skipped.
    Raises FileNotFoundError with download instructions if the file is missing.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Download styles.csv from {KAGGLE_URL} "
            "and place it at seed/styles.csv."
        )

    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        header = [column.strip() for column in next(reader, [])]
        if tuple(header[: len(COLUMNS)]) != COLUMNS:
            raise ValueError(
                f"Unexpected styles.csv header: {header}. Expected: {list(COLUMNS)}"
            )

        for fields in reader:
            if len(fields) < len(COLUMNS):
                continue
            if len(fields) > len(COLUMNS):
                # Unquoted commas inside productDisplayName (the last column).
                fields = fields[: len(COLUMNS) - 1] + [",".join(fields[len(COLUMNS) - 1:])]

            product_id = _to_int(fields[0])
            if product_id is None:
                continue

            yield StyleRow(
                product_id=product_id,
                gender=clean(fields[1]),
                master_category=clean(fields[2]),
                sub_category=clean(fields[3]),
                article_type=clean(fields[4]),
                base_colour=clean(fields[5]),
                season=normalize_season(fields[6]),
                year=_to_int(fields[7]),
                usage=clean(fields[8]),
                display_name=clean(fields[9]),
            )


def value_counts(rows: Iterable[StyleRow], attribute: str) -> Counter:
    """How often each non-missing value of one attribute occurs, e.g.
    value_counts(read_styles(), "base_colour")["Black"]."""
    return Counter(
        value for value in (getattr(row, attribute) for row in rows) if value is not None
    )
