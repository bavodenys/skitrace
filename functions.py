import gpxpy
import requests
from shapely.geometry import LineString, Point
from shapely.ops import transform
import pyproj
from datetime import timedelta, datetime
import math
import time
from xml.etree.ElementTree import Element, SubElement, tostring

# -----------------------------
# Calibrations
# -----------------------------
MAX_DIST_ENTER = 20    # meters to enter lift
MAX_DIST_STAY = 40     # meters to stay on lift
MIN_LIFT_VSPEED = 0.2  # minimum vertical speed to enter lift
EXIT_VSPEED = 0.1      # vertical speed indicating exit (top station)
# Ski run thresholds
MIN_RUN_VSPEED = -0.5   # vertical speed indicating downhill
MAX_RUN_DIST = 40       # maximum distance to run geometry
FILLED_MAX_DURATION = timedelta(seconds=60) # max duration to fill None gaps
MIN_RUN_DURATION = timedelta(seconds=30)

SOME_THRESHOLD_METERS = 250

OVERPASS_URLS = [ "https://overpass-api.de/api/interpreter",
                  "https://overpass.openstreetmap.fr/api/interpreter",
                  "https://overpass.kumi.systems/api/interpreter",
]


def load_gpx_points(gpx_file):
    gpx = gpxpy.parse(gpx_file)
    points = []
    for track in gpx.tracks:
        for segment in track.segments:
            for p in segment.points:
                points.append({
                    "lat": p.latitude,
                    "lon": p.longitude,
                    "ele": p.elevation,
                    "time": p.time
                })
    return points

def compute_bbox(points, margin=0.01):
    lats = [p["lat"] for p in points]
    lons = [p["lon"] for p in points]

    return (
        min(lats) - margin,
        min(lons) - margin,
        max(lats) + margin,
        max(lons) + margin
    )

def fetch_osm_features(bbox, retries=3):
    query = f"""
    [out:json][timeout:180];
    (
      way["aerialway"]({bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]});
      way["piste:type"]({bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]});
    );
    out geom;
    """

    for url in OVERPASS_URLS:
        for attempt in range(retries):
            try:
                response = requests.post(
                    url,
                    data={"data": query},
                    timeout=60
                )
                response.raise_for_status()
                return response.json()

            except Exception as e:
                wait = 2 ** attempt
                print(f"Fout bij {url} (poging {attempt+1}/{retries}): {e}")
                print(f"Wachten {wait} seconden…")
                time.sleep(wait)

        print(f"Server faalde: {url}, probeer volgende mirror…")

    raise RuntimeError("Alle Overpass-servers faalden")


def parse_osm_features(osm_data):
    features = []

    for el in osm_data["elements"]:
        if "geometry" not in el:
            continue

        coords = [(p["lon"], p["lat"]) for p in el["geometry"]]
        geom = LineString(coords)
        tags = el.get("tags", {})

        if "aerialway" in tags:
            feature_type = "lift"
        elif tags.get("piste:type") == "downhill":
            feature_type = "run"
        else:
            continue

        features.append({
            "id": el["id"],
            "type": feature_type,
            "name": tags.get("name"),
            "tags": tags,
            "geometry": geom
        })

    return features

# Convert everything to a flat local map
def project_features_and_points(features, points, bbox):
    min_lat, min_lon, max_lat, max_lon = bbox
    center_lon = (min_lon + max_lon) / 2
    utm_zone = int((center_lon + 180) / 6) + 1
    utm_crs = f"EPSG:{32600 + utm_zone}"

    project = pyproj.Transformer.from_crs(
        "EPSG:4326", utm_crs, always_xy=True
    ).transform

    for f in features:
        f["geometry"] = transform(project, f["geometry"])

    for p in points:
        p["x"], p["y"] = project(p["lon"], p["lat"])

    return project

