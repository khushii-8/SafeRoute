# ============================================================
# SAFEROUTE - Flask Backend
#
# Run karo:  python3 app.py
# Browser:   http://127.0.0.1:5000
#
# APIs:
#   POST /api/safety-score      - Ek location ka safety score
#   POST /api/route-safety      - Route ka safety score
#   POST /api/compare-routes    - Multiple routes compare karo
#   POST /api/sos               - SOS alert bhejo
#   POST /api/report             - Community safety report submit karo
#   GET  /api/reports            - Saare reports dekho
#   POST /api/emergency-contacts - Emergency contacts save karo
#   GET  /api/emergency-contacts/<user_id> - Contacts get karo
# ============================================================

from flask import Flask, render_template, request, jsonify
import pandas as pd
import os
import json
from datetime import datetime
import safety_engine as engine

app = Flask(__name__)

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
USER_REPORTS_PATH = os.path.join(DATA_DIR, "user_reports.csv")
SOS_LOG_PATH = os.path.join(DATA_DIR, "sos_alerts.csv")
CONTACTS_PATH = os.path.join(DATA_DIR, "emergency_contacts.json")

os.makedirs(DATA_DIR, exist_ok=True)


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def init_csv(path, columns):
    """Agar CSV file exist nahi karti toh banao with headers"""
    if not os.path.exists(path):
        pd.DataFrame(columns=columns).to_csv(path, index=False)


def load_contacts():
    if os.path.exists(CONTACTS_PATH):
        with open(CONTACTS_PATH, "r") as f:
            return json.load(f)
    return {}


def save_contacts(contacts):
    with open(CONTACTS_PATH, "w") as f:
        json.dump(contacts, f, indent=2)


# Initialize data files
init_csv(USER_REPORTS_PATH,
         ["latitude", "longitude", "report_type", "description",
          "timestamp", "severity"])

init_csv(SOS_LOG_PATH,
         ["user_id", "latitude", "longitude", "timestamp", "status"])


# ============================================================
# PAGE ROUTES
# ============================================================

@app.route("/")
def index():
    return render_template("index.html")


# ============================================================
# API: SAFETY SCORE
# ============================================================

@app.route("/api/safety-score", methods=["POST"])
def safety_score():
    """
    Body: { "latitude": 28.6139, "longitude": 77.2090, "time_period": "night" }
    (time_period optional - agar nahi diya toh automatic detect hoga)
    """
    data = request.get_json()

    lat = data.get("latitude")
    lon = data.get("longitude")
    time_period = data.get("time_period")  # optional

    if lat is None or lon is None:
        return jsonify({"error": "latitude aur longitude required hai"}), 400

    result = engine.calculate_safety_score(lat, lon, time_period)
    return jsonify(result)


# ============================================================
# API: ROUTE SAFETY
# ============================================================

@app.route("/api/route-safety", methods=["POST"])
def route_safety():
    """
    Body: {
        "waypoints": [[lat1, lon1], [lat2, lon2], ...],
        "time_period": "night"  (optional)
    }
    """
    data = request.get_json()
    waypoints = data.get("waypoints", [])
    time_period = data.get("time_period")

    if not waypoints:
        return jsonify({"error": "waypoints required hai"}), 400

    waypoints = [(p[0], p[1]) for p in waypoints]
    result = engine.calculate_route_safety(waypoints, time_period)
    return jsonify(result)


# ============================================================
# API: COMPARE MULTIPLE ROUTES
# ============================================================

@app.route("/api/compare-routes", methods=["POST"])
def compare_routes_api():
    """
    Body: {
        "routes": {
            "route_1": [[lat,lon], [lat,lon], ...],
            "route_2": [[lat,lon], [lat,lon], ...]
        },
        "time_period": "night"  (optional)
    }
    """
    data = request.get_json()
    routes_input = data.get("routes", {})
    time_period = data.get("time_period")

    if not routes_input:
        return jsonify({"error": "routes required hai"}), 400

    routes = {}
    for name, points in routes_input.items():
        routes[name] = [(p[0], p[1]) for p in points]

    result = engine.compare_routes(routes, time_period)
    return jsonify(result)


