from pathlib import Path
import sys

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from wrapped_lastfm.pipeline import (  # noqa: E402
    ANALYSIS_YEAR,
    build_medallion,
    dataset_id_from_path,
    list_compatible_raw_csvs,
    list_invalid_raw_csvs,
    load_gold,
    medallion_paths,
)
from wrapped_lastfm.musicbrainz import load_or_fetch_top_artist_locations  # noqa: E402


MONTH_LABELS = {
    1: "Jan",
    2: "Fev",
    3: "Mar",
    4: "Abr",
    5: "Mai",
    6: "Jun",
    7: "Jul",
    8: "Ago",
    9: "Set",
    10: "Out",
    11: "Nov",
    12: "Dez",
}
WEEKDAY_ORDER = ["Segunda", "Terca", "Quarta", "Quinta", "Sexta", "Sabado", "Domingo"]


def format_month(month: str) -> str:
    month_date = pd.to_datetime(month)
    return f"{MONTH_LABELS[month_date.month]}/{month_date.year}"


def format_number(value: int) -> str:
    return f"{int(value):,}".replace(",", ".")


st.set_page_config(
    page_title="Wrapped Last.fm",
    page_icon="♪",
    layout="wide",
)

st.title("Wrapped Last.fm")
st.caption(f"Analise os seus scrobbles no ano de {ANALYSIS_YEAR}")

raw_files = list_compatible_raw_csvs()
invalid_raw_files = list_invalid_raw_csvs()

if not raw_files:
    st.warning("Nenhum CSV compativel encontrado em raw/.")
    st.stop()

with st.sidebar:
    st.header("Dados")
    selected_raw = st.selectbox(
        "Arquivo",
        raw_files,
        format_func=lambda path: path.name,
    )
    st.caption(f"Dataset: {dataset_id_from_path(selected_raw)}")
    if invalid_raw_files:
        with st.expander("Arquivos ignorados"):
            for path, error in invalid_raw_files:
                st.write(f"{path.name}: {error}")
    rebuild = st.button("Reprocessar camadas")
    refresh_locations = st.button("Atualizar localizacoes")

paths = medallion_paths(selected_raw)

if rebuild or not paths["silver"].exists() or not paths["gold"].exists():
    with st.spinner("Processando scrobbles..."):
        build_medallion(selected_raw)

gold = load_gold(selected_raw)
kpis = gold["kpis"].iloc[0]
artist_summary = gold["artist_summary"]
track_summary = gold["track_summary"]
album_summary = gold["album_summary"]
monthly_summary = gold["monthly_summary"]
monthly_top_artist = gold["monthly_top_artist"]
hourly_summary = gold["hourly_summary"]
busy_hour_summary = gold["busy_hour_summary"]
discovery_artist_summary = gold["discovery_artist_summary"]
daily_summary = gold["daily_summary"]
diversity_summary = gold["diversity_summary"]

col1, col2, col3, col4 = st.columns(4)
col1.metric("Scrobbles", format_number(kpis["total_scrobbles"]))
col2.metric("Artistas", format_number(kpis["unique_artists"]))
col3.metric("Faixas", format_number(kpis["unique_tracks"]))
col4.metric("Albuns", format_number(kpis["unique_albums"]))

if int(kpis["total_scrobbles"]) == 0:
    st.info(f"Nenhum scrobble encontrado para o ano de {ANALYSIS_YEAR}.")
    st.stop()

first_scrobble = pd.to_datetime(kpis["first_scrobble"]).date()
last_scrobble = pd.to_datetime(kpis["last_scrobble"]).date()
# st.caption(f"Periodo analisado: {first_scrobble} a {last_scrobble}")

highlight1, highlight2, highlight3, highlight4 = st.columns(4)
highlight1.metric(
    "Mes mais ativo",
    format_month(kpis["busiest_month"]),
    f"{format_number(kpis['busiest_month_scrobbles'])} scrobbles",
)
highlight2.metric(
    "Dia mais musical",
    pd.to_datetime(kpis["busiest_day"]).strftime("%d/%m"),
    f"{format_number(kpis['busiest_day_scrobbles'])} scrobbles",
)
highlight3.metric(
    "Faixa obsessao",
    kpis["obsession_track"],
    f"{kpis['obsession_artist']} - {format_number(kpis['obsession_scrobbles'])}",
)
highlight4.metric(
    "Artista revelacao",
    kpis["revelation_artist"] if pd.notna(kpis["revelation_artist"]) else "Sem novo artista",
    f"{format_number(kpis['revelation_scrobbles'])} scrobbles",
)

tab_artists, tab_tracks, tab_albums, tab_time, tab_map = st.tabs(
    ["Artistas", "Faixas", "Albuns", "Tempo", "Mapa"]
)

with tab_artists:
    top_artists = artist_summary.head(10).set_index("artist")["scrobbles"]
    st.subheader("Top artistas")
    st.bar_chart(top_artists)
    st.dataframe(artist_summary.head(100), width="stretch", hide_index=True)

