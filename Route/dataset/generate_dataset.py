"""
generate_dataset.py
--------------------
Generates a synthetic but realistic city road-network dataset for RouteAI.

Produces:
    dataset/nodes.csv          -> intersections / locations (Node_ID, Name, Latitude, Longitude, Type)
    dataset/roads.csv          -> road segments (edges) connecting nodes
    dataset/traffic.csv        -> time-of-day traffic multipliers per road
    dataset/road_conditions.csv-> road surface / closure / construction status

This script is meant to be run once to seed the demo dataset. In production,
you would replace these CSVs (or the DB tables they represent) with your own
real-world survey / GIS data using the same schema.
"""

import csv
import random
import math

random.seed(42)

# ---------------------------------------------------------------------------
# 1. Build a grid-like city with a few named landmarks, roughly centered on
#    a real city (Mumbai) so the map looks sensible, but this is entirely
#    synthetic data -- not sourced from any mapping API.
# ---------------------------------------------------------------------------

BASE_LAT = 19.0760
BASE_LON = 72.8777

GRID_ROWS = 7
GRID_COLS = 7
LAT_STEP = 0.010   # ~1.1 km
LON_STEP = 0.012   # ~1.1 km at this latitude

LANDMARK_NAMES = [
    "Central Station", "City Mall", "Riverside Park", "Tech Park",
    "Old Town Square", "Harbor Gate", "University Campus", "Airport Junction",
    "Sports Complex", "Hospital Junction", "Industrial Area", "Lakeview",
    "North Terminal", "South Market", "East Bridge", "West Gardens",
    "Convention Center", "Museum District", "Financial Square", "Hilltop"
]

nodes = []
node_id = 1
grid_index = {}

for r in range(GRID_ROWS):
    for c in range(GRID_COLS):
        lat = round(BASE_LAT + r * LAT_STEP + random.uniform(-0.0008, 0.0008), 6)
        lon = round(BASE_LON + c * LON_STEP + random.uniform(-0.0008, 0.0008), 6)
        nid = f"N{node_id:03d}"
        name = f"Junction {r}-{c}"
        node_type = "intersection"
        # Sprinkle in named landmarks at some nodes
        if random.random() < 0.35 and LANDMARK_NAMES:
            name = LANDMARK_NAMES.pop(random.randrange(len(LANDMARK_NAMES)))
            node_type = "landmark"
        nodes.append({
            "Node_ID": nid, "Name": name, "Latitude": lat, "Longitude": lon,
            "Type": node_type
        })
        grid_index[(r, c)] = nid
        node_id += 1

