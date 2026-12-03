"""
SQLite persistence, Mobile/Gmail + Password authentication, Citizen Area Alerts,
Mass Cell Broadcasts, EOC / Ward Maintenance workflows, and live civic feeds.
"""
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "portal.db")

LEVEL_RANK = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}

VALID_ROLES = [
    "Citizen Subscriber",
    "EOC Commander",
    "Ward Maintenance Engineer",
    "System Admin",
]

BASE_NEWS = [
    {
        "id": "news-imd-1",
        "category": "IMD WEATHER",
        "tag_color": "sky",
        "title": "IMD Issues Nowcast Watch for South & East Bengaluru Corridors",
        "summary": "Convective cloud bands moving east-southeast indicate sharp rainfall bursts over Bellandur, Varthur, and Mahadevapura catchments over the next 3 hours.",
        "source": "IMD Bengaluru Met Centre",
        "minutes_ago": 8,
    },
    {
        "id": "news-bbmp-2",
        "category": "BBMP DRAINS",
        "tag_color": "teal",
        "title": "BBMP Rapid Response Silt-Clearing Teams Deployed at 14 Bottlenecks",
        "summary": "Mobile desilting jetting units and high-capacity dewatering pumps are stationed near Silk Board, KR Circle Underpass, and Nagawara lake outflow.",
        "source": "BBMP Control Room",
        "minutes_ago": 21,
    },
    {
        "id": "news-btp-3",
        "category": "BTP TRAFFIC",
        "tag_color": "amber",
        "title": "Traffic Advisory: Slow Movement Near Outer Ring Road & EcoSpace Stretch",
        "summary": "Commuters heading toward Marathahalli and Sarjapur Road are advised to check Safe Route alternatives before entering low-lying underpasses.",
        "source": "Bengaluru Traffic Police",
        "minutes_ago": 34,
    },
    {
        "id": "news-lake-4",
        "category": "HYDROLOGY",
        "tag_color": "indigo",
        "title": "Lake Weir Telemetry: Bellandur & Hebbal Valley Outflows Monitored",
        "summary": "Automated water-level gauges along major raja kaluves report elevated inflow rates; sluice gate operators remain on standby for surge routing.",
        "source": "KSNDMC Hydrology Cell",
        "minutes_ago": 49,
    },
    {
        "id": "news-bmtc-5",
        "category": "TRANSIT",
        "tag_color": "emerald",
        "title": "BMTC Feeder Diversion Plan Ready for Underpass Waterlogging",
        "summary": "Vajra and Metro feeder buses will bypass KR Circle Underpass and Madiwala junction automatically if depth sensors cross threshold.",
        "source": "BMTC Operations",
        "minutes_ago": 65,
    },
]


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def normalize_mobile(raw):
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) > 10 and digits.startswith("91"):
        digits = digits[-10:]
    if len(digits) != 10:
        return None
    return digits


def normalize_email(raw):
    val = (raw or "").strip().lower()
    if not val:
        return None
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", val):
        return None
    return val


