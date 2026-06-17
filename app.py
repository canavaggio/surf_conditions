import io
import math
import requests
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Maine Surf Planner", page_icon="🌊", layout="wide")

LATEST_OBS_URL = "https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt"
HIST_5DAY_URL = "https://www.ndbc.noaa.gov/data/5day2/{station}_5day.txt"

SPOTS = [
    {"spot": "Wells Beach", "lat": 43.316, "lon": -70.563, "beach_facing_deg": 110},
    {"spot": "Ogunquit / Maine Beach", "lat": 43.248, "lon": -70.596, "beach_facing_deg": 100},
    {"spot": "Long Sands (York)", "lat": 43.150, "lon": -70.626, "beach_facing_deg": 100},
    {"spot": "Higgins Beach", "lat": 43.547, "lon": -70.200, "beach_facing_deg": 95},
]

CANDIDATE_BUOYS = ["44007", "44027", "44098", "44013", "44032", "44033", "44034", "44073"]

def to_float(x):
    try:
        if str(x) == "MM":
            return None
        return float(x)
    except Exception:
        return None

def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))

def angular_diff(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)

def wind_label(wind_from_deg, beach_facing_deg):
    if wind_from_deg is None:
        return "unknown"
    diff = angular_diff(wind_from_deg, beach_facing_deg)
    if diff <= 45:
        return "onshore"
    if diff >= 135:
        return "offshore"
    return "side-shore"

def swell_alignment_score(mwd, beach_facing_deg):
    if mwd is None:
        return 0.0
    diff = angular_diff(mwd, beach_facing_deg)
    return max(0.0, 1 - diff / 90)

def surf_score(wvht, dpd, mwd, wdir, wspd, beach_facing_deg):
    score = 0

    if wvht is not None:
        if 0.5 <= wvht <= 1.5:
            score += 35
        elif 0.3 <= wvht < 0.5 or 1.5 < wvht <= 2.0:
            score += 20
        elif wvht > 2.0:
            score += 10

    if dpd is not None:
        if dpd >= 10:
            score += 30
        elif dpd >= 8:
            score += 22
        elif dpd >= 6:
            score += 12

    score += round(20 * swell_alignment_score(mwd, beach_facing_deg))

    wl = wind_label(wdir, beach_facing_deg)
    if wspd is not None:
        if wl == "offshore":
            score += 20 if wspd <= 8 else 10 if wspd <= 12 else 0
        elif wl == "side-shore":
            score += 10 if wspd <= 8 else 4 if wspd <= 12 else -5
        elif wl == "onshore":
            score += 2 if wspd <= 5 else -8 if wspd <= 10 else -18

    return max(0, min(100, score))

def decision(score):
    if score >= 70:
        return "Go"
    if score >= 45:
        return "Maybe"
    return "No-go"

@st.cache_data(ttl=900)
def parse_latest_obs():
    r = requests.get(LATEST_OBS_URL, timeout=30)
    r.raise_for_status()
    lines = r.text.splitlines()
    header = lines[0].lstrip("#").split()
    data = "\n".join(lines[2:])
    df = pd.read_csv(io.StringIO(data), sep=r"\s+", names=header, engine="python")
    df = df[df["STN"].astype(str).isin(CANDIDATE_BUOYS)].copy()

    for col in ["LAT", "LON", "WVHT", "DPD", "APD", "MWD", "WDIR", "WSPD", "WTMP", "ATMP"]:
        if col in df.columns:
            df[col] = df[col].apply(to_float)
    return df

@st.cache_data(ttl=900)
def parse_5day_station(station):
    url = HIST_5DAY_URL.format(station=station)
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    lines = r.text.splitlines()
    header = lines[0].lstrip("#").split()
    data = "\n".join(lines[2:])
    df = pd.read_csv(io.StringIO(data), sep=r"\s+", names=header, engine="python")

    df["datetime"] = pd.to_datetime(
        df[["YY", "MM", "DD", "hh", "mm"]].rename(
            columns={"YY": "year", "MM": "month", "DD": "day", "hh": "hour", "mm": "minute"}
        ),
        errors="coerce"
    )

    for col in ["WVHT", "DPD", "APD", "MWD", "WDIR", "WSPD", "WTMP", "ATMP"]:
        if col in df.columns:
            df[col] = df[col].apply(to_float)

    return df.sort_values("datetime")

def nearest_buoy_for_spot(spot_row, obs_df):
    tmp = obs_df.copy()
    tmp["distance_km"] = tmp.apply(
        lambda r: haversine_km(spot_row["lat"], spot_row["lon"], r["LAT"], r["LON"]), axis=1
    )
    return tmp.sort_values("distance_km").iloc[0]

st.title("🌊 Maine Surf Planner")
st.caption("Prototype Streamlit basé sur les bouées NOAA/NDBC")

obs_df = parse_latest_obs()
spot_name = st.sidebar.selectbox("Choisis un spot", [s["spot"] for s in SPOTS])
spot = next(s for s in SPOTS if s["spot"] == spot_name)

