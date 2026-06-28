# ============================================================
# SAFETY SCORE ENGINE
# Ye file calculate karti hai ki kisi area/route ka
# "Safety Score" kitna hai (0 to 100)
#
# Score depend karta hai:
#   - Crime reports (jitne zyada, utna kam safe)
#   - Streetlights (jitni zyada, utna safe)
#   - Crowd density (jitni zyada, utna safe)
#   - Time of day (raat mein kam safe)
#   - Police station ki distance (jitni kam, utna safe)
#   - Hospital ki distance (jitni kam, utna safe)
#   - User reports (community ke reports)
# ============================================================

import pandas as pd
import numpy as np
import os
from datetime import datetime

DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "safety_data.csv")
USER_REPORTS_PATH = os.path.join(os.path.dirname(__file__), "data", "user_reports.csv")


def load_safety_data():
    """CSV se area-wise safety data load karo"""
    if os.path.exists(DATA_PATH):
        return pd.read_csv(DATA_PATH)
    return pd.DataFrame()


def load_user_reports():
    """User dwara submit kiye gaye safety reports load karo"""
    if os.path.exists(USER_REPORTS_PATH):
        return pd.read_csv(USER_REPORTS_PATH)
    return pd.DataFrame(columns=["latitude", "longitude", "report_type",
                                  "description", "timestamp", "severity"])


def get_time_period():
    """Abhi din hai ya raat - automatically detect karo"""
    hour = datetime.now().hour
    if 6 <= hour < 18:
        return "day"
    return "night"


def haversine_distance(lat1, lon1, lat2, lon2):
    """
    Do GPS coordinates ke beech ki distance (km mein)
    nikalne ka formula - Haversine formula
    """
    R = 6371  # Earth ka radius in km
    lat1, lon1, lat2, lon2 = map(np.radians, [lat1, lon1, lat2, lon2])

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = np.sin(dlat/2)**2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon/2)**2
    c = 2 * np.arcsin(np.sqrt(a))

    return R * c


def calculate_safety_score(latitude, longitude, time_period=None, radius_km=2.0):
    """
    Diye gaye location ke aas paas ka safety score calculate karta hai.

    Returns:
        dict with score (0-100) and breakdown of factors
    """
    if time_period is None:
        time_period = get_time_period()

    df = load_safety_data()

    if df.empty:
        return {
            "safety_score": 50,
            "level": "Unknown",
            "factors": {},
            "message": "Data available nahi hai is area ke liye"
        }

    # Sirf nearby areas ka data lo (radius_km ke andar)
    df["distance"] = df.apply(
        lambda row: haversine_distance(latitude, longitude,
                                        row["latitude"], row["longitude"]),
        axis=1
    )

    nearby = df[df["distance"] <= radius_km]

    # Agar nearby data nahi mila, toh sabse paas wala point lo
    if nearby.empty:
        nearby = df.nsmallest(3, "distance")

    # Time period ke hisaab se filter karo
    time_data = nearby[nearby["time_period"] == time_period]
    if time_data.empty:
        time_data = nearby

    # ---------- Factor-wise scores nikalo (har factor 0-100) ----------

    # 1. Crime score - kam crime = zyada score
    avg_crime = time_data["crime_reports"].mean()
    crime_score = max(0, 100 - (avg_crime * 10))  # har crime report -10 points

    # 2. Streetlight score - zyada lights = zyada score
    avg_lights = time_data["streetlights"].mean()
    light_score = min(100, avg_lights * 10)  # 10 lights = 100 score

    # 3. Crowd score - zyada crowd = zyada safe (din mein especially)
    avg_crowd = time_data["crowd_density"].mean()
    crowd_score = min(100, avg_crowd * 10)

    # 4. Police proximity score - paas mein police = zyada safe
    avg_police_dist = time_data["police_distance_km"].mean()
    police_score = max(0, 100 - (avg_police_dist * 20))  # har km -20 points

    # 5. Hospital proximity score
    avg_hospital_dist = time_data["hospital_distance_km"].mean()
    hospital_score = max(0, 100 - (avg_hospital_dist * 15))

    # 6. User reports score - community reports check karo
    user_reports = load_user_reports()
    user_penalty = 0
    nearby_reports = 0

    if not user_reports.empty:
        user_reports["distance"] = user_reports.apply(
            lambda row: haversine_distance(latitude, longitude,
                                            row["latitude"], row["longitude"]),
            axis=1
        )
        nearby_user_reports = user_reports[user_reports["distance"] <= radius_km]
        nearby_reports = len(nearby_user_reports)

        # Har high-severity report se penalty
        for _, report in nearby_user_reports.iterrows():
            severity = report.get("severity", 5)
            user_penalty += severity * 2

    user_report_score = max(0, 100 - user_penalty)

    # ---------- Weighted final score ----------
    # Time of day ke hisaab se weights adjust karo
    if time_period == "night":
        weights = {
            "crime": 0.30,
            "light": 0.25,
            "crowd": 0.10,
            "police": 0.15,
            "hospital": 0.05,
            "user_reports": 0.15
        }
    else:
        weights = {
            "crime": 0.25,
            "light": 0.10,
            "crowd": 0.20,
            "police": 0.15,
            "hospital": 0.10,
            "user_reports": 0.20
        }

    final_score = (
        crime_score * weights["crime"] +
        light_score * weights["light"] +
        crowd_score * weights["crowd"] +
        police_score * weights["police"] +
        hospital_score * weights["hospital"] +
        user_report_score * weights["user_reports"]
    )

    final_score = round(final_score, 1)

    # Score ko level mein convert karo
    if final_score >= 75:
        level = "Safe"
    elif final_score >= 50:
        level = "Moderate"
    elif final_score >= 25:
        level = "Risky"
    else:
        level = "Unsafe"

    return {
        "safety_score": final_score,
        "level": level,
        "time_period": time_period,
        "factors": {
            "crime_score": round(crime_score, 1),
            "streetlight_score": round(light_score, 1),
            "crowd_score": round(crowd_score, 1),
            "police_proximity_score": round(police_score, 1),
            "hospital_proximity_score": round(hospital_score, 1),
            "community_reports_score": round(user_report_score, 1)
        },
        "nearby_reports_count": int(nearby_reports),
        "data_points_used": len(time_data)
    }


