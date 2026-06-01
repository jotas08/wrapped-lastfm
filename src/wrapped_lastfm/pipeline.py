from __future__ import annotations

from datetime import date
from pathlib import Path
import re

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "raw"
DATA_DIR = ROOT / "data"
BRONZE_DIR = DATA_DIR / "bronze"
SILVER_DIR = DATA_DIR / "silver"
GOLD_DIR = DATA_DIR / "gold"

SOURCE_COLUMNS = ["Artist", "Album", "AlbumId", "Track"]
RAW_DATE_PREFIX = "Date#"
BRONZE_DATE_COLUMN = "ScrobbledAtMs"
LOCAL_TIMEZONE = "America/Fortaleza"
ANALYSIS_YEAR = date.today().year
GOLD_TABLES = [
    "kpis",
    "artist_summary",
    "track_summary",
    "album_summary",
    "monthly_summary",
    "monthly_top_artist",
    "hourly_summary",
    "busy_hour_summary",
    "discovery_artist_summary",
    "daily_summary",
    "diversity_summary",
]
WEEKDAY_LABELS = {
    0: "Segunda",
    1: "Terca",
    2: "Quarta",
    3: "Quinta",
    4: "Sexta",
    5: "Sabado",
    6: "Domingo",
}


def list_raw_csvs(raw_dir: Path = RAW_DIR) -> list[Path]:
    if not raw_dir.exists():
        return []

    return sorted(raw_dir.glob("*.csv"))


def raw_schema_error(path: Path) -> str | None:
    try:
        columns = pd.read_csv(
            path,
            sep=";",
            encoding="utf-8-sig",
            nrows=0,
        ).columns
        find_raw_date_column(columns)
    except Exception as exc:
        return str(exc)

    missing_columns = set(SOURCE_COLUMNS) - set(columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        return f"Colunas obrigatorias ausentes no CSV: {missing}"

    return None


def list_compatible_raw_csvs(raw_dir: Path = RAW_DIR) -> list[Path]:
    return [path for path in list_raw_csvs(raw_dir) if raw_schema_error(path) is None]


def list_invalid_raw_csvs(raw_dir: Path = RAW_DIR) -> list[tuple[Path, str]]:
    invalid = []
    for path in list_raw_csvs(raw_dir):
        error = raw_schema_error(path)
        if error is not None:
            invalid.append((path, error))

    return invalid


def dataset_id_from_path(path: Path) -> str:
    dataset_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", path.stem).strip("._-")
    if not dataset_id:
        raise ValueError(f"Nome de arquivo invalido para dataset: {path.name}")

    return dataset_id


def medallion_paths(raw_path: Path) -> dict[str, Path]:
    dataset_id = dataset_id_from_path(raw_path)
    bronze_dir = BRONZE_DIR / dataset_id
    silver_dir = SILVER_DIR / dataset_id
    gold_dir = GOLD_DIR / dataset_id

    return {
        "bronze_dir": bronze_dir,
        "silver_dir": silver_dir,
        "gold_dir": gold_dir,
        "bronze": bronze_dir / "scrobbles.parquet",
        "silver": silver_dir / "scrobbles.parquet",
        "gold": gold_dir,
    }


def public_medallion_paths(raw_path: Path) -> dict[str, Path]:
    paths = medallion_paths(raw_path)
    return {
        "bronze": paths["bronze"],
        "silver": paths["silver"],
        "gold": paths["gold"],
    }


def find_raw_date_column(columns: pd.Index) -> str:
    date_columns = [column for column in columns if column.startswith(RAW_DATE_PREFIX)]

    if not date_columns:
        raise ValueError(
            f"Nenhuma coluna de data encontrada. Esperado prefixo '{RAW_DATE_PREFIX}'."
        )

    if len(date_columns) > 1:
        found = ", ".join(date_columns)
        raise ValueError(f"Mais de uma coluna de data encontrada: {found}")

    return date_columns[0]


def read_raw_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Arquivo raw nao encontrado: {path}")

    df = pd.read_csv(
        path,
        sep=";",
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False,
    )

    date_column = find_raw_date_column(df.columns)
    missing_columns = set(SOURCE_COLUMNS) - set(df.columns)
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"Colunas obrigatorias ausentes no CSV: {missing}")

    raw = df[SOURCE_COLUMNS + [date_column]].copy()
    return raw.rename(columns={date_column: BRONZE_DATE_COLUMN})


