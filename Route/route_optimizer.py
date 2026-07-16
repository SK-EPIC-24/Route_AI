"""
route_optimizer.py
-------------------
Core routing engine for RouteAI. Implements everything using graph
algorithms over the custom dataset -- NO external routing API is called.

Provided:
    - Configurable weighted route-cost function
    - A* search (primary) with haversine heuristic
    - Dijkstra (secondary / fallback, e.g. when heuristic should be ignored)
    - Route constraints: avoid closed roads, avoid construction, avoid heavy traffic
    - Multi-stop sequencing via Nearest-Neighbor + 2-opt heuristic (TSP-style)
    - Alternative route generation (edge-penalized re-search)
"""

import heapq
import itertools
from dataclasses import dataclass, field
from typing import List, Dict, Optional

from graph_builder import RoadNetwork, _time_band_for_hour


# ---------------------------------------------------------------------------
# Cost function weights (configurable). These combine several dataset
# attributes into a single edge "cost" used by the search algorithms.
# ---------------------------------------------------------------------------
DEFAULT_WEIGHTS = {
    "distance": 1.0,
    "time": 1.0,
    "traffic": 1.0,
    "road_condition": 0.5,
    "construction_penalty": 1.0,
    "road_type_priority": 0.3,
}

TRAFFIC_LEVEL_SCORE = {"Low": 0.0, "Moderate": 1.0, "High": 2.5}
SURFACE_SCORE = {"Good": 0.0, "Fair": 0.5, "Poor": 1.5}
ROAD_STATUS_PENALTY = {"Open": 0.0, "Under Construction": 5.0, "Closed": float("inf")}


@dataclass
class RouteOptions:
    preference: str = "fastest"          # fastest | shortest | balanced
    avoid_traffic: bool = False
    avoid_construction: bool = False
    departure_hour: Optional[int] = None  # 0-23, for time-dependent congestion
    weights: Dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    penalized_edges: Dict[tuple, float] = field(default_factory=dict)  # for alt-route search


