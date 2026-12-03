"""
Bengaluru Flood Watch Portal - Urban Flood Nowcasting & Citizen Alert Network

    python app.py       ->  open http://127.0.0.1:5000

- Flood risk for 40 Bengaluru locations from a trained ML model (0-3 hour lead time)
- Optional rule-based formula baseline for live comparison
- Safe-route search (Dijkstra) weighted by predicted flood probabilities
- Mobile / Gmail + Password login & signup, Citizen Area Sound Alerts, Mass Cell Broadcasts
- Role consoles: EOC War Room, EOC Commander, Ward Maintenance Engineer, System Admin
"""
import heapq
import json
import os
import secrets

import joblib
import numpy as np
from flask import Flask, jsonify, render_template, request, session

import portal_db
from features import CLASS_NAMES, FEATURES, apply_thresholds, build_frame, formula_score
from locations import EDGES, LOCATIONS

BASE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE, "model", "flood_model.joblib")
METRICS_PATH = os.path.join(BASE, "model", "metrics.json")
SECRET_PATH = os.path.join(BASE, "portal_secret.key")


def _load_secret_key():
    if os.environ.get("FLASK_SECRET_KEY"):
        return os.environ["FLASK_SECRET_KEY"]
    if os.path.exists(SECRET_PATH):
        with open(SECRET_PATH, "r", encoding="utf-8") as f:
            return f.read().strip()
    key = secrets.token_hex(32)
    with open(SECRET_PATH, "w", encoding="utf-8") as f:
        f.write(key)
    return key


app = Flask(__name__)
app.secret_key = _load_secret_key()
portal_db.init_db()

# extra cost added to a road for each risk class (cost = length x (1 + expected penalty))
PENALTY = np.array([0.0, 1.0, 4.0, 15.0])
BY_ID = {l["id"]: l for l in LOCATIONS}


def load_artifacts():
    if not os.path.exists(MODEL_PATH):
        print("No trained model found - training one now (about 1 minute)...")
        import train_model
        train_model.main()
    art = joblib.load(MODEL_PATH)
    with open(METRICS_PATH) as f:
        metrics = json.load(f)
    return art, metrics


ART, METRICS = load_artifacts()
MODEL = ART["model"]


# ----------------------------------------------------------------------------------------
def predict(df, engine):
    """Return (class index, probability matrix n x 4) for every location."""
    if engine == "formula":
        cls = apply_thresholds(formula_score(df), ART["formula_thresholds"])
        probs = np.eye(4)[cls]
    else:
        raw = MODEL.predict_proba(df[FEATURES])
        probs = np.zeros((len(df), 4))
        probs[:, np.asarray(MODEL.classes_, dtype=int)] = raw
        cls = probs.argmax(axis=1)
    return cls, probs


def read_params():
    def num(name, default, lo, hi):
        try:
            return min(max(float(request.args.get(name, default)), lo), hi)
        except ValueError:
            return default

    trend = request.args.get("trend", "steady")
    if trend not in ("increasing", "steady", "decreasing"):
        trend = "steady"
    engine = "formula" if request.args.get("engine") == "formula" else "ml"
    return dict(
        rain=num("rain", 40, 0, 200), trend=trend, rain24=num("rain24", 20, 0, 300),
        extra_block=num("block", 0, 0, 0.5), lead=int(num("lead", 0, 0, 3)), engine=engine)


def run_model(p, lead=None):
    df = build_frame(LOCATIONS, p["rain"], p["trend"], p["rain24"],
                     p["lead"] if lead is None else lead, p["extra_block"])
    cls, probs = predict(df, p["engine"])
    return df, cls, probs


# ----------------------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html", model_name=ART["model_name"])


@app.route("/login")
def login_page():
    sorted_locs = sorted(LOCATIONS, key=lambda x: x["name"])
    return render_template("login.html", locations=sorted_locs)


