"""
utils.py
--------
Small shared helpers: route scoring, ETA formatting, CSV export.
"""

import io
import csv
from datetime import datetime, timedelta


def route_efficiency_score(result: dict, network_avg_speed_kmh: float = 45.0) -> float:
    """A 0-100 'efficiency score': how close the route's average speed is to
    an ideal free-flow speed, penalized slightly by number of turns."""
    if result["total_time_min"] <= 0:
        return 100.0
    avg_speed = result["total_distance_km"] / (result["total_time_min"] / 60.0)
    speed_ratio = min(avg_speed / network_avg_speed_kmh, 1.2)
    turn_penalty = min(result["num_turns"] * 0.5, 15)
    score = max(0.0, min(100.0, speed_ratio * 100 - turn_penalty))
    return round(score, 1)


def format_eta(total_time_min: float, departure_hour: int = None) -> str:
    now = datetime.now()
    if departure_hour is not None:
        now = now.replace(hour=departure_hour % 24, minute=0, second=0, microsecond=0)
    eta = now + timedelta(minutes=total_time_min)
    return eta.strftime("%I:%M %p")


def route_to_csv(result: dict) -> str:
    """Serialize a route result's segments to a CSV string for download."""
    output = io.StringIO()
    fieldnames = ["from_name", "to_name", "road_id", "distance_km",
                  "travel_time_min", "road_type", "traffic_level", "road_status"]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for seg in result.get("segments", []):
        writer.writerow({k: seg.get(k, "") for k in fieldnames})
    return output.getvalue()