# Calculate the speeds
def compute_speeds(points):
    points[0]["speed"] = 0
    points[0]["v_speed"] = 0

    for i in range(1, len(points)):
        p1, p2 = points[i - 1], points[i]
        dt = (p2["time"] - p1["time"]).total_seconds()

        if dt <= 0:
            p2["speed"] = 0
            p2["v_speed"] = 0
            continue

        dx = p2["x"] - p1["x"]
        dy = p2["y"] - p1["y"]
        dist = math.hypot(dx, dy)

        p2["speed"] = dist / dt
        p2["v_speed"] = (p2["ele"] - p1["ele"]) / dt

def match_points_to_features(points, features):
    current_lift = None
    current_run = None

    for p in points:
        p["match"] = None
        pt = Point(p["x"], p["y"])

        # ---- LIFT ----
        if current_lift:
            if (
                current_lift["geometry"].distance(pt) < MAX_DIST_STAY
                and p["v_speed"] > EXIT_VSPEED
            ):
                p["match"] = current_lift
                continue
            current_lift = None

        for f in features:
            if f["type"] == "lift" and \
               f["geometry"].distance(pt) < MAX_DIST_ENTER and \
               p["v_speed"] > MIN_LIFT_VSPEED:
                current_lift = f
                p["match"] = f
                break

        if p["match"]:
            continue

        # ---- RUN ----
        if current_run:
            if (
                current_run["geometry"].distance(pt) < MAX_RUN_DIST
                and p["v_speed"] < MIN_RUN_VSPEED * 0.5
            ):
                p["match"] = current_run
                continue
            current_run = None

        for f in features:
            if f["type"] == "run" and \
               f["geometry"].distance(pt) < MAX_RUN_DIST and \
               p["v_speed"] < MIN_RUN_VSPEED:
                current_run = f
                p["match"] = f
                break

# This function groups consecutive GPX points that match the same OSM feature (same lift or same ski run) into segments.
def build_segments(points):
    segments = []
    current = None

    for p in points:
        f = p["match"]
        if not f:
            continue

        if current is None or current["id"] != f["id"]:
            if "piste:difficulty" in f["tags"]:
                difficulty = f["tags"]["piste:difficulty"]
            else:
                difficulty = None

            current = {
                "id": f["id"],
                "type": f["type"],
                "name": f["name"],
                "difficulty": difficulty,
                "points": []
            }
            segments.append(current)

        current["points"].append(p)

    return segments

def resolve_run_names(segments, features):
    runs = [f for f in features if f["type"] == "run" and f["name"]]

    for seg in segments:
        if seg["type"] != "run" or seg["name"]:
            continue

        best, best_score = None, float("inf")
        for r in runs:
            d = sum(
                r["geometry"].distance(Point(p["x"], p["y"]))
                for p in seg["points"]
            ) / len(seg["points"])

            if d < best_score:
                best, best_score = r, d

        if best and best_score < SOME_THRESHOLD_METERS:
            seg["name"] = best["name"]

def finalize_segments(segments):
    results = []

    for seg in segments:
        if len(seg["points"]) < 10:
            continue

        duration = seg["points"][-1]["time"] - seg["points"][0]["time"]
        v_avg = sum(p["v_speed"] for p in seg["points"]) / len(seg["points"])

        if seg["type"] == "lift" and v_avg < -0.2:
            continue
        if seg["type"] == "run" and (v_avg > 0 or duration < MIN_RUN_DURATION):
            continue

        results.append({
            "type": seg["type"],
            "name": seg["name"],
            "id": seg["id"],
            "difficulty": seg["difficulty"],
            "duration": duration
        })

    return merge_segments(fill_none_gaps(results))

def fill_none_gaps(results):
    filled = []
    prev = None

    for r in results:
        if r["name"] is None and prev and \
           r["type"] == prev["type"] and \
           r["duration"] <= FILLED_MAX_DURATION:
            r["name"] = prev["name"]

        filled.append(r)
        prev = r

    return filled