def _evaluate_network(p):
    """Run model for current parameters and build node predictions + 0-3h timeline."""
    df, cls, probs = run_model(p)
    nodes = []
    for i, loc in enumerate(LOCATIONS):
        row = df.iloc[i]
        nodes.append({
            "id": loc["id"], "name": loc["name"], "lat": loc["lat"], "lon": loc["lon"],
            "level": CLASS_NAMES[cls[i]], "class": int(cls[i]),
            "flood_prob": round(float(probs[i, 2] + probs[i, 3]), 3),
            "probs": [round(float(x), 3) for x in probs[i]],
            "elevation": loc["elevation"], "rel_elev": loc["rel_elev"], "upslope": loc["upslope"],
            "drain_capacity": loc["drain_capacity"], "near_lake": loc["near_lake"],
            "blockage": round(float(row["blockage"]), 2), "imperviousness": loc["imperviousness"],
            "hotspot": loc["hotspot"],
        })
    timeline = []
    for h in range(4):
        _, c_h, _ = run_model(p, lead=h)
        timeline.append({"lead": h, "high": int((c_h == 2).sum()), "critical": int((c_h == 3).sum())})
    return nodes, cls, timeline


@app.route("/api/network")
def api_network():
    p = read_params()
    nodes, cls, timeline = _evaluate_network(p)
    by_pos = {l["id"]: i for i, l in enumerate(LOCATIONS)}

    edges = []
    for e in EDGES:
        a, b = by_pos[e["a"]], by_pos[e["b"]]
        worst = int(max(cls[a], cls[b]))
        edges.append({"a": e["a"], "b": e["b"], "class": worst, "level": CLASS_NAMES[worst],
                      "coords": [[LOCATIONS[a]["lat"], LOCATIONS[a]["lon"]],
                                 [LOCATIONS[b]["lat"], LOCATIONS[b]["lon"]]]})

    ranked = sorted(nodes, key=lambda n: (-n["flood_prob"], -n["class"]))
    alerts = [{"id": n["id"], "name": n["name"], "level": n["level"], "flood_prob": n["flood_prob"]}
              for n in ranked if n["class"] >= 2][:6]

    summary = {
        "total": len(nodes),
        "low": int((cls == 0).sum()),
        "medium": int((cls == 1).sum()),
        "high": int((cls == 2).sum()),
        "critical": int((cls == 3).sum()),
        "avg_prob": round(float(np.mean([n["flood_prob"] for n in nodes])) * 100, 1),
        "blocked_drains": int(sum(1 for n in nodes if n["blockage"] >= 0.22)),
        "peak_rain": p["rain"],
        "rain_24h": p["rain24"],
        "trend": p["trend"],
    }

    user = portal_db.get_user_by_id(session.get("user_id"))
    new_alerts = portal_db.evaluate_user_alerts(user, nodes, p["lead"]) if user else []
    unread_count = 0
    if user:
        _, unread_count = portal_db.get_user_alerts(user["id"], limit=1)
    latest_bcasts = portal_db.get_broadcasts(limit=1)
    allocations = portal_db.get_citizen_allocations(nodes)

    return jsonify({
        "engine": p["engine"], "nodes": nodes, "edges": edges,
        "timeline": timeline, "alerts": alerts, "summary": summary,
        "allocations": allocations,
        "n_alert": int(sum(1 for n in nodes if n["class"] >= 2)),
        "new_alerts": new_alerts, "unread_count": unread_count,
        "latest_broadcast": latest_bcasts[0] if latest_bcasts else None,
    })


