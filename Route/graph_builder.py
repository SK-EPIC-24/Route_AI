"""
graph_builder.py
-----------------
Builds a directed, weighted road-network graph (NetworkX DiGraph) entirely
from the custom CSV dataset (dataset/nodes.csv, roads.csv, traffic.csv,
road_conditions.csv). No external mapping API is used anywhere in this
module.

The graph edges carry every attribute needed by route_optimizer.py to
compute a weighted, configurable "route cost" (distance, time, traffic,
road condition, construction penalty, road type priority).
"""

import os
import math
import pandas as pd
import networkx as nx

DATASET_DIR = os.path.join(os.path.dirname(__file__), "dataset")

TIME_BANDS = ["00-06", "06-09", "09-12", "12-16", "16-19", "19-22", "22-24"]


def _time_band_for_hour(hour: int) -> str:
    """Map a 24h clock hour to one of the dataset's time bands."""
    for band in TIME_BANDS:
        start, end = band.split("-")
        start, end = int(start), int(end)
        if start <= hour < end or (end == 24 and hour == 23):
            return band
    return "12-16"


class RoadNetwork:
    """Loads the CSV dataset and exposes a NetworkX DiGraph plus lookup
    helpers (locations list, name -> node id, haversine heuristic, etc.)."""

    def __init__(self, dataset_dir: str = DATASET_DIR):
        self.dataset_dir = dataset_dir
        self.nodes_df = pd.read_csv(os.path.join(dataset_dir, "nodes.csv"))
        self.roads_df = pd.read_csv(os.path.join(dataset_dir, "roads.csv"))
        self.traffic_df = pd.read_csv(os.path.join(dataset_dir, "traffic.csv"))
        self.conditions_df = pd.read_csv(os.path.join(dataset_dir, "road_conditions.csv"))

        self.graph = nx.DiGraph()
        self._build()

    # ------------------------------------------------------------------
    def _build(self):
        # Add nodes with coordinates
        for _, row in self.nodes_df.iterrows():
            self.graph.add_node(
                row["Node_ID"],
                name=row["Name"],
                lat=float(row["Latitude"]),
                lon=float(row["Longitude"]),
                type=row["Type"],
            )

        # Merge road_conditions into roads for convenience
        roads = self.roads_df.merge(self.conditions_df, on="Road_ID", how="left")

        for _, row in roads.iterrows():
            if row["Start_Node"] not in self.graph or row["End_Node"] not in self.graph:
                continue
            self.graph.add_edge(
                row["Start_Node"], row["End_Node"],
                road_id=row["Road_ID"],
                distance_km=float(row["Distance_km"]),
                travel_time_min=float(row["Travel_Time_Min"]),
                speed_limit=float(row["Speed_Limit"]),
                traffic_level=row["Traffic_Level"],
                road_type=row["Road_Type"],
                road_status=row["Road_Status"],
                direction=row["Direction"],
                priority=int(row["Priority"]),
                surface_quality=row.get("Surface_Quality", "Fair"),
                accident_reports=int(row.get("Accident_Reports_30d", 0) or 0),
            )

    # ------------------------------------------------------------------
    def congestion_multiplier(self, road_id: str, hour: int) -> float:
        band = _time_band_for_hour(hour)
        match = self.traffic_df[(self.traffic_df["Road_ID"] == road_id) &
                                 (self.traffic_df["Time_Band"] == band)]
        if len(match):
            return float(match.iloc[0]["Congestion_Multiplier"])
        return 1.0

    # ------------------------------------------------------------------
    def locations(self):
        """Return a simple list of {id, name, lat, lon, type} for the UI dropdowns."""
        return [
            {"id": nid, "name": data["name"], "lat": data["lat"],
             "lon": data["lon"], "type": data["type"]}
            for nid, data in self.graph.nodes(data=True)
        ]

    def node_by_name(self, name: str):
        for nid, data in self.graph.nodes(data=True):
            if data["name"].lower() == name.lower():
                return nid
        return None

    def coords(self, node_id: str):
        d = self.graph.nodes[node_id]
        return d["lat"], d["lon"]

    @staticmethod
    def haversine_km(lat1, lon1, lat2, lon2):
        R = 6371.0
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlmb = math.radians(lon2 - lon1)
        a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
        return 2 * R * math.asin(math.sqrt(a))


if __name__ == "__main__":
    net = RoadNetwork()
    print(f"Graph loaded: {net.graph.number_of_nodes()} nodes, {net.graph.number_of_edges()} edges")