def _ensure_column(conn, table, column, definition):
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    """Initialize and migrate SQLite schema, and seed demo accounts + operational data."""
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                mobile TEXT,
                email TEXT,
                full_name TEXT NOT NULL,
                address TEXT NOT NULL DEFAULT 'Bengaluru Urban',
                role TEXT NOT NULL DEFAULT 'Citizen Subscriber',
                password_hash TEXT NOT NULL,
                home_location_id TEXT NOT NULL DEFAULT 'L07',
                min_alert_level TEXT NOT NULL DEFAULT 'High',
                watchlist_json TEXT NOT NULL DEFAULT '["L07","L31","L03"]',
                notify_sms INTEGER NOT NULL DEFAULT 1,
                sound_enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                location_id TEXT NOT NULL,
                location_name TEXT NOT NULL,
                severity TEXT NOT NULL,
                flood_prob REAL NOT NULL,
                message TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            );

            CREATE TABLE IF NOT EXISTS broadcasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_name TEXT NOT NULL,
                sender_role TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'Critical',
                target_zone TEXT NOT NULL DEFAULT 'All Bengaluru Zones',
                target_location_id TEXT NOT NULL DEFAULT 'ALL',
                sound_alarm INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS citizen_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                author_name TEXT NOT NULL,
                location_id TEXT NOT NULL,
                location_name TEXT NOT NULL,
                category TEXT NOT NULL,
                severity TEXT NOT NULL,
                note TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Open',
                assigned_engineer TEXT NOT NULL DEFAULT 'Unassigned',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS drain_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                location_id TEXT NOT NULL,
                location_name TEXT NOT NULL,
                issue TEXT NOT NULL,
                assigned_crew TEXT NOT NULL DEFAULT 'Ward Rapid Desilting Unit',
                status TEXT NOT NULL DEFAULT 'Pending',
                updated_by TEXT NOT NULL DEFAULT 'System',
                updated_at TEXT NOT NULL
            );
            """
        )

        # Safe migrations for pre-existing databases
        _ensure_column(conn, "users", "mobile", "TEXT")
        _ensure_column(conn, "users", "email", "TEXT")
        _ensure_column(conn, "users", "address", "TEXT NOT NULL DEFAULT 'Bengaluru Urban'")
        _ensure_column(conn, "users", "sound_enabled", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "broadcasts", "target_location_id", "TEXT NOT NULL DEFAULT 'ALL'")
        _ensure_column(conn, "citizen_reports", "status", "TEXT NOT NULL DEFAULT 'Open'")
        _ensure_column(conn, "citizen_reports", "assigned_engineer", "TEXT NOT NULL DEFAULT 'Unassigned'")

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        demo_users = [
            (
                "citizen_blr",
                "9876543210",
                "aarav.sharma.blr@gmail.com",
                "Aarav Sharma",
                "42, 14th Main, HSR Sector 2, Bengaluru 560102",
                "Citizen Subscriber",
                "L07",
                "High",
                ["L07", "L31", "L03", "L23"],
            ),
            (
                "eoc_commander",
                "9845011223",
                "vikram.rao.eoc@gmail.com",
                "Vikram Rao",
                "BBMP EOC Command HQ, Hudson Circle, Bengaluru 560002",
                "EOC Commander",
                "L03",
                "Medium",
                ["L03", "L06", "L07", "L23", "L27", "L31"],
            ),
            (
                "ward_engineer",
                "9900112233",
                "rohith.kumar.bbmp@gmail.com",
                "Rohith Kumar",
                "Ward 150 Maintenance Depot, Bellandur, Bengaluru 560103",
                "Ward Maintenance Engineer",
                "L31",
                "Medium",
                ["L31", "L32", "L33", "L29", "L07"],
            ),
            (
                "sys_admin",
                "9988776655",
                "ananya.deshmukh.ops@gmail.com",
                "Ananya Deshmukh",
                "Central Telemetry Operations, MG Road, Bengaluru 560001",
                "System Admin",
                "L40",
                "High",
                ["L01", "L03", "L07", "L31"],
            ),
        ]

        for uname, mob, mail, fname, addr, role, home_id, min_lvl, wl in demo_users:
            row = conn.execute("SELECT id, mobile, email FROM users WHERE username = ?", (uname,)).fetchone()
            if not row:
                conn.execute(
                    """
                    INSERT INTO users (username, mobile, email, full_name, address, role, password_hash, home_location_id, min_alert_level, watchlist_json, notify_sms, sound_enabled, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?)
                    """,
                    (uname, mob, mail, fname, addr, role, generate_password_hash("demo1234"), home_id, min_lvl, json.dumps(wl), now),
                )
            else:
                conn.execute(
                    "UPDATE users SET mobile = COALESCE(mobile, ?), email = COALESCE(email, ?), address = ?, role = ? WHERE id = ?",
                    (mob, mail, addr, role, row["id"]),
                )

        uid_row = conn.execute("SELECT id FROM users WHERE username = 'citizen_blr'").fetchone()
        if uid_row and conn.execute("SELECT COUNT(*) FROM alerts WHERE user_id = ?", (uid_row["id"],)).fetchone()[0] == 0:
            conn.execute(
                """
                INSERT INTO alerts (user_id, location_id, location_name, severity, flood_prob, message, is_read, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    uid_row["id"],
                    "L07",
                    "Silk Board Junction",
                    "High",
                    0.82,
                    "Initial portal subscription active for Silk Board Junction. Sound & Cell Broadcast alerts enabled.",
                    now,
                ),
            )

        if conn.execute("SELECT COUNT(*) FROM citizen_reports").fetchone()[0] == 0:
            t1 = (datetime.now() - timedelta(minutes=14)).strftime("%H:%M")
            t2 = (datetime.now() - timedelta(minutes=32)).strftime("%H:%M")
            conn.execute(
                """
                INSERT INTO citizen_reports (user_id, author_name, location_id, location_name, category, severity, note, status, assigned_engineer, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (None, "Civic Field Unit", "L03", "KR Circle Underpass", "Blocked Drain", "Medium", "Storm drain grate cleared ahead of evening peak; water gauge normal.", "In Progress", "Rohith Kumar", t1),
            )
            conn.execute(
                """
                INSERT INTO citizen_reports (user_id, author_name, location_id, location_name, category, severity, note, status, assigned_engineer, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (None, "ORR Commuter", "L31", "Bellandur", "Waterlogging", "High", "Service road near EcoSpace showing slow runoff near kerbside storm inlet.", "Open", "Unassigned", t2),
            )

        if conn.execute("SELECT COUNT(*) FROM drain_tasks").fetchone()[0] == 0:
            seed_tasks = [
                ("L31", "Bellandur", "Silt accumulation at EcoSpace storm-water culvert (28% blocked)", "East Zone Jetting Crew A", "Crew Dispatched", "Rohith Kumar", now),
                ("L07", "Silk Board Junction", "Pre-monsoon inlet grate & sump pump readiness check", "South Pump Unit 03", "Pending", "System", now),
                ("L03", "KR Circle Underpass", "Submersible dewatering pump pressure verification", "Central Underpass Squad", "Cleared", "Rohith Kumar", now),
                ("L23", "Nagawara / Manyata", "Valley drain weed & debris bottleneck clearance", "North Valley Team B", "Pending", "System", now),
            ]
            conn.executemany(
                """
                INSERT INTO drain_tasks (location_id, location_name, issue, assigned_crew, status, updated_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                seed_tasks,
            )

        if conn.execute("SELECT COUNT(*) FROM broadcasts").fetchone()[0] == 0:
            conn.execute(
                """
                INSERT INTO broadcasts (sender_name, sender_role, title, message, severity, target_zone, target_location_id, sound_alarm, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'ALL', ?, ?)
                """,
                (
                    "Vikram Rao",
                    "EOC Commander",
                    "EOC Readiness Advisory: Monsoon Cell Active",
                    "Bengaluru Flood Watch EOC is in active monitoring mode. Subscribers near Silk Board, Bellandur, and KR Circle should keep Sound Alerts enabled.",
                    "High",
                    "All Bengaluru Zones",
                    0,
                    now,
                ),
            )


def serialize_user(row):
    if not row:
        return None
    return {
        "id": row["id"],
        "username": row["username"],
        "mobile": row["mobile"] or "",
        "email": row["email"] or "",
        "full_name": row["full_name"],
        "address": row["address"] or "",
        "role": row["role"],
        "home_location_id": row["home_location_id"],
        "min_alert_level": row["min_alert_level"],
        "watchlist": json.loads(row["watchlist_json"] or "[]"),
        "notify_sms": bool(row["notify_sms"]),
        "sound_enabled": bool(row["sound_enabled"]) if "sound_enabled" in row.keys() else True,
        "created_at": row["created_at"],
    }


def get_user_by_id(user_id):
    if not user_id:
        return None
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return serialize_user(row)


def authenticate_user(identifier, password):
    """Authenticate by Mobile Number, Gmail/Email, or Username + Password."""
    key = (identifier or "").strip()
    if not key or not password:
        return None
    mob = normalize_mobile(key)
    mail = normalize_email(key)
    with _connect() as conn:
        row = None
        if mob:
            row = conn.execute("SELECT * FROM users WHERE mobile = ?", (mob,)).fetchone()
        if not row and mail:
            row = conn.execute("SELECT * FROM users WHERE lower(email) = ?", (mail,)).fetchone()
        if not row:
            row = conn.execute("SELECT * FROM users WHERE lower(username) = ?", (key.lower(),)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            return serialize_user(row)
    return None


def register_user(
    full_name,
    password,
    home_location_id="L07",
    min_alert_level="High",
    home_location_name=None,
    mobile=None,
    email=None,
    address="Bengaluru Urban",
    role="Citizen Subscriber",
    username=None,
):
    clean_name = (full_name or "").strip()
    clean_mobile = normalize_mobile(mobile) if mobile else None
    clean_email = normalize_email(email) if email else None
    clean_addr = (address or "").strip()

    if len(clean_name) < 2:
        return None, "Please enter your full name."
    if not clean_mobile and not clean_email:
        return None, "Please enter a valid 10-digit mobile number or Gmail address."
    if mobile and (mobile.strip() != "") and not clean_mobile:
        return None, "Mobile number must be 10 digits."
    if email and (email.strip() != "") and not clean_email:
        return None, "Please enter a valid Gmail / email address."
    if len(clean_addr) < 4:
        return None, "Please enter your residential or work address."
    if len(password or "") < 4:
        return None, "Password must be at least 4 characters."

    if min_alert_level not in LEVEL_RANK:
        min_alert_level = "High"
    if role not in VALID_ROLES:
        role = "Citizen Subscriber"

    if username and username.strip():
        clean_user = username.strip().lower()
    elif clean_mobile:
        clean_user = f"u_{clean_mobile}"
    else:
        clean_user = re.sub(r"[^a-z0-9_]", "_", clean_email.split("@")[0])[:20]

    watchlist = [home_location_id]
    home_label = home_location_name or home_location_id
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with _connect() as conn:
        if clean_mobile and conn.execute("SELECT id FROM users WHERE mobile = ?", (clean_mobile,)).fetchone():
            return None, "This mobile number is already registered. Please sign in."
        if clean_email and conn.execute("SELECT id FROM users WHERE lower(email) = ?", (clean_email,)).fetchone():
            return None, "This Gmail / email address is already registered. Please sign in."
        # Ensure unique username
        base_u = clean_user
        idx = 1
        while conn.execute("SELECT id FROM users WHERE username = ?", (clean_user,)).fetchone():
            idx += 1
            clean_user = f"{base_u}_{idx}"

        conn.execute(
            """
            INSERT INTO users (username, mobile, email, full_name, address, role, password_hash, home_location_id, min_alert_level, watchlist_json, notify_sms, sound_enabled, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?)
            """,
            (
                clean_user,
                clean_mobile,
                clean_email,
                clean_name,
                clean_addr,
                role,
                generate_password_hash(password),
                home_location_id,
                min_alert_level,
                json.dumps(watchlist),
                now,
            ),
        )
        row = conn.execute("SELECT * FROM users WHERE username = ?", (clean_user,)).fetchone()
        user = serialize_user(row)
        conn.execute(
            """
            INSERT INTO alerts (user_id, location_id, location_name, severity, flood_prob, message, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                user["id"],
                home_location_id,
                home_label,
                "Low",
                0.0,
                f"Welcome {user['full_name']}! Sound & flood alerts are now active for {home_label}.",
                now,
            ),
        )
        return user, None


def update_watchlist(user_id, location_id=None, action="toggle", home_location_id=None, min_alert_level=None, sound_enabled=None):
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            return None
        wl = json.loads(row["watchlist_json"] or "[]")
        if location_id:
            if action == "add" and location_id not in wl:
                wl.append(location_id)
            elif action == "remove" and location_id in wl:
                wl.remove(location_id)
            elif action == "toggle":
                if location_id in wl:
                    wl.remove(location_id)
                else:
                    wl.append(location_id)
        new_home = home_location_id or row["home_location_id"]
        if new_home not in wl:
            wl.append(new_home)
        new_level = min_alert_level if min_alert_level in LEVEL_RANK else row["min_alert_level"]
        new_sound = int(bool(sound_enabled)) if sound_enabled is not None else row["sound_enabled"]
        conn.execute(
            "UPDATE users SET watchlist_json = ?, home_location_id = ?, min_alert_level = ?, sound_enabled = ? WHERE id = ?",
            (json.dumps(wl), new_home, new_level, new_sound, user_id),
        )
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return serialize_user(updated)


def get_user_alerts(user_id, limit=25):
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM alerts WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        unread = conn.execute(
            "SELECT COUNT(*) FROM alerts WHERE user_id = ? AND is_read = 0",
            (user_id,),
        ).fetchone()[0]
        return [dict(r) for r in rows], unread


def mark_alerts_read(user_id, alert_id=None):
    with _connect() as conn:
        if alert_id:
            conn.execute("UPDATE alerts SET is_read = 1 WHERE user_id = ? AND id = ?", (user_id, alert_id))
        else:
            conn.execute("UPDATE alerts SET is_read = 1 WHERE user_id = ?", (user_id,))


def evaluate_user_alerts(user, nodes, lead_h):
    """Create new personalized alerts when watched junctions meet or exceed user's threshold."""
    if not user:
        return []
    min_rank = LEVEL_RANK.get(user["min_alert_level"], 2)
    watched = set(user.get("watchlist") or [])
    if user.get("home_location_id"):
        watched.add(user["home_location_id"])

    by_id = {n["id"]: n for n in nodes}
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    created = []

    with _connect() as conn:
        recent_rows = conn.execute(
            "SELECT location_id, severity FROM alerts WHERE user_id = ? ORDER BY id DESC LIMIT 15",
            (user["id"],),
        ).fetchall()
        recent_pairs = {(r["location_id"], r["severity"]) for r in recent_rows}

        for lid in watched:
            node = by_id.get(lid)
            if not node:
                continue
            rank = LEVEL_RANK.get(node["level"], 0)
            if rank >= min_rank and (lid, node["level"]) not in recent_pairs:
                horizon = "Right Now" if lead_h == 0 else f"+{lead_h}h Forecast"
                msg = (
                    f"{node['name']} reached {node['level'].upper()} flood risk "
                    f"({round(node['flood_prob'] * 100)}% probability, {horizon}). "
                    f"Drain blockage at {round(node['blockage'] * 100)}%."
                )
                cur = conn.execute(
                    """
                    INSERT INTO alerts (user_id, location_id, location_name, severity, flood_prob, message, is_read, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (user["id"], lid, node["name"], node["level"], node["flood_prob"], msg, now),
                )
                created.append({
                    "id": cur.lastrowid,
                    "location_id": lid,
                    "location_name": node["name"],
                    "severity": node["level"],
                    "flood_prob": node["flood_prob"],
                    "message": msg,
                    "created_at": now,
                })
    return created


def get_citizen_allocations(nodes):
    """Return active flood-alert allocations per location with subscribed citizen counts."""
    with _connect() as conn:
        users = conn.execute("SELECT id, full_name, home_location_id, watchlist_json FROM users").fetchall()

    subs_by_loc = {}
    for u in users:
        locs = set(json.loads(u["watchlist_json"] or "[]"))
        if u["home_location_id"]:
            locs.add(u["home_location_id"])
        for lid in locs:
            subs_by_loc.setdefault(lid, []).append(u["full_name"])

    allocations = []
    for n in sorted(nodes, key=lambda x: (-x["flood_prob"], -x["class"])):
        names = subs_by_loc.get(n["id"], [])
        if n["class"] >= 1 or names:
            allocations.append({
                "location_id": n["id"],
                "location_name": n["name"],
                "level": n["level"],
                "class": n["class"],
                "flood_prob": n["flood_prob"],
                "blockage": n["blockage"],
                "subscriber_count": len(names),
                "subscribers_preview": ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else ""),
            })
    return allocations


def send_area_citizen_alert(sender_name, sender_role, location_id, location_name, title, message, severity="High", sound_alarm=True):
    """Send a targeted flood & sound alert to citizens allocated to a location (or all zones)."""
    if severity not in LEVEL_RANK:
        severity = "High"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    prob = 0.99 if severity == "Critical" else (0.85 if severity == "High" else 0.55)

    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO broadcasts (sender_name, sender_role, title, message, severity, target_zone, target_location_id, sound_alarm, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (sender_name, sender_role, title.strip(), message.strip(), severity, location_name, location_id, 1 if sound_alarm else 0, now),
        )
        bid = cur.lastrowid

        users = conn.execute("SELECT id, home_location_id, watchlist_json FROM users").fetchall()
        delivered = 0
        for u in users:
            locs = set(json.loads(u["watchlist_json"] or "[]"))
            if u["home_location_id"]:
                locs.add(u["home_location_id"])
            if location_id == "ALL" or location_id in locs:
                alert_msg = f"[{location_name} SOUND ALERT] {title.strip()}: {message.strip()}"
                conn.execute(
                    """
                    INSERT INTO alerts (user_id, location_id, location_name, severity, flood_prob, message, is_read, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (u["id"], location_id, location_name, severity, prob, alert_msg, now),
                )
                delivered += 1

        row = conn.execute("SELECT * FROM broadcasts WHERE id = ?", (bid,)).fetchone()
        bcast = dict(row)
        bcast["delivered_count"] = delivered
        return bcast


def issue_mass_broadcast(sender_name, sender_role, title, message, severity="Critical", target_zone="All Bengaluru Zones", sound_alarm=True):
    """Store Mass Cell Broadcast and deliver alert notifications to all registered subscribers."""
    if severity not in LEVEL_RANK:
        severity = "Critical"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO broadcasts (sender_name, sender_role, title, message, severity, target_zone, target_location_id, sound_alarm, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'ALL', ?, ?)
            """,
            (sender_name, sender_role, title.strip(), message.strip(), severity, target_zone.strip(), 1 if sound_alarm else 0, now),
        )
        bid = cur.lastrowid
        users = conn.execute("SELECT id FROM users").fetchall()
        alert_msg = f"[MASS CELL BROADCAST · {target_zone}] {title.strip()}: {message.strip()}"
        prob = 0.99 if severity == "Critical" else (0.85 if severity == "High" else 0.55)
        for u in users:
            conn.execute(
                """
                INSERT INTO alerts (user_id, location_id, location_name, severity, flood_prob, message, is_read, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (u["id"], "BROADCAST", f"CELL BROADCAST: {target_zone}", severity, prob, alert_msg, now),
            )
        row = conn.execute("SELECT * FROM broadcasts WHERE id = ?", (bid,)).fetchone()
        bcast = dict(row)
        bcast["delivered_count"] = len(users)
        return bcast


def get_broadcasts(limit=15):
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM broadcasts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def add_citizen_report(user, location_id, location_name, category, severity, note):
    now = datetime.now().strftime("%H:%M")
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO citizen_reports (user_id, author_name, location_id, location_name, category, severity, note, status, assigned_engineer, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Open', 'Unassigned', ?)
            """,
            (
                user["id"] if user else None,
                user["full_name"] if user else "Anonymous Citizen",
                location_id,
                location_name,
                category,
                severity,
                note.strip()[:220],
                now,
            ),
        )


def get_citizen_reports(limit=20):
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM citizen_reports ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def update_report_status(report_id, status, engineer_name):
    if status not in ("Open", "In Progress", "Resolved"):
        status = "In Progress"
    with _connect() as conn:
        conn.execute(
            "UPDATE citizen_reports SET status = ?, assigned_engineer = ? WHERE id = ?",
            (status, engineer_name, report_id),
        )


def get_drain_tasks(limit=25):
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM drain_tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def upsert_drain_task(location_id, location_name, issue, assigned_crew, status, updated_by, task_id=None):
    if status not in ("Pending", "Crew Dispatched", "Cleared"):
        status = "Pending"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _connect() as conn:
        if task_id:
            conn.execute(
                "UPDATE drain_tasks SET status = ?, assigned_crew = ?, updated_by = ?, updated_at = ? WHERE id = ?",
                (status, assigned_crew, updated_by, now, task_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO drain_tasks (location_id, location_name, issue, assigned_crew, status, updated_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (location_id, location_name, issue.strip()[:200], assigned_crew.strip()[:80], status, updated_by, now),
            )


def list_all_users():
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
        return [serialize_user(r) for r in rows]


def update_user_role(user_id, new_role):
    if new_role not in VALID_ROLES:
        return None
    with _connect() as conn:
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (new_role, user_id))
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return serialize_user(row)


def build_portal_feed(nodes, timeline, params):
    """Build Current News and Current Live Updates feeds reacting to live model state."""
    now_dt = datetime.now()
    now_hm = now_dt.strftime("%H:%M")
    rain = params["rain"]
    trend = params["trend"]
    lead = params["lead"]

    critical_nodes = [n for n in nodes if n["level"] == "Critical"]
    high_nodes = [n for n in nodes if n["level"] == "High"]
    ranked = sorted(nodes, key=lambda n: (-n["flood_prob"], -n["class"]))

    live_updates = []
    latest_bcasts = get_broadcasts(limit=2)
    for b in latest_bcasts:
        live_updates.append({
            "id": f"bcast-{b['id']}",
            "badge": "CITIZEN ALERT · SOUND" if b.get("target_location_id", "ALL") != "ALL" else "MASS CELL BROADCAST",
            "tone": "critical" if b["severity"] == "Critical" else "high",
            "time": b["created_at"][-8:-3] if len(b["created_at"]) >= 16 else now_hm,
            "title": f"{b['title']} ({b['target_zone']})",
            "detail": f"{b['message']} — Issued by {b['sender_name']} ({b['sender_role']})",
        })

    if critical_nodes:
        top_names = ", ".join(n["name"].split(" (")[0] for n in sorted(critical_nodes, key=lambda x: -x["flood_prob"])[:3])
        live_updates.append({
            "id": "live-crit",
            "badge": "CRITICAL SURGE",
            "tone": "critical",
            "time": now_hm,
            "title": f"{len(critical_nodes)} Junctions at Critical Flood Risk",
            "detail": f"Priority alert zones: {top_names}. Avoid underpasses and use Dijkstra Safe Route.",
        })
    if high_nodes:
        live_updates.append({
            "id": "live-high",
            "badge": "HIGH WATCH",
            "tone": "high",
            "time": now_hm,
            "title": f"{len(high_nodes)} Corridors Under High Waterlogging Watch",
            "detail": f"Runoff rate is reacting to {int(rain)} mm/hr ({trend} trend) at +{lead}h horizon.",
        })

    if timeline and len(timeline) == 4:
        t0 = timeline[0]["critical"] + timeline[0]["high"]
        t3 = timeline[3]["critical"] + timeline[3]["high"]
        delta = t3 - t0
        direction = f"escalate by +{delta} zones" if delta > 0 else (f"ease by {abs(delta)} zones" if delta < 0 else "remain steady")
        live_updates.append({
            "id": "live-horizon",
            "badge": "3H NOWCAST",
            "tone": "info",
            "time": now_hm,
            "title": f"3-Hour Forecast Projected to {direction.title()}",
            "detail": f"Now: {t0} alerted nodes -> +1h: {timeline[1]['high']+timeline[1]['critical']} -> +2h: {timeline[2]['high']+timeline[2]['critical']} -> +3h: {t3}.",
        })

    if ranked:
        top = ranked[0]
        live_updates.append({
            "id": "live-sensor",
            "badge": "GAUGE TELEMETRY",
            "tone": "teal",
            "time": now_hm,
            "title": f"Peak Risk Gauge: {top['name']}",
            "detail": f"Flood probability {round(top['flood_prob']*100)}% | Drain capacity {int(top['drain_capacity'])} mm/hr | Blockage {round(top['blockage']*100)}%.",
        })

    for rep in get_citizen_reports(limit=6):
        tone = "critical" if rep["severity"] == "Critical" else ("high" if rep["severity"] == "High" else "info")
        live_updates.append({
            "id": f"rep-{rep['id']}",
            "badge": f"CITIZEN · {rep['category'].upper()}",
            "tone": tone,
            "time": rep["created_at"],
            "title": f"{rep['location_name']} ({rep['severity']} · {rep['status']})",
            "detail": f"{rep['note']} — Reported by {rep['author_name']}",
        })

    news_items = []
    if rain >= 70:
        news_items.append({
            "id": "news-breaking-rain",
            "category": "BREAKING WEATHER",
            "tag_color": "red",
            "title": f"Red Weather Bulletin: Heavy {int(rain)} mm/hr Downpour Over Bengaluru",
            "summary": f"Emergency control rooms activated across {len(critical_nodes) + len(high_nodes)} vulnerable nodes. Citizens urged to keep Sound Alerts enabled.",
            "source": "Bengaluru Flood Watch EOC",
            "time": "Just now",
        })
    elif rain >= 35:
        news_items.append({
            "id": "news-orange-rain",
            "category": "LIVE ADVISORY",
            "tag_color": "amber",
            "title": f"Moderate-to-Heavy Spell ({int(rain)} mm/hr) Triggering Localized Runoff",
            "summary": "Low-lying valleys and lake-adjacent corridors showing elevated storm-drain load.",
            "source": "Bengaluru Flood Watch Command",
            "time": "2 min ago",
        })

    for item in BASE_NEWS:
        stamp = (now_dt - timedelta(minutes=item["minutes_ago"])).strftime("%H:%M")
        news_items.append({
            "id": item["id"],
            "category": item["category"],
            "tag_color": item["tag_color"],
            "title": item["title"],
            "summary": item["summary"],
            "source": item["source"],
            "time": f"{stamp} IST",
        })

    return {
        "live_updates": live_updates,
        "news": news_items,
        "latest_broadcast": latest_bcasts[0] if latest_bcasts else None,
        "generated_at": now_dt.strftime("%d %b %Y, %H:%M:%S IST"),
    }