def build_bronze(raw_path: Path) -> pd.DataFrame:
    paths = medallion_paths(raw_path)
    paths["bronze_dir"].mkdir(parents=True, exist_ok=True)
    bronze = read_raw_csv(raw_path)
    bronze.to_parquet(paths["bronze"], index=False)
    return bronze


def build_silver(raw_path: Path, bronze: pd.DataFrame | None = None) -> pd.DataFrame:
    paths = medallion_paths(raw_path)
    paths["silver_dir"].mkdir(parents=True, exist_ok=True)

    if bronze is None:
        bronze = pd.read_parquet(paths["bronze"])

    silver = bronze.rename(
        columns={
            "Artist": "artist",
            "Album": "album",
            "AlbumId": "album_id",
            "Track": "track",
            BRONZE_DATE_COLUMN: "scrobbled_at_ms",
        }
    )

    text_columns = ["artist", "album", "album_id", "track"]
    for column in text_columns:
        silver[column] = silver[column].astype("string").str.strip()

    silver["scrobbled_at_ms"] = pd.to_numeric(
        silver["scrobbled_at_ms"],
        errors="coerce",
    )
    silver = silver.dropna(subset=["artist", "track", "scrobbled_at_ms"])
    silver["scrobbled_at_ms"] = silver["scrobbled_at_ms"].astype("int64")

    silver["scrobbled_at_utc"] = pd.to_datetime(
        silver["scrobbled_at_ms"],
        unit="ms",
        utc=True,
    )
    silver["scrobbled_at_local"] = silver["scrobbled_at_utc"].dt.tz_convert(
        LOCAL_TIMEZONE
    )
    silver["scrobble_date"] = silver["scrobbled_at_local"].dt.date
    silver["year"] = silver["scrobbled_at_local"].dt.year
    silver["month"] = silver["scrobbled_at_local"].dt.strftime("%Y-%m")
    silver["month_number"] = silver["scrobbled_at_local"].dt.month
    silver["weekday"] = silver["scrobbled_at_local"].dt.day_name()
    silver["weekday_number"] = silver["scrobbled_at_local"].dt.weekday
    silver["weekday_label"] = silver["weekday_number"].map(WEEKDAY_LABELS)
    silver["hour"] = silver["scrobbled_at_local"].dt.hour

    silver = silver.drop_duplicates(
        subset=["artist", "album", "album_id", "track", "scrobbled_at_ms"]
    ).sort_values("scrobbled_at_utc")

    silver.to_parquet(paths["silver"], index=False)
    return silver


