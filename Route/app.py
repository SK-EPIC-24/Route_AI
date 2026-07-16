"""
app.py
------
RouteAI backend -- Flask application exposing a small REST API used by the
frontend (templates/index.html + static/js/app.js). Everything is powered
by the custom dataset + graph algorithms in graph_builder.py /
route_optimizer.py. No third-party mapping/routing API is called.

Endpoints:
    GET  /                          -> serves the SPA
    GET  /api/locations             -> list of nodes/landmarks for dropdowns
    POST /api/route                 -> compute best route (+ alternatives)
    POST /api/route/csv              -> download the last computed route as CSV
    GET  /api/health                -> simple health check
"""

from flask import Flask, render_template, request, jsonify, Response
from graph_builder import RoadNetwork, _time_band_for_hour
from route_optimizer import RouteOptimizer, RouteOptions
from utils import route_efficiency_score, format_eta, route_to_csv

app = Flask(__name__)

network = RoadNetwork()
optimizer = RouteOptimizer(network)

_last_route_cache = {}


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "nodes": network.graph.number_of_nodes(),
        "edges": network.graph.number_of_edges(),
    })


@app.route("/api/locations")
def locations():
    return jsonify(network.locations())


@app.route("/api/route", methods=["POST"])
def compute_route():
    payload = request.get_json(force=True) or {}

    source = payload.get("start")
    target = payload.get("destination")
    stops = payload.get("stops", []) or []
    preference = payload.get("preference", "fastest")
    optimize_stops = payload.get("optimize_stops", True)
    avoid_traffic = payload.get("avoid_traffic", False)
    avoid_construction = payload.get("avoid_construction", False)
    departure_hour = payload.get("departure_hour")
    weights = payload.get("weights")
    want_alternatives = payload.get("alternatives", True)

    if not source or not target:
        return jsonify({"error": "start and destination are required"}), 400
    if source not in network.graph or target not in network.graph:
        return jsonify({"error": "Unknown start or destination node id"}), 400
    for s in stops:
        if s not in network.graph:
            return jsonify({"error": f"Unknown stop node id: {s}"}), 400

    opts = RouteOptions(
        preference=preference,
        avoid_traffic=avoid_traffic,
        avoid_construction=avoid_construction,
        departure_hour=departure_hour,
    )
    if weights:
        opts.weights.update(weights)

    if stops:
        result = optimizer.multi_stop_route(source, stops, target, opts, optimize_order=optimize_stops)
        if not result:
            return jsonify({"error": "No feasible route found for the given stops/constraints"}), 404
        alt_routes = []  # alternatives are less meaningful for multi-stop; skip by default
    else:
        result = optimizer.a_star(source, target, opts)
        if not result:
            return jsonify({"error": "No feasible route found between start and destination"}), 404
        alt_routes = optimizer.alternative_routes(source, target, opts, count=3) if want_alternatives else [result]

    result["efficiency_score"] = route_efficiency_score(result)
    result["eta"] = format_eta(result["total_time_min"], departure_hour)

    response = {
        "best_route": result,
        "alternatives": [
            {
                "path": r["path"],
                "total_distance_km": r["total_distance_km"],
                "total_time_min": r["total_time_min"],
                "num_turns": r["num_turns"],
                "route_cost": r["route_cost"],
                "efficiency_score": route_efficiency_score(r),
            }
            for r in alt_routes
        ],
        "node_coords": {
            nid: {"lat": network.graph.nodes[nid]["lat"], "lon": network.graph.nodes[nid]["lon"],
                  "name": network.graph.nodes[nid]["name"]}
            for nid in set(result["path"])
        },
    }

    _last_route_cache["result"] = result
    return jsonify(response)


@app.route("/api/route/csv", methods=["GET"])
def download_csv():
    result = _last_route_cache.get("result")
    if not result:
        return jsonify({"error": "No route computed yet"}), 404
    csv_text = route_to_csv(result)
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=route.csv"},
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)