with tab_tracks:
    top_tracks = track_summary.head(10).copy()
    top_tracks["label"] = top_tracks["artist"] + " - " + top_tracks["track"]
    st.subheader("Top faixas")
    st.bar_chart(top_tracks.set_index("label")["scrobbles"])
    st.dataframe(track_summary.head(100), width="stretch", hide_index=True)

with tab_albums:
    top_albums = album_summary.head(10).copy()
    top_albums["label"] = top_albums["artist"] + " - " + top_albums["album"]
    st.subheader("Top albuns")
    st.bar_chart(top_albums.set_index("label")["scrobbles"])
    st.dataframe(album_summary.head(100), width="stretch", hide_index=True)

with tab_time:
    st.subheader("Scrobbles por mes")
    monthly_chart = monthly_summary.copy()
    monthly_chart["month"] = pd.to_datetime(monthly_chart["month"])
    st.line_chart(monthly_chart.set_index("month")["scrobbles"])

    st.subheader("Artista do mes")
    monthly_top = monthly_top_artist.copy()
    monthly_top["mes"] = monthly_top["month"].map(format_month)
    st.dataframe(
        monthly_top[["mes", "artist", "scrobbles"]],
        width="stretch",
        hide_index=True,
        column_config={
            "mes": "Mes",
            "artist": "Artista",
            "scrobbles": "Scrobbles",
        },
    )

    st.subheader("Diversidade musical")
    diversity_chart = diversity_summary.copy()
    diversity_chart["month"] = pd.to_datetime(diversity_chart["month"])
    diversity_chart = diversity_chart.rename(
        columns={
            "unique_artists": "Artistas unicos",
            "unique_tracks": "Faixas unicas",
        }
    )
    st.line_chart(
        diversity_chart.set_index("month")[["Artistas unicos", "Faixas unicas"]]
    )

    st.subheader("Scrobbles por hora do dia")
    st.bar_chart(hourly_summary.set_index("hour")["scrobbles"])

    st.subheader("Busy hour")
    heatmap = busy_hour_summary.copy()
    heatmap["weekday_label"] = pd.Categorical(
        heatmap["weekday_label"],
        categories=WEEKDAY_ORDER,
        ordered=True,
    )
    busy_hour_chart = (
        alt.Chart(heatmap)
        .mark_rect()
        .encode(
            x=alt.X("hour:O", title="Hora"),
            y=alt.Y("weekday_label:N", title="Dia", sort=WEEKDAY_ORDER),
            color=alt.Color("scrobbles:Q", title="Scrobbles"),
            tooltip=[
                alt.Tooltip("weekday_label:N", title="Dia"),
                alt.Tooltip("hour:O", title="Hora"),
                alt.Tooltip("scrobbles:Q", title="Scrobbles"),
            ],
        )
        .properties(height=260)
    )
    st.altair_chart(busy_hour_chart, width="stretch")

with tab_map:
    st.subheader("Top artistas no mapa")

    with st.spinner("Carregando localizacoes dos artistas..."):
        artist_locations = load_or_fetch_top_artist_locations(
            selected_raw,
            limit=10,
            force=refresh_locations,
        )

    mapped_artists = artist_locations.dropna(subset=["latitude", "longitude"]).copy()

    if mapped_artists.empty:
        st.info(
            "Nenhuma coordenada encontrada para os top artistas. "
            "Tente atualizar as localizacoes ou conferir os resultados da API."
        )
    else:
        mapped_artists["latitude"] = mapped_artists["latitude"].astype(float)
        mapped_artists["longitude"] = mapped_artists["longitude"].astype(float)
        max_scrobbles = mapped_artists["scrobbles"].max()
        mapped_artists["radius"] = (
            80000 + (mapped_artists["scrobbles"] / max_scrobbles) * 220000
        )
        mapped_artists["tooltip"] = (
            mapped_artists["artist"]
            + " - "
            + mapped_artists["scrobbles"].astype(str)
            + " scrobbles"
        )

        midpoint = mapped_artists[["latitude", "longitude"]].mean()
        layer = pdk.Layer(
            "ScatterplotLayer",
            data=mapped_artists,
            get_position=["longitude", "latitude"],
            get_radius="radius",
            get_fill_color=[230, 57, 70, 150],
            get_line_color=[255, 255, 255],
            line_width_min_pixels=1,
            pickable=True,
        )
        view_state = pdk.ViewState(
            latitude=float(midpoint["latitude"]),
            longitude=float(midpoint["longitude"]),
            zoom=1,
            pitch=0,
        )

        st.pydeck_chart(
            pdk.Deck(
                layers=[layer],
                initial_view_state=view_state,
                tooltip={
                    "html": "<b>{artist}</b><br>{scrobbles} scrobbles<br>{location_query}",
                    "style": {"color": "white"},
                },
            ),
            width="stretch",
        )

    st.dataframe(
        artist_locations[
            [
                "artist",
                "scrobbles",
                "matched_name",
                "location_query",
                # "lookup_status",
            ]
        ],
        width="stretch",
        hide_index=True,
        column_config={
            "artist": "Artista",
            "scrobbles": "Scrobbles",
            "matched_name": "MusicBrainz",
            "location_query": "Localizacao",
            # "lookup_status": "Status",
        },
    )
