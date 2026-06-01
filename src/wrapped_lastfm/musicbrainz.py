from __future__ import annotations

from pathlib import Path
import time

import pandas as pd
import requests

from wrapped_lastfm.pipeline import DATA_DIR, dataset_id_from_path, load_gold


MUSICBRAINZ_API_URL = "https://musicbrainz.org/ws/2/artist/"
NOMINATIM_API_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "wrapped-lastfm/0.1 (local personal Streamlit app)"
REQUEST_DELAY_SECONDS = 1.1
REQUEST_TIMEOUT_SECONDS = 20
LOCATION_COLUMNS = [
    "artist",
    "mbid",
    "matched_name",
    "match_score",
    "artist_type",
    "country",
    "area",
    "begin_area",
    "location_query",
    "latitude",
    "longitude",
    "lookup_status",
    "lookup_error",
]


def artist_locations_path(raw_path: Path) -> Path:
    return DATA_DIR / "enrichment" / dataset_id_from_path(raw_path) / "artist_locations.parquet"


def empty_locations_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=LOCATION_COLUMNS)


def read_location_cache(raw_path: Path) -> pd.DataFrame:
    path = artist_locations_path(raw_path)
    if not path.exists():
        return empty_locations_frame()

    cache = pd.read_parquet(path)
    for column in LOCATION_COLUMNS:
        if column not in cache.columns:
            cache[column] = pd.NA

    return cache[LOCATION_COLUMNS].copy()


def write_location_cache(raw_path: Path, cache: pd.DataFrame) -> None:
    path = artist_locations_path(raw_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cache[LOCATION_COLUMNS].to_parquet(path, index=False)


def request_json(url: str, params: dict[str, str | int]) -> dict:
    response = requests.get(
        url,
        params=params,
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()


def search_musicbrainz_artist(artist: str) -> dict | None:
    data = request_json(
        MUSICBRAINZ_API_URL,
        {
            "query": artist,
            "fmt": "json",
            "limit": 1,
        },
    )
    artists = data.get("artists", [])
    if not artists:
        return None

    return artists[0]


def build_location_query(artist_data: dict) -> tuple[str | None, str | None, str | None, str | None]:
    begin_area = artist_data.get("begin-area") or {}
    area = artist_data.get("area") or {}
    country = artist_data.get("country")

    begin_area_name = begin_area.get("name")
    area_name = area.get("name")
    location_name = begin_area_name or area_name

    if not location_name:
        return None, country, area_name, begin_area_name

    if begin_area_name:
        return begin_area_name, country, area_name, begin_area_name

    if country and country not in location_name:
        return f"{location_name}, {country}", country, area_name, begin_area_name

    return location_name, country, area_name, begin_area_name


def geocode_location(location_query: str) -> tuple[float | None, float | None]:
    data = request_json(
        NOMINATIM_API_URL,
        {
            "q": location_query,
            "format": "jsonv2",
            "limit": 1,
        },
    )

    if not data:
        return None, None

    return float(data[0]["lat"]), float(data[0]["lon"])


def lookup_artist_location(artist: str) -> dict:
    row = {column: pd.NA for column in LOCATION_COLUMNS}
    row["artist"] = artist

    try:
        artist_data = search_musicbrainz_artist(artist)
        time.sleep(REQUEST_DELAY_SECONDS)

        if artist_data is None:
            row["lookup_status"] = "not_found"
            return row

        location_query, country, area, begin_area = build_location_query(artist_data)

        row.update(
            {
                "mbid": artist_data.get("id"),
                "matched_name": artist_data.get("name"),
                "match_score": artist_data.get("score"),
                "artist_type": artist_data.get("type"),
                "country": country,
                "area": area,
                "begin_area": begin_area,
                "location_query": location_query,
            }
        )

        if not location_query:
            row["lookup_status"] = "no_area"
            return row

        latitude, longitude = geocode_location(location_query)
        time.sleep(REQUEST_DELAY_SECONDS)
        row["latitude"] = latitude
        row["longitude"] = longitude
        row["lookup_status"] = "mapped" if latitude is not None else "not_geocoded"
    except Exception as exc:
        row["lookup_status"] = "error"
        row["lookup_error"] = str(exc)

    return row


def load_or_fetch_top_artist_locations(
    raw_path: Path,
    limit: int = 10,
    force: bool = False,
) -> pd.DataFrame:
    top_artists = load_gold(raw_path)["artist_summary"].head(limit)[
        ["artist", "scrobbles"]
    ].copy()

    cache = empty_locations_frame() if force else read_location_cache(raw_path)
    cached_artists = set(cache["artist"].dropna()) if not cache.empty else set()
    missing_artists = [
        artist for artist in top_artists["artist"].tolist() if artist not in cached_artists
    ]

    if missing_artists:
        new_rows = [lookup_artist_location(artist) for artist in missing_artists]
        cache = pd.concat([cache, pd.DataFrame(new_rows)], ignore_index=True)
        cache = cache.drop_duplicates(subset=["artist"], keep="last")
        write_location_cache(raw_path, cache)

    return top_artists.merge(cache, on="artist", how="left")