best = nearest_buoy_for_spot(spot, obs_df)
score = surf_score(
    best.get("WVHT"),
    best.get("DPD"),
    best.get("MWD"),
    best.get("WDIR"),
    best.get("WSPD"),
    spot["beach_facing_deg"],
)
status = decision(score)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Spot", spot["spot"])
c2.metric("Bouée la plus proche", best["STN"])
c3.metric("Distance bouée", f"{best['distance_km']:.1f} km")
c4.metric("Décision", status)

c5, c6, c7, c8 = st.columns(4)
c5.metric("Vague (m)", f"{best['WVHT']:.2f}" if pd.notnull(best["WVHT"]) else "NA")
c6.metric("Période (s)", f"{best['DPD']:.1f}" if pd.notnull(best["DPD"]) else "NA")
c7.metric("Vent (m/s)", f"{best['WSPD']:.1f}" if pd.notnull(best["WSPD"]) else "NA")
c8.metric("Type de vent", wind_label(best.get("WDIR"), spot["beach_facing_deg"]))

st.progress(score / 100, text=f"Surf score: {score}/100")

with st.expander("Voir les données actuelles"):
    current = pd.DataFrame([{
        "spot": spot["spot"],
        "nearest_buoy": best["STN"],
        "buoy_distance_km": round(best["distance_km"], 1),
        "wave_height_m": best.get("WVHT"),
        "dominant_period_s": best.get("DPD"),
        "mean_wave_dir_deg": best.get("MWD"),
        "wind_from_deg": best.get("WDIR"),
        "wind_speed_mps": best.get("WSPD"),
        "wind_type_vs_beach": wind_label(best.get("WDIR"), spot["beach_facing_deg"]),
        "water_temp_c": best.get("WTMP"),
        "air_temp_c": best.get("ATMP"),
        "score_0_100": score,
        "decision": status,
    }])
    st.dataframe(current, use_container_width=True)

hist = parse_5day_station(best["STN"])

tab1, tab2, tab3 = st.tabs(["Wave height", "Period", "Wind"])

with tab1:
    fig1 = px.line(
        hist,
        x="datetime",
        y="WVHT",
        markers=True,
        title=f"Wave height - buoy {best['STN']}"
    )
    fig1.update_layout(height=420)
    st.plotly_chart(fig1, use_container_width=True)

with tab2:
    fig2 = px.line(
        hist,
        x="datetime",
        y="DPD",
        markers=True,
        title=f"Dominant period - buoy {best['STN']}"
    )
    fig2.update_layout(height=420)
    st.plotly_chart(fig2, use_container_width=True)

with tab3:
    fig3 = px.line(
        hist,
        x="datetime",
        y="WSPD",
        markers=True,
        title=f"Wind speed - buoy {best['STN']}"
    )
    fig3.update_layout(height=420)
    st.plotly_chart(fig3, use_container_width=True)

import streamlit as st
import folium
import pandas as pd
from streamlit_folium import st_folium

st.subheader("Surf spots & buoy map")

spots = pd.DataFrame([
    {"name": "Wells Beach", "type": "spot", "lat": 43.30592, "lon": -70.56505},
    {"name": "Ogunquit Beach", "type": "spot", "lat": 43.25592, "lon": -70.59172},
    {"name": "Short Sands", "type": "spot", "lat": 43.17425, "lon": -70.60755},
    {"name": "Higgins Beach", "type": "spot", "lat": 43.5480, "lon": -70.2830},
])

buoys = pd.DataFrame([
    {"name": "Buoy 44030 - Western Maine Shelf", "type": "buoy", "lat": 43.179, "lon": -70.426},
    {"name": "Buoy 44073 - Gulf of Maine Buoy", "type": "buoy", "lat": 43.020, "lon": -70.540},
    {"name": "Buoy 44007 - Portland - 12 NM SouthEast of Portland", "type": "buoy", "lat": 43.525, "lon": -70.140},
    

])

all_points = pd.concat([spots, buoys], ignore_index=True)

center_lat = all_points["lat"].mean()
center_lon = all_points["lon"].mean()

m = folium.Map(
    location=[center_lat, center_lon],
    zoom_start=9,
    tiles="OpenStreetMap"
)

for _, row in spots.iterrows():
    folium.Marker(
        location=[row["lat"], row["lon"]],
        popup=f"{row['name']} (spot)",
        tooltip=row["name"],
        icon=folium.Icon(color="blue", icon="flag")
    ).add_to(m)

for _, row in buoys.iterrows():
    folium.Marker(
        location=[row["lat"], row["lon"]],
        popup=f"{row['name']} (buoy)",
        tooltip=row["name"],
        icon=folium.Icon(color="red", icon="info-sign")
    ).add_to(m)

buoy_lat = buoys.iloc[0]["lat"]
buoy_lon = buoys.iloc[0]["lon"]

for _, row in spots.iterrows():
    folium.PolyLine(
        locations=[
            [row["lat"], row["lon"]],
            [buoy_lat, buoy_lon]
        ],
        color="orange",
        weight=2.5,
        opacity=0.8
    ).add_to(m)

st_data = st_folium(m, width=1000, height=600)

if st_data.get("last_clicked"):
    st.write("Last clicked coordinates:", st_data["last_clicked"])
st.markdown(
    """
### Idées pour demain
- Ajouter une vraie carte des bouées et spots.
- Brancher une source de prévision vent/houle.
- Rendre le score configurable selon ton niveau et ta board.
"""
)