def dijkstra(adj, start, end):
    dist, prev, pq = {start: 0.0}, {}, [(0.0, start)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == end:
            break
        if d > dist.get(u, float("inf")):
            continue
        for v, w in adj.get(u, []):
            nd = d + w
            if nd < dist.get(v, float("inf")):
                dist[v], prev[v] = nd, u
                heapq.heappush(pq, (nd, v))
    if end not in dist:
        return None
    path = [end]
    while path[-1] != start:
        path.append(prev[path[-1]])
    return path[::-1]


@app.route("/api/route")
def api_route():
    p = read_params()
    start, end = request.args.get("start"), request.args.get("end")
    if start not in BY_ID or end not in BY_ID or start == end:
        return jsonify({"error": "Pick two different locations on the map."}), 400

    _, cls, probs = run_model(p)
    pos = {l["id"]: i for i, l in enumerate(LOCATIONS)}
    node_pen = probs @ PENALTY
    lengths = {}
    adj_safe, adj_short = {}, {}
    for e in EDGES:
        a, b, length = e["a"], e["b"], e["length"]
        pen = float(max(node_pen[pos[a]], node_pen[pos[b]]))
        lengths[(a, b)] = lengths[(b, a)] = length
        adj_safe.setdefault(a, []).append((b, length * (1 + pen)))
        adj_safe.setdefault(b, []).append((a, length * (1 + pen)))
        adj_short.setdefault(a, []).append((b, length))
        adj_short.setdefault(b, []).append((a, length))

    def describe(path):
        idx = [pos[x] for x in path]
        worst = int(max(cls[i] for i in idx))
        return {
            "path": [BY_ID[x]["name"] for x in path],
            "coords": [[BY_ID[x]["lat"], BY_ID[x]["lon"]] for x in path],
            "length_km": round(sum(lengths[(path[i], path[i + 1])] for i in range(len(path) - 1)) / 1000, 1),
            "worst_level": CLASS_NAMES[worst],
            "risky_stops": int(sum(1 for i in idx if cls[i] >= 2)),
            "max_flood_prob": round(float(max(probs[i, 2] + probs[i, 3] for i in idx)), 2),
        }

    safe, short = describe(dijkstra(adj_safe, start, end)), describe(dijkstra(adj_short, start, end))
    if safe["path"] == short["path"]:
        msg = "The shortest route is already the safest one."
    else:
        extra = round(safe["length_km"] - short["length_km"], 1)
        avoided = short["risky_stops"] - safe["risky_stops"]
        msg = (f"Safe route is {extra} km longer" +
               (f" and avoids {avoided} flood-prone stop(s)." if avoided > 0 else "; it lowers the flood chance along the way."))
    return jsonify({"safe": safe, "shortest": short, "message": msg})


@app.route("/api/metrics")
def api_metrics():
    return jsonify(METRICS)


# ---------------- Authentication (Mobile / Gmail + Password + Demo Roles) ----------------
@app.route("/api/me")
def api_me():
    user = portal_db.get_user_by_id(session.get("user_id"))
    if not user:
        return jsonify({"authenticated": False})
    alerts, unread = portal_db.get_user_alerts(user["id"])
    return jsonify({"authenticated": True, "user": user, "alerts": alerts, "unread_count": unread})


@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    identifier = data.get("identifier") or data.get("username") or data.get("mobile") or data.get("email") or ""
    user = portal_db.authenticate_user(identifier, data.get("password", ""))
    if not user:
        return jsonify({"error": "Invalid mobile number, Gmail, or password."}), 401
    session["user_id"] = user["id"]
    alerts, unread = portal_db.get_user_alerts(user["id"])
    return jsonify({"authenticated": True, "user": user, "alerts": alerts, "unread_count": unread})


@app.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    home_id = data.get("home_location_id", "L07")
    if home_id not in BY_ID:
        home_id = "L07"
    user, err = portal_db.register_user(
        full_name=data.get("full_name", ""),
        password=data.get("password", ""),
        home_location_id=home_id,
        min_alert_level=data.get("min_alert_level", "High"),
        home_location_name=BY_ID[home_id]["name"],
        mobile=data.get("mobile"),
        email=data.get("email"),
        address=data.get("address", "Bengaluru Urban"),
        role=data.get("role", "Citizen Subscriber"),
        username=data.get("username"),
    )
    if err:
        return jsonify({"error": err}), 400
    session["user_id"] = user["id"]
    alerts, unread = portal_db.get_user_alerts(user["id"])
    return jsonify({"authenticated": True, "user": user, "alerts": alerts, "unread_count": unread})


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.pop("user_id", None)
    return jsonify({"authenticated": False})


@app.route("/api/citizen-alert", methods=["POST"])
def api_citizen_alert():
    user = portal_db.get_user_by_id(session.get("user_id"))
    sender_name = user["full_name"] if user else "Flood Watch Operator"
    sender_role = user["role"] if user else "Operations Desk"
    data = request.get_json(silent=True) or {}
    loc_id = data.get("location_id", "ALL")
    loc_name = "All Bengaluru Zones" if loc_id == "ALL" else BY_ID.get(loc_id, {}).get("name", "Selected Area")
    title = (data.get("title") or f"Area Flood Alert: {loc_name}").strip()
    message = (data.get("message") or "").strip()
    if len(message) < 4:
        return jsonify({"error": "Please enter a citizen alert message (at least 4 characters)."}), 400
    bcast = portal_db.send_area_citizen_alert(
        sender_name=sender_name,
        sender_role=sender_role,
        location_id=loc_id,
        location_name=loc_name,
        title=title,
        message=message,
        severity=data.get("severity", "High"),
        sound_alarm=bool(data.get("sound_alarm", True)),
    )
    return jsonify({"ok": True, "broadcast": bcast, "delivered_count": bcast.get("delivered_count", 0)})


# ---------------- Watchlist, Alerts & Mass Cell Broadcast ----------------
@app.route("/api/watchlist", methods=["POST"])
def api_watchlist():
    user = portal_db.get_user_by_id(session.get("user_id"))
    if not user:
        return jsonify({"error": "Please sign in to manage your alert watchlist."}), 401
    data = request.get_json(silent=True) or {}
    loc_id = data.get("location_id")
    if loc_id and loc_id not in BY_ID:
        return jsonify({"error": "Unknown location."}), 400
    home_id = data.get("home_location_id")
    if home_id and home_id not in BY_ID:
        home_id = None
    updated = portal_db.update_watchlist(
        user["id"],
        location_id=loc_id,
        action=data.get("action", "toggle"),
        home_location_id=home_id,
        min_alert_level=data.get("min_alert_level"),
        sound_enabled=data.get("sound_enabled"),
    )
    return jsonify({"user": updated})


@app.route("/api/alerts")
def api_alerts():
    user = portal_db.get_user_by_id(session.get("user_id"))
    if not user:
        return jsonify({"authenticated": False, "alerts": [], "unread_count": 0})
    alerts, unread = portal_db.get_user_alerts(user["id"])
    return jsonify({"authenticated": True, "alerts": alerts, "unread_count": unread})


@app.route("/api/alerts/read", methods=["POST"])
def api_alerts_read():
    user = portal_db.get_user_by_id(session.get("user_id"))
    if not user:
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json(silent=True) or {}
    portal_db.mark_alerts_read(user["id"], data.get("alert_id"))
    alerts, unread = portal_db.get_user_alerts(user["id"])
    return jsonify({"alerts": alerts, "unread_count": unread})


@app.route("/api/broadcasts", methods=["GET", "POST"])
def api_broadcasts():
    if request.method == "GET":
        return jsonify({"broadcasts": portal_db.get_broadcasts(limit=15)})
    user = portal_db.get_user_by_id(session.get("user_id"))
    sender_name = user["full_name"] if user else "EOC Tactical Operator"
    sender_role = user["role"] if user else "EOC Command"
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    message = (data.get("message") or "").strip()
    if len(title) < 3 or len(message) < 5:
        return jsonify({"error": "Enter a broadcast title and alert message."}), 400
    bcast = portal_db.issue_mass_broadcast(
        sender_name=sender_name,
        sender_role=sender_role,
        title=title,
        message=message,
        severity=data.get("severity", "Critical"),
        target_zone=data.get("target_zone", "All Bengaluru Zones"),
        sound_alarm=bool(data.get("sound_alarm", True)),
    )
    return jsonify({"ok": True, "broadcast": bcast})


# ---------------- Live Feed, Citizen Reports, Drainage, Admin ----------------
@app.route("/api/portal-feed")
def api_portal_feed():
    p = read_params()
    nodes, _, timeline = _evaluate_network(p)
    return jsonify(portal_db.build_portal_feed(nodes, timeline, p))


@app.route("/api/report", methods=["POST"])
def api_report():
    user = portal_db.get_user_by_id(session.get("user_id"))
    if not user:
        return jsonify({"error": "Please sign in to submit a live field report."}), 401
    data = request.get_json(silent=True) or {}
    loc_id = data.get("location_id")
    if loc_id not in BY_ID:
        return jsonify({"error": "Select a valid junction."}), 400
    note = (data.get("note") or "").strip()
    if len(note) < 5:
        return jsonify({"error": "Please enter a brief description (at least 5 characters)."}), 400
    category = data.get("category", "Waterlogging")
    severity = data.get("severity", "High")
    if severity not in CLASS_NAMES:
        severity = "High"
    portal_db.add_citizen_report(user, loc_id, BY_ID[loc_id]["name"], category, severity, note)
    return jsonify({"ok": True})


@app.route("/api/reports")
def api_reports_list():
    return jsonify({"reports": portal_db.get_citizen_reports(limit=25)})


@app.route("/api/reports/status", methods=["POST"])
def api_report_status():
    user = portal_db.get_user_by_id(session.get("user_id"))
    eng = user["full_name"] if user else "Ward Maintenance Engineer"
    data = request.get_json(silent=True) or {}
    rid = data.get("report_id")
    status = data.get("status", "In Progress")
    if not rid:
        return jsonify({"error": "Missing report_id"}), 400
    portal_db.update_report_status(int(rid), status, eng)
    return jsonify({"ok": True, "reports": portal_db.get_citizen_reports(limit=25)})


@app.route("/api/drainage", methods=["GET", "POST"])
def api_drainage():
    if request.method == "GET":
        return jsonify({"tasks": portal_db.get_drain_tasks(limit=25)})
    user = portal_db.get_user_by_id(session.get("user_id"))
    actor = user["full_name"] if user else "Drainage Ops"
    data = request.get_json(silent=True) or {}
    task_id = data.get("task_id")
    loc_id = data.get("location_id", "L07")
    loc_name = BY_ID[loc_id]["name"] if loc_id in BY_ID else "Bengaluru Junction"
    portal_db.upsert_drain_task(
        location_id=loc_id,
        location_name=loc_name,
        issue=data.get("issue", "Scheduled storm-drain inspection & desilting"),
        assigned_crew=data.get("assigned_crew", "Rapid Desilting Squad"),
        status=data.get("status", "Crew Dispatched"),
        updated_by=actor,
        task_id=int(task_id) if task_id else None,
    )
    return jsonify({"ok": True, "tasks": portal_db.get_drain_tasks(limit=25)})


@app.route("/api/admin/overview")
def api_admin_overview():
    return jsonify({
        "users": portal_db.list_all_users(),
        "broadcasts": portal_db.get_broadcasts(limit=10),
        "reports_count": len(portal_db.get_citizen_reports(limit=100)),
        "drain_tasks_count": len(portal_db.get_drain_tasks(limit=100)),
        "metrics": METRICS,
        "valid_roles": portal_db.VALID_ROLES,
    })


@app.route("/api/admin/user-role", methods=["POST"])
def api_admin_user_role():
    data = request.get_json(silent=True) or {}
    uid = data.get("user_id")
    role = data.get("role")
    if not uid or not role:
        return jsonify({"error": "Missing user_id or role"}), 400
    updated = portal_db.update_user_role(int(uid), role)
    if not updated:
        return jsonify({"error": "Invalid user or role"}), 400
    return jsonify({"ok": True, "user": updated})


if __name__ == "__main__":
    app.run(debug=False)