with open("nodes.csv", "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=["Node_ID", "Name", "Latitude", "Longitude", "Type"])
    writer.writeheader()
    writer.writerows(nodes)

node_lookup = {n["Node_ID"]: n for n in nodes}


def haversine_km(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


# ---------------------------------------------------------------------------
# 2. Build road segments: grid edges (horizontal + vertical) plus some
#    diagonal shortcuts and ring roads for realism / alternate routes.
# ---------------------------------------------------------------------------

ROAD_TYPES = ["highway", "arterial", "local", "service"]
road_type_speed = {"highway": 80, "arterial": 60, "local": 40, "service": 25}

roads = []
road_id = 1


def add_road(n1, n2, road_type=None, one_way=False, priority=None):
    global road_id
    a, b = node_lookup[n1], node_lookup[n2]
    dist = round(haversine_km(a["Latitude"], a["Longitude"], b["Latitude"], b["Longitude"]), 3)
    rtype = road_type or random.choice(ROAD_TYPES)
    speed = road_type_speed[rtype] + random.randint(-5, 5)
    speed = max(15, speed)
    travel_time = round((dist / speed) * 60, 2)  # minutes
    traffic = random.choice(["Low", "Moderate", "High"])
    status = random.choices(["Open", "Under Construction", "Closed"], weights=[0.85, 0.10, 0.05])[0]
    direction = "One-Way" if one_way else "Two-Way"
    prio = priority if priority is not None else {"highway": 1, "arterial": 2, "local": 3, "service": 4}[rtype]

    roads.append({
        "Road_ID": f"R{road_id:04d}",
        "Start_Node": n1,
        "End_Node": n2,
        "Distance_km": dist,
        "Travel_Time_Min": travel_time,
        "Speed_Limit": speed,
        "Traffic_Level": traffic,
        "Road_Type": rtype,
        "Road_Status": status,
        "Direction": direction,
        "Priority": prio,
    })
    road_id += 1
    if not one_way:
        # add reverse direction as a mirrored record (two-way street = two directed edges)
        roads.append({
            "Road_ID": f"R{road_id:04d}",
            "Start_Node": n2,
            "End_Node": n1,
            "Distance_km": dist,
            "Travel_Time_Min": travel_time,
            "Speed_Limit": speed,
            "Traffic_Level": traffic,
            "Road_Type": rtype,
            "Road_Status": status,
            "Direction": direction,
            "Priority": prio,
        })
        road_id += 1


# Horizontal + vertical grid roads
for r in range(GRID_ROWS):
    for c in range(GRID_COLS):
        cur = grid_index[(r, c)]
        if c + 1 < GRID_COLS:
            right = grid_index[(r, c + 1)]
            rtype = "highway" if r % 3 == 0 else random.choice(["arterial", "local"])
            add_road(cur, right, road_type=rtype)
        if r + 1 < GRID_ROWS:
            down = grid_index[(r + 1, c)]
            rtype = "highway" if c % 3 == 0 else random.choice(["arterial", "local"])
            add_road(cur, down, road_type=rtype)

# A handful of diagonal shortcuts / service roads for alternate route variety
for _ in range(14):
    r, c = random.randrange(GRID_ROWS - 1), random.randrange(GRID_COLS - 1)
    n1 = grid_index[(r, c)]
    n2 = grid_index[(r + 1, c + 1)]
    add_road(n1, n2, road_type="service", one_way=random.random() < 0.3)

with open("roads.csv", "w", newline="") as f:
    fieldnames = ["Road_ID", "Start_Node", "End_Node", "Distance_km", "Travel_Time_Min",
                  "Speed_Limit", "Traffic_Level", "Road_Type", "Road_Status", "Direction", "Priority"]
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(roads)

# ---------------------------------------------------------------------------
# 3. Time-of-day traffic multiplier table (used for time-dependent routing)
# ---------------------------------------------------------------------------
time_bands = ["00-06", "06-09", "09-12", "12-16", "16-19", "19-22", "22-24"]
band_multiplier_base = {"00-06": 0.8, "06-09": 1.6, "09-12": 1.1, "12-16": 1.0,
                         "16-19": 1.7, "19-22": 1.2, "22-24": 0.9}

with open("traffic.csv", "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=["Road_ID", "Time_Band", "Congestion_Multiplier"])
    writer.writeheader()
    for road in roads:
        for band in time_bands:
            mult = round(band_multiplier_base[band] * random.uniform(0.9, 1.15), 2)
            writer.writerow({"Road_ID": road["Road_ID"], "Time_Band": band, "Congestion_Multiplier": mult})

# ---------------------------------------------------------------------------
# 4. Road conditions table (surface quality, incidents)
# ---------------------------------------------------------------------------
with open("road_conditions.csv", "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=["Road_ID", "Surface_Quality", "Accident_Reports_30d"])
    writer.writeheader()
    for road in roads:
        quality = random.choices(["Good", "Fair", "Poor"], weights=[0.6, 0.3, 0.1])[0]
        accidents = 0 if quality == "Good" else random.randint(0, 3)
        writer.writerow({"Road_ID": road["Road_ID"], "Surface_Quality": quality,
                          "Accident_Reports_30d": accidents})

print(f"Generated {len(nodes)} nodes and {len(roads)} directed road segments.")