# ============================================================
# API: SOS EMERGENCY
# ============================================================
@app.route("/api/sos", methods=["POST"])
def sos_alert():
    data = request.get_json()

    user_id = data.get("user_id", "anonymous")
    lat = data.get("latitude")
    lon = data.get("longitude")

    if lat is None or lon is None:
        return jsonify({"error": "location required hai"}), 400

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    new_alert_data = {
        "user_id": user_id,
        "latitude": lat,
        "longitude": lon,
        "timestamp": timestamp,
        "status": "active"
    }

    df = pd.read_csv(SOS_LOG_PATH)
    if df.empty:
        df = pd.DataFrame([new_alert_data])
    else:
        df = pd.concat([df, pd.DataFrame([new_alert_data])], ignore_index=True)
    df.to_csv(SOS_LOG_PATH, index=False)

    contacts = load_contacts()
    user_contacts = contacts.get(user_id, [])

    google_maps_link = f"https://www.google.com/maps?q={lat},{lon}"

    sos_message = (
        f"EMERGENCY! I need help. "
        f"My current location: {google_maps_link} "
        f"Sent at {timestamp}"
    )

    # Har contact ke liye WhatsApp link generate karo
    whatsapp_links = []
    for contact in user_contacts:
        phone = contact.get("phone", "").replace(" ", "").replace("+", "").replace("-", "")
        if phone:
            import urllib.parse
            encoded_msg = urllib.parse.quote(sos_message)
            whatsapp_links.append({
                "name": contact["name"],
                "phone": contact["phone"],
                "whatsapp_link": f"https://wa.me/{phone}?text={encoded_msg}"
            })

    return jsonify({
        "status": "SOS triggered",
        "timestamp": timestamp,
        "location": {"latitude": lat, "longitude": lon},
        "location_link": google_maps_link,
        "message": sos_message,
        "contacts": whatsapp_links,
        "total_contacts": len(whatsapp_links)
    })

# ============================================================
# API: COMMUNITY SAFETY REPORTS
# ============================================================

@app.route("/api/report", methods=["POST"])
def submit_report():
    """
    Body: {
        "latitude": 28.6139,
        "longitude": 77.2090,
        "report_type": "harassment",  // harassment, poor_lighting, suspicious_activity, etc
        "description": "Poorly lit street, no one around at night",
        "severity": 7   // 1-10, kitna serious hai
    }
    """
    data = request.get_json()

    required = ["latitude", "longitude", "report_type"]
    for field in required:
        if field not in data:
            return jsonify({"error": f"{field} required hai"}), 400

    new_report = pd.DataFrame([{
        "latitude": data["latitude"],
        "longitude": data["longitude"],
        "report_type": data["report_type"],
        "description": data.get("description", ""),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "severity": data.get("severity", 5)
    }])

    df = pd.read_csv(USER_REPORTS_PATH)
    df = pd.concat([df, new_report], ignore_index=True)
    df.to_csv(USER_REPORTS_PATH, index=False)

    return jsonify({"status": "Report submitted", "message": "Dhanyavaad! Aapki report safety score improve karne mein madad karegi."})


@app.route("/api/reports", methods=["GET"])
def get_reports():
    """Saare community reports return karo (map pe dikhane ke liye)"""
    df = pd.read_csv(USER_REPORTS_PATH)
    return jsonify(df.to_dict(orient="records"))


# ============================================================
# API: EMERGENCY CONTACTS
# ============================================================

@app.route("/api/emergency-contacts", methods=["POST"])
def save_emergency_contacts():
    """
    Body: {
        "user_id": "user123",
        "contacts": [
            {"name": "Mom", "phone": "+91XXXXXXXXXX"},
            {"name": "Best Friend", "phone": "+91XXXXXXXXXX"}
        ]
    }
    """
    data = request.get_json()
    user_id = data.get("user_id")
    new_contacts = data.get("contacts", [])

    if not user_id:
        return jsonify({"error": "user_id required hai"}), 400

    contacts = load_contacts()
    contacts[user_id] = new_contacts
    save_contacts(contacts)

    return jsonify({"status": "Contacts saved", "contacts": new_contacts})


@app.route("/api/emergency-contacts/<user_id>", methods=["GET"])
def get_emergency_contacts(user_id):
    contacts = load_contacts()
    return jsonify({"user_id": user_id, "contacts": contacts.get(user_id, [])})


# ============================================================
# RUN APP
# ============================================================

if __name__ == "__main__":
    print("\n" + "=" * 50)
    print("  SafeRoute Backend Starting...")
    print("  Open browser: http://127.0.0.1:5000")
    print("=" * 50 + "\n")
    app.run(debug=True, port=5000)
