# RouteAI — Intelligent Route Optimization System

*"Find the Smartest Route, Powered by Your Own Data."*

A complete, self-contained route optimization web app inspired by the usability
of Google Maps — **without using the Google Maps API or any other commercial
mapping/routing API**. Every road, distance, travel time, and traffic figure
comes from your own CSV dataset. The only third-party service used is
**OpenStreetMap tiles via Leaflet.js**, purely for the visual base map (no
routing, geocoding, or directions are requested from it).

---

## What's inside

| Layer | Technology |
|---|---|
| Road network | Custom CSV dataset (`dataset/`) loaded into a NetworkX directed graph |
| Routing algorithms | A* (primary), Dijkstra (fallback), Nearest-Neighbor + 2-opt (multi-stop ordering) |
| Route cost function | Configurable weighted blend of distance, time, traffic, road condition, construction penalty, road-type priority |
| Machine learning | GradientBoostingRegressor (travel-time prediction), RandomForestClassifier (congestion prediction) — trained on your dataset |
| Backend | Flask REST API |
| Frontend | HTML / CSS / vanilla JS + Leaflet.js + OpenStreetMap tiles |

---

## Folder structure

```
RouteAI/
├── app.py                  # Flask app + REST API
├── graph_builder.py         # Loads CSVs, builds the NetworkX road graph
├── route_optimizer.py       # A*, Dijkstra, cost function, TSP stop ordering
├── model_training.py        # Trains the two ML models from the dataset
├── prediction.py            # Loads trained models for inference
├── utils.py                 # Efficiency score, ETA formatting, CSV export
├── requirements.txt
├── dataset/
│   ├── generate_dataset.py  # Generates the demo dataset (run once, or replace with your own data)
│   ├── nodes.csv             # Node_ID, Name, Latitude, Longitude, Type
│   ├── roads.csv              # Road_ID, Start_Node, End_Node, Distance_km, Travel_Time_Min, ...
│   ├── traffic.csv            # Road_ID, Time_Band, Congestion_Multiplier
│   └── road_conditions.csv    # Road_ID, Surface_Quality, Accident_Reports_30d
├── static/
│   ├── css/style.css
│   └── js/app.js
├── templates/
│   └── index.html
└── models/
    ├── travel_time_model.pkl   # created by model_training.py
    └── congestion_model.pkl    # created by model_training.py
```

---

## Setup

```bash
cd RouteAI
python3 -m venv venv && source venv/bin/activate   # optional but recommended
pip install -r requirements.txt
```

### 1. Generate (or bring your own) dataset

A ready-to-use synthetic dataset is already included in `dataset/`. To
regenerate it (or as a template for plugging in your own real-world data with
the same schema):

```bash
cd dataset
python3 generate_dataset.py
cd ..
```

To use **your own** road network, replace the four CSVs in `dataset/` keeping
the same column names described in "Dataset schema" below.

### 2. (Optional) Train the ML models

```bash
python3 model_training.py
```

This produces `models/travel_time_model.pkl` and `models/congestion_model.pkl`.
The app works without this step (it falls back to the static CSV values) —
training just lets `prediction.py` supply ML-predicted travel times /
congestion levels for time-dependent routing.

### 3. Run the app

```bash
python3 app.py
```

Open **http://127.0.0.1:5000** in your browser.

---

## Using the app

1. Pick a **Start** and **Destination** from the dropdowns (drawn from your
   dataset's `nodes.csv`).
2. Optionally add **Stops** — the engine will reorder them for the shortest
   total route unless you turn off "Optimize stop order".
3. Choose a **Route preference**: Fastest, Shortest, or Balanced.
4. Expand **Advanced options** to set a departure time (for time-dependent
   traffic), or to avoid heavy traffic / construction zones.
5. Click **Find Best Route**.

You'll see the route drawn on the map, a summary (distance, time, turns,
ETA, efficiency score), a turn-by-turn breakdown flagging heavy traffic or
construction, up to 3 alternative routes, and buttons to download the route
as CSV or print/export it.