def calculate_route_safety(waypoints, time_period=None):
    """
    Pure route ke liye safety score nikalo.
    waypoints = list of (lat, lon) tuples jo route ke points hain

    Returns overall route score + per-segment scores
    """
    if not waypoints:
        return {"error": "No waypoints provided"}

    segment_scores = []

    for lat, lon in waypoints:
        result = calculate_safety_score(lat, lon, time_period)
        segment_scores.append({
            "latitude": lat,
            "longitude": lon,
            "score": result["safety_score"],
            "level": result["level"]
        })

    # Overall route score = average, but lowest point ka bhi weight do
    scores = [s["score"] for s in segment_scores]
    avg_score = sum(scores) / len(scores)
    min_score = min(scores)

    # Final score: 70% average + 30% worst point
    # (kyunki ek bhi unsafe stretch poori journey ko risky bana sakta hai)
    overall_score = round((avg_score * 0.7) + (min_score * 0.3), 1)

    if overall_score >= 75:
        level = "Safe"
    elif overall_score >= 50:
        level = "Moderate"
    elif overall_score >= 25:
        level = "Risky"
    else:
        level = "Unsafe"

    # Sabse unsafe segment dhundo - ye user ko warn karne ke liye
    most_risky = min(segment_scores, key=lambda x: x["score"])

    return {
        "overall_score": overall_score,
        "level": level,
        "segments": segment_scores,
        "most_risky_point": most_risky,
        "average_score": round(avg_score, 1),
        "minimum_score": round(min_score, 1)
    }


def compare_routes(routes, time_period=None):
    """
    Multiple routes compare karo aur safest wala suggest karo.
    routes = dict like {"route_1": [(lat,lon), ...], "route_2": [...]}

    Returns ranked list - safest route first
    """
    results = {}

    for route_name, waypoints in routes.items():
        results[route_name] = calculate_route_safety(waypoints, time_period)

    # Safety score ke hisaab se sort karo (highest first)
    ranked = sorted(results.items(),
                     key=lambda x: x[1].get("overall_score", 0),
                     reverse=True)

    return {
        "recommended_route": ranked[0][0],
        "all_routes": dict(ranked)
    }


if __name__ == "__main__":
    # ---------- Quick test ----------
    print("=" * 50)
    print("  Safety Score Engine - Test")
    print("=" * 50)

    # Connaught Place ka score nikalo (din mein)
    result = calculate_safety_score(28.6139, 77.2090, time_period="day")
    print("\nConnaught Place (Day):")
    print(f"  Safety Score: {result['safety_score']}/100")
    print(f"  Level: {result['level']}")
    print(f"  Factors: {result['factors']}")

    # Raat mein
    result_night = calculate_safety_score(28.6139, 77.2090, time_period="night")
    print("\nConnaught Place (Night):")
    print(f"  Safety Score: {result_night['safety_score']}/100")
    print(f"  Level: {result_night['level']}")

    # Route comparison test
    print("\n" + "=" * 50)
    print("  Route Comparison Test")
    print("=" * 50)

    route_a = [(28.6139, 77.2090), (28.6304, 77.2177), (28.6700, 77.2300)]
    route_b = [(28.6139, 77.2090), (28.5800, 77.1900), (28.5921, 77.0460)]

    comparison = compare_routes({"route_a": route_a, "route_b": route_b}, "night")
    print(f"\nRecommended route: {comparison['recommended_route']}")
    for name, data in comparison["all_routes"].items():
        print(f"  {name}: {data['overall_score']}/100 ({data['level']})")
