"""Shared, cleaned pandas loader for the Kaggle Fashion Product Images CSV."""

from pathlib import Path

import pandas as pd

from seed.kaggle_styles import (
    CLOTHING_MASTER_CATEGORIES,
    COLUMNS,
    DEFAULT_STYLES_CSV,
    SEASONS,
)

_MISSING_VALUES = {"", "na", "n/a", "nan", "none", "null"}
_REQUIRED_COLUMNS = ("season", "usage", "baseColour")


def normalize_season(value: str | None) -> str | None:
    """Normalize Kaggle's season labels, including Fall -> Autumn."""
    if not isinstance(value, str):
        return None
    normalized = value.strip().casefold()
    if normalized == "fall":
        normalized = "autumn"
    normalized = normalized.title()
    return normalized if normalized in SEASONS else None


def load_styles(
    path: Path | str = DEFAULT_STYLES_CSV,
    *,
    required_columns: tuple[str, ...] = _REQUIRED_COLUMNS,
    clothing_only: bool = True,
) -> pd.DataFrame:
    """Read valid rows, normalize fields and optionally keep clothing products.

    Pandas skips malformed CSV records. The returned frame keeps Kaggle's
    original column names so other seed modules can share the same interface.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Kaggle styles.csv was not found: {path}")

    frame = pd.read_csv(
        path,
        encoding="utf-8-sig",
        dtype="string",
        engine="python",
        on_bad_lines="skip",
        keep_default_na=False,
    )
    missing_columns = set(COLUMNS).difference(frame.columns)
    if missing_columns:
        raise ValueError(
            "styles.csv is missing required columns: "
            + ", ".join(sorted(missing_columns))
        )

    for column in COLUMNS:
        frame[column] = (
            frame[column]
            .astype("string")
            .str.replace(r"\s+", " ", regex=True)
            .str.strip()
        )
        frame.loc[frame[column].str.casefold().isin(_MISSING_VALUES), column] = pd.NA

    frame["season"] = frame["season"].map(normalize_season).astype("string")

    for column in required_columns:
        if column not in frame.columns:
            raise ValueError(f"Unknown required Kaggle column: {column}")
        frame = frame.loc[frame[column].notna()]

    if clothing_only:
        frame = frame.loc[
            frame["masterCategory"].isin(CLOTHING_MASTER_CATEGORIES)
        ]

    if "id" in frame.columns:
        frame["id"] = pd.to_numeric(frame["id"], errors="coerce").astype("Int64")
        frame = frame.loc[frame["id"].notna()]

    return frame.reset_index(drop=True)