def merge_segments(results):
    merged = []

    for r in results:
        if not merged:
            merged.append(r)
            continue

        last = merged[-1]
        if r["type"] == last["type"] and r["name"] == last["name"]:
            last["duration"] += r["duration"]
        else:
            merged.append(r)

    return merged


def process_gpx_file(gpx_file):
    points = load_gpx_points(gpx_file)
    bbox = compute_bbox(points)

    osm_data = fetch_osm_features(bbox)
    features = parse_osm_features(osm_data)

    project_features_and_points(features, points, bbox)
    compute_speeds(points)
    match_points_to_features(points, features)

    segments = build_segments(points)
    resolve_run_names(segments, features)
    results = finalize_segments(segments)

    return results

def get_ski_activities(access_token):
    api_url = "https://www.strava.com/api/v3/"
    time_limit = 7
    ski_types = {
        "AlpineSki",
        "BackcountrySki",
        "NordicSki",
        "Snowboard"
    }
    # Gather the user activities
    activities = []
    x = 1
    start_time = time.time()

    while True:
        # Fetch activities and add to activities
        header = {'Authorization': 'Bearer ' + access_token}
        param = {'perPage': 25, 'page': x}
        activities_temp = requests.get(api_url + "athlete/activities", headers=header, params=param).json()
        for activity in activities_temp:
            if activity.get("sport_type") in ski_types:
                activities.append(activity)
        # If number of added activities < 10O -> last page was fetched
        elapsed_time = time.time() - start_time
        if len(activities_temp) < 25 or elapsed_time > time_limit:
            break
        if len(activities) >= 10:
            break
        x = x + 1

    return activities

def process_streams(streams):
    """
    Convert Strava streams (latlng, altitude, time) into a list of track points
    similar to what a GPX parser would produce.

    Output format:
    [
        {"lat": 47.123, "lon": 12.456, "ele": 1234.5, "time": 1700000000},
        ...
    ]
    """

    latlng_stream = streams.get("latlng", {}).get("data", [])
    altitude_stream = streams.get("altitude", {}).get("data", [])
    time_stream = streams.get("time", {}).get("data", [])

    # Basic validation
    if not latlng_stream:
        raise ValueError("No GPS points found in Strava streams")

    # Strava time stream is seconds since start → convert to absolute timestamps
    # If no time stream exists, we just use None
    if time_stream:
        # Start time = first timestamp in seconds since epoch
        # But Strava does NOT give absolute timestamps in streams
        # → we keep relative seconds and let your analysis handle it
        pass

    points = []

    for i, (lat, lon) in enumerate(latlng_stream):
        ele = altitude_stream[i] if i < len(altitude_stream) else None
        t = time_stream[i] if i < len(time_stream) else None

        points.append({
            "lat": lat,
            "lon": lon,
            "ele": ele,
            "time": t
        })

    return points

from datetime import datetime, timedelta
from xml.etree.ElementTree import Element, SubElement, tostring

def streams_to_gpx(points, start_time_str):
    # Convert Strava ISO timestamp to datetime
    start_dt = datetime.fromisoformat(start_time_str.replace("Z", "+00:00"))

    gpx = Element("gpx", version="1.1", creator="SkiTrace")
    trk = SubElement(gpx, "trk")
    trkseg = SubElement(trk, "trkseg")

    for p in points:
        trkpt = SubElement(trkseg, "trkpt", lat=str(p["lat"]), lon=str(p["lon"]))

        if p["ele"] is not None:
            ele = SubElement(trkpt, "ele")
            ele.text = str(p["ele"])

        if p["time"] is not None:
            # Convert seconds since start → real timestamp
            timestamp = start_dt + timedelta(seconds=p["time"])
            time_el = SubElement(trkpt, "time")
            time_el.text = timestamp.isoformat() + "Z"

    return tostring(gpx, encoding="utf-8", method="xml")