class RouteOptimizer:
    def __init__(self, network: RoadNetwork):
        self.net = network
        self.graph = network.graph

    # ------------------------------------------------------------------
    def edge_cost(self, u, v, data, opts: RouteOptions) -> float:
        """Weighted route-cost function combining distance, time, traffic,
        road condition, construction penalty and road-type priority."""
        status_penalty = ROAD_STATUS_PENALTY.get(data["road_status"], 0.0)
        if status_penalty == float("inf"):
            return float("inf")
        if opts.avoid_construction and data["road_status"] == "Under Construction":
            return float("inf")

        traffic_score = TRAFFIC_LEVEL_SCORE.get(data["traffic_level"], 1.0)
        if opts.avoid_traffic and data["traffic_level"] == "High":
            return float("inf")

        # Time-dependent congestion multiplier from traffic.csv, if a
        # departure hour was supplied.
        congestion_mult = 1.0
        if opts.departure_hour is not None:
            congestion_mult = self.net.congestion_multiplier(data["road_id"], opts.departure_hour)

        surface_score = SURFACE_SCORE.get(data.get("surface_quality", "Fair"), 0.5)

        w = opts.weights
        base_time = data["travel_time_min"] * congestion_mult

        # Preference shifts the relative weight of distance vs. time
        if opts.preference == "shortest":
            dist_w, time_w = w["distance"] * 2.0, w["time"] * 0.3
        elif opts.preference == "fastest":
            dist_w, time_w = w["distance"] * 0.3, w["time"] * 2.0
        else:  # balanced
            dist_w, time_w = w["distance"], w["time"]

        cost = (
            dist_w * data["distance_km"] +
            time_w * base_time +
            w["traffic"] * traffic_score +
            w["road_condition"] * surface_score +
            w["construction_penalty"] * status_penalty +
            w["road_type_priority"] * data["priority"]
        )

        # Penalty applied for alternative-route generation (soft-avoid
        # edges already used in a previously found route)
        cost += opts.penalized_edges.get((u, v), 0.0)

        return cost

    # ------------------------------------------------------------------
    def _heuristic(self, n1, n2):
        lat1, lon1 = self.net.coords(n1)
        lat2, lon2 = self.net.coords(n2)
        # Heuristic in km, scaled down since cost mixes several units --
        # kept admissible-ish by using a small scale factor.
        return RoadNetwork.haversine_km(lat1, lon1, lat2, lon2) * 0.5

    # ------------------------------------------------------------------
    def a_star(self, source, target, opts: RouteOptions):
        """A* search using the weighted edge_cost and a haversine heuristic."""
        if source not in self.graph or target not in self.graph:
            return None

        open_set = [(0, source)]
        g_score = {source: 0.0}
        came_from = {}
        visited = set()

        while open_set:
            _, current = heapq.heappop(open_set)
            if current in visited:
                continue
            visited.add(current)

            if current == target:
                return self._reconstruct(came_from, current, g_score[current])

            for neighbor in self.graph.successors(current):
                data = self.graph[current][neighbor]
                cost = self.edge_cost(current, neighbor, data, opts)
                if cost == float("inf"):
                    continue
                tentative = g_score[current] + cost
                if tentative < g_score.get(neighbor, float("inf")):
                    g_score[neighbor] = tentative
                    came_from[neighbor] = current
                    priority = tentative + self._heuristic(neighbor, target)
                    heapq.heappush(open_set, (priority, neighbor))

        return None  # no path found

    # ------------------------------------------------------------------
    def dijkstra(self, source, target, opts: RouteOptions):
        """Plain Dijkstra (no heuristic) -- useful as a fallback / cross-check."""
        if source not in self.graph or target not in self.graph:
            return None

        dist = {source: 0.0}
        came_from = {}
        pq = [(0.0, source)]
        visited = set()

        while pq:
            d, current = heapq.heappop(pq)
            if current in visited:
                continue
            visited.add(current)
            if current == target:
                return self._reconstruct(came_from, current, dist[current])

            for neighbor in self.graph.successors(current):
                data = self.graph[current][neighbor]
                cost = self.edge_cost(current, neighbor, data, opts)
                if cost == float("inf"):
                    continue
                nd = d + cost
                if nd < dist.get(neighbor, float("inf")):
                    dist[neighbor] = nd
                    came_from[neighbor] = current
                    heapq.heappush(pq, (nd, neighbor))

        return None

    # ------------------------------------------------------------------
    def _reconstruct(self, came_from, target, total_cost):
        path = [target]
        while path[-1] in came_from:
            path.append(came_from[path[-1]])
        path.reverse()

        segments = []
        total_distance = 0.0
        total_time = 0.0
        for u, v in zip(path[:-1], path[1:]):
            data = self.graph[u][v]
            segments.append({
                "from": u, "to": v,
                "from_name": self.graph.nodes[u]["name"],
                "to_name": self.graph.nodes[v]["name"],
                "road_id": data["road_id"],
                "distance_km": data["distance_km"],
                "travel_time_min": data["travel_time_min"],
                "road_type": data["road_type"],
                "traffic_level": data["traffic_level"],
                "road_status": data["road_status"],
            })
            total_distance += data["distance_km"]
            total_time += data["travel_time_min"]

        return {
            "path": path,
            "segments": segments,
            "total_distance_km": round(total_distance, 2),
            "total_time_min": round(total_time, 2),
            "num_turns": max(0, len(segments) - 1),
            "route_cost": round(total_cost, 3),
        }

    # ------------------------------------------------------------------
    def alternative_routes(self, source, target, opts: RouteOptions, count: int = 3):
        """Generate up to `count` distinct alternative routes by iteratively
        penalizing edges used in the previous best route and re-searching."""
        routes = []
        seen_paths = set()
        working_opts = RouteOptions(**{**opts.__dict__, "penalized_edges": dict(opts.penalized_edges)})

        for _ in range(count):
            result = self.a_star(source, target, working_opts)
            if not result:
                break
            key = tuple(result["path"])
            if key in seen_paths:
                break
            seen_paths.add(key)
            routes.append(result)
            # Penalize the edges of this route so the next search finds a
            # meaningfully different alternative.
            for u, v in zip(result["path"][:-1], result["path"][1:]):
                working_opts.penalized_edges[(u, v)] = working_opts.penalized_edges.get((u, v), 0.0) + 50.0

        return routes

    # ------------------------------------------------------------------
    def optimize_stop_order(self, source, stops: List[str], target, opts: RouteOptions):
        """Determine the most efficient order to visit intermediate stops
        (TSP-style: Nearest-Neighbor construction + 2-opt improvement),
        using true graph route-cost (via Dijkstra) as the distance metric
        between each pair of points."""
        if not stops:
            return [source, target]

        points = [source] + stops + [target]
        n = len(points)

        # Pairwise route cost matrix (using Dijkstra shortest path cost)
        pair_cost = {}
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                res = self.dijkstra(points[i], points[j], opts)
                pair_cost[(i, j)] = res["route_cost"] if res else float("inf")

        # Nearest-neighbor construction, start fixed at index 0 (source),
        # end fixed at index n-1 (target); only reorder the stop indices.
        stop_indices = list(range(1, n - 1))
        order = [0]
        remaining = set(stop_indices)
        current = 0
        while remaining:
            nxt = min(remaining, key=lambda j: pair_cost.get((current, j), float("inf")))
            order.append(nxt)
            remaining.remove(nxt)
            current = nxt
        order.append(n - 1)

        # 2-opt improvement on the stop segment (keep endpoints fixed)
        def total_cost(seq):
            return sum(pair_cost.get((seq[i], seq[i + 1]), float("inf")) for i in range(len(seq) - 1))

        improved = True
        best = order
        while improved:
            improved = False
            for i in range(1, len(best) - 2):
                for j in range(i + 1, len(best) - 1):
                    candidate = best[:i] + best[i:j + 1][::-1] + best[j + 1:]
                    if total_cost(candidate) < total_cost(best):
                        best = candidate
                        improved = True

        return [points[i] for i in best]

    # ------------------------------------------------------------------
    def multi_stop_route(self, source, stops: List[str], target, opts: RouteOptions,
                          optimize_order: bool = True):
        """Full multi-stop routing: optionally reorders stops for minimum
        total cost, then chains A* routes between consecutive waypoints."""
        if optimize_order and stops:
            ordered_points = self.optimize_stop_order(source, stops, target, opts)
        else:
            ordered_points = [source] + stops + [target]

        full_segments = []
        full_path = [ordered_points[0]]
        total_distance = 0.0
        total_time = 0.0
        total_cost = 0.0
        leg_summaries = []

        for u, v in zip(ordered_points[:-1], ordered_points[1:]):
            leg = self.a_star(u, v, opts)
            if not leg:
                return None
            full_segments.extend(leg["segments"])
            full_path.extend(leg["path"][1:])
            total_distance += leg["total_distance_km"]
            total_time += leg["total_time_min"]
            total_cost += leg["route_cost"]
            leg_summaries.append({
                "from": u, "to": v,
                "from_name": self.graph.nodes[u]["name"],
                "to_name": self.graph.nodes[v]["name"],
                "distance_km": leg["total_distance_km"],
                "time_min": leg["total_time_min"],
            })

        return {
            "waypoint_order": ordered_points,
            "waypoint_names": [self.graph.nodes[p]["name"] for p in ordered_points],
            "path": full_path,
            "segments": full_segments,
            "leg_summaries": leg_summaries,
            "total_distance_km": round(total_distance, 2),
            "total_time_min": round(total_time, 2),
            "num_turns": max(0, len(full_segments) - 1),
            "route_cost": round(total_cost, 3),
        }