def build_gold(
    raw_path: Path,
    silver: pd.DataFrame | None = None,
    analysis_year: int = ANALYSIS_YEAR,
) -> dict[str, pd.DataFrame]:
    paths = medallion_paths(raw_path)
    paths["gold_dir"].mkdir(parents=True, exist_ok=True)

    if silver is None:
        silver = pd.read_parquet(paths["silver"])

    analysis_start = pd.Timestamp(
        year=analysis_year,
        month=1,
        day=1,
        tz=LOCAL_TIMEZONE,
    )
    analysis = silver[silver["scrobbled_at_local"] >= analysis_start].copy()

    top_track = None
    if not analysis.empty:
        top_track = (
            analysis.groupby(["artist", "track"], dropna=False)
            .size()
            .reset_index(name="scrobbles")
            .sort_values(["scrobbles", "artist", "track"], ascending=[False, True, True])
            .iloc[0]
        )

    busiest_month = None
    busiest_day = None

    kpis = pd.DataFrame(
        [
            {
                "analysis_year": analysis_year,
                "total_scrobbles": len(analysis),
                "unique_artists": analysis["artist"].nunique(),
                "unique_tracks": analysis[["artist", "track"]]
                .drop_duplicates()
                .shape[0],
                "unique_albums": analysis.loc[
                    analysis["album"].astype("string").str.len() > 0, "album"
                ].nunique(),
                "first_scrobble": analysis["scrobbled_at_local"].min(),
                "last_scrobble": analysis["scrobbled_at_local"].max(),
                "obsession_artist": top_track["artist"] if top_track is not None else pd.NA,
                "obsession_track": top_track["track"] if top_track is not None else pd.NA,
                "obsession_scrobbles": int(top_track["scrobbles"])
                if top_track is not None
                else 0,
                "obsession_share": float(top_track["scrobbles"] / len(analysis))
                if top_track is not None and len(analysis) > 0
                else 0.0,
            }
        ]
    )

    artist_summary = (
        analysis.groupby("artist", dropna=False)
        .agg(
            scrobbles=("track", "size"),
            unique_tracks=("track", "nunique"),
            first_scrobble=("scrobbled_at_local", "min"),
            last_scrobble=("scrobbled_at_local", "max"),
        )
        .reset_index()
        .sort_values(["scrobbles", "artist"], ascending=[False, True])
    )

    track_summary = (
        analysis.groupby(["artist", "track"], dropna=False)
        .agg(
            scrobbles=("track", "size"),
            first_scrobble=("scrobbled_at_local", "min"),
            last_scrobble=("scrobbled_at_local", "max"),
        )
        .reset_index()
        .sort_values(["scrobbles", "artist", "track"], ascending=[False, True, True])
    )

    album_source = analysis[analysis["album"].astype("string").str.len() > 0]
    album_summary = (
        album_source.groupby(["artist", "album"], dropna=False)
        .agg(
            scrobbles=("track", "size"),
            unique_tracks=("track", "nunique"),
            first_scrobble=("scrobbled_at_local", "min"),
            last_scrobble=("scrobbled_at_local", "max"),
        )
        .reset_index()
        .sort_values(["scrobbles", "artist", "album"], ascending=[False, True, True])
    )

    monthly_summary = (
        analysis.groupby("month", dropna=False)
        .agg(
            scrobbles=("track", "size"),
            unique_artists=("artist", "nunique"),
            unique_tracks=("track", "nunique"),
        )
        .reset_index()
        .sort_values("month")
    )

    if not monthly_summary.empty:
        busiest_month = monthly_summary.sort_values(
            ["scrobbles", "month"], ascending=[False, True]
        ).iloc[0]
        kpis.loc[0, "busiest_month"] = busiest_month["month"]
        kpis.loc[0, "busiest_month_scrobbles"] = int(busiest_month["scrobbles"])
    else:
        kpis.loc[0, "busiest_month"] = pd.NA
        kpis.loc[0, "busiest_month_scrobbles"] = 0

    monthly_top_artist = (
        analysis.groupby(["month", "artist"], dropna=False)
        .agg(scrobbles=("track", "size"))
        .reset_index()
        .sort_values(["month", "scrobbles", "artist"], ascending=[True, False, True])
        .drop_duplicates(subset=["month"], keep="first")
        .sort_values("month")
    )

    hourly_summary = (
        analysis.groupby("hour", dropna=False)
        .agg(scrobbles=("track", "size"))
        .reset_index()
        .sort_values("hour")
    )

    busy_hour_summary = (
        analysis.groupby(["weekday_number", "weekday_label", "hour"], dropna=False)
        .agg(scrobbles=("track", "size"))
        .reset_index()
        .sort_values(["weekday_number", "hour"])
    )

    daily_summary = (
        analysis.groupby("scrobble_date", dropna=False)
        .agg(scrobbles=("track", "size"), unique_artists=("artist", "nunique"))
        .reset_index()
        .sort_values("scrobble_date")
    )

    if not daily_summary.empty:
        busiest_day = daily_summary.sort_values(
            ["scrobbles", "scrobble_date"], ascending=[False, True]
        ).iloc[0]
        kpis.loc[0, "busiest_day"] = busiest_day["scrobble_date"]
        kpis.loc[0, "busiest_day_scrobbles"] = int(busiest_day["scrobbles"])
    else:
        kpis.loc[0, "busiest_day"] = pd.NaT
        kpis.loc[0, "busiest_day_scrobbles"] = 0

    artist_first_seen = (
        silver.groupby("artist", dropna=False)
        .agg(first_scrobble=("scrobbled_at_local", "min"))
        .reset_index()
    )
    discovery_artist_summary = artist_summary.merge(
        artist_first_seen,
        on="artist",
        suffixes=("_year", ""),
    )
    discovery_artist_summary = (
        discovery_artist_summary[
            discovery_artist_summary["first_scrobble"] >= analysis_start
        ]
        .drop(columns=["first_scrobble_year"])
        .sort_values(["scrobbles", "artist"], ascending=[False, True])
    )

    if not discovery_artist_summary.empty:
        revelation = discovery_artist_summary.iloc[0]
        kpis.loc[0, "revelation_artist"] = revelation["artist"]
        kpis.loc[0, "revelation_scrobbles"] = int(revelation["scrobbles"])
    else:
        kpis.loc[0, "revelation_artist"] = pd.NA
        kpis.loc[0, "revelation_scrobbles"] = 0

    diversity_summary = monthly_summary.copy()
    if not diversity_summary.empty:
        diversity_summary["tracks_per_artist"] = (
            diversity_summary["unique_tracks"] / diversity_summary["unique_artists"]
        ).round(2)
        diversity_summary["scrobbles_per_artist"] = (
            diversity_summary["scrobbles"] / diversity_summary["unique_artists"]
        ).round(2)
    else:
        diversity_summary["tracks_per_artist"] = pd.Series(dtype="float64")
        diversity_summary["scrobbles_per_artist"] = pd.Series(dtype="float64")

    outputs = {
        "kpis": kpis,
        "artist_summary": artist_summary,
        "track_summary": track_summary,
        "album_summary": album_summary,
        "monthly_summary": monthly_summary,
        "monthly_top_artist": monthly_top_artist,
        "hourly_summary": hourly_summary,
        "busy_hour_summary": busy_hour_summary,
        "discovery_artist_summary": discovery_artist_summary,
        "daily_summary": daily_summary,
        "diversity_summary": diversity_summary,
    }

    for name, frame in outputs.items():
        frame.to_parquet(paths["gold_dir"] / f"{name}.parquet", index=False)

    return outputs


def build_medallion(raw_path: Path) -> dict[str, Path]:
    bronze = build_bronze(raw_path)
    silver = build_silver(raw_path, bronze)
    build_gold(raw_path, silver)

    return public_medallion_paths(raw_path)


def build_all_medallions(raw_dir: Path = RAW_DIR) -> dict[str, dict[str, Path]]:
    return {
        dataset_id_from_path(raw_path): build_medallion(raw_path)
        for raw_path in list_compatible_raw_csvs(raw_dir)
    }


def load_gold(raw_path: Path) -> dict[str, pd.DataFrame]:
    paths = medallion_paths(raw_path)
    missing = [
        name for name in GOLD_TABLES if not (paths["gold_dir"] / f"{name}.parquet").exists()
    ]
    should_rebuild = bool(missing)

    if not should_rebuild:
        kpis = pd.read_parquet(paths["gold_dir"] / "kpis.parquet")
        should_rebuild = (
            "analysis_year" not in kpis.columns
            or kpis["analysis_year"].iloc[0] != ANALYSIS_YEAR
        )

    if should_rebuild:
        build_medallion(raw_path)

    return {
        name: pd.read_parquet(paths["gold_dir"] / f"{name}.parquet")
        for name in GOLD_TABLES
    }