---

## Dataset schema

**`nodes.csv`**

| Column | Description |
|---|---|
| Node_ID | Unique identifier, e.g. `N001` |
| Name | Display name (landmark or junction) |
| Latitude / Longitude | Coordinates |
| Type | `landmark` or `intersection` |

**`roads.csv`** (one row = one directed road segment; two-way streets get two rows)

| Column | Description |
|---|---|
| Road_ID | Unique identifier, e.g. `R0001` |
| Start_Node / End_Node | Node_IDs this segment connects |
| Distance_km | Segment length |
| Travel_Time_Min | Baseline travel time |
| Speed_Limit | km/h |
| Traffic_Level | Low / Moderate / High |
| Road_Type | highway / arterial / local / service |
| Road_Status | Open / Under Construction / Closed |
| Direction | One-Way / Two-Way |
| Priority | Integer, lower = higher priority road |

**`traffic.csv`** — per-road, per-time-band congestion multiplier
(`Road_ID`, `Time_Band` e.g. `06-09`, `Congestion_Multiplier`).

**`road_conditions.csv`** — `Road_ID`, `Surface_Quality` (Good/Fair/Poor),
`Accident_Reports_30d`.

---

## How routing works

1. **Graph construction** (`graph_builder.py`): the CSVs are loaded into a
   directed, weighted `networkx.DiGraph` — nodes carry coordinates, edges
   carry every road attribute.
2. **Cost function** (`route_optimizer.py`): each edge's cost is a weighted
   sum of distance, (congestion-adjusted) travel time, traffic level, road
   surface quality, a construction penalty, and road-type priority. Weights
   are configurable and shift automatically based on the chosen preference
   (Fastest / Shortest / Balanced).
3. **Search**: A* (with a haversine-distance heuristic) finds the lowest-cost
   path; Dijkstra is used as a heuristic-free fallback and for the pairwise
   cost matrix used in stop-ordering. Closed roads are always excluded;
   "avoid traffic" / "avoid construction" exclude those roads too.
4. **Alternative routes**: found by iteratively penalizing the edges of the
   previous best route and re-running A*, so alternatives are genuinely
   different paths, not just re-orderings of the same one.
5. **Multi-stop routing**: stop order is optimized with a Nearest-Neighbor
   construction followed by 2-opt improvement, using true graph route-cost
   (via Dijkstra) as the distance metric between every pair of waypoints —
   then each leg is routed with A*.

---

## REST API

| Method & path | Description |
|---|---|
| `GET /api/health` | Basic health check + node/edge counts |
| `GET /api/locations` | List of all locations for dropdowns |
| `POST /api/route` | Compute best route (+ alternatives). See payload below. |
| `GET /api/route/csv` | Download the most recently computed route as CSV |

**`POST /api/route` payload:**

```json
{
  "start": "N001",
  "destination": "N049",
  "stops": ["N010", "N025"],
  "preference": "fastest",
  "optimize_stops": true,
  "avoid_traffic": false,
  "avoid_construction": false,
  "departure_hour": 9,
  "weights": { "distance": 1.0, "time": 1.0, "traffic": 1.0 },
  "alternatives": true
}
```

---

## Notes on scaling

- The graph and cost function are vectorization-friendly; for road networks
  with tens of thousands of segments, consider precomputing contraction
  hierarchies or switching the pairwise stop-ordering matrix to a
  batched/parallel computation.
- `model_training.py` can be re-run any time your dataset changes — the
  models are pure functions of the CSVs, so there's no external dependency
  to keep in sync.
- All map tiles are fetched from the public OpenStreetMap tile server, which
  is used **only for background cartography** (the visual map image) — no
  routing, geocoding, or place data is requested from it. For fully offline
  use, swap the Leaflet tile URL for a self-hosted tile server.


Author - Shyamsunder Kadam