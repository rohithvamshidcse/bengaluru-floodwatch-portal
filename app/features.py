"""
Shared feature definitions used by data generation, training and the web app.
"""
import numpy as np
import pandas as pd

CLASS_NAMES = ["Low", "Medium", "High", "Critical"]

# Columns the ML model sees (the same list is used everywhere)
FEATURES = [
    "elevation",       # m above sea level (approx.)
    "rel_elev",        # elevation minus mean of neighbours (negative = local low spot)
    "upslope",         # mean height of higher neighbours above this point (water inflow)
    "imperviousness",  # 0..1 share of concrete / paved surface
    "drain_capacity",  # mm/hr the local drain can carry when clear
    "blockage",        # 0..1 share of the drain currently blocked (silt / garbage)
    "hotspot",         # 0..2 how often this spot has been reported waterlogged
    "near_lake",       # 1 if next to a lake / valley that can back up
    "rain_now",        # mm/hr right now
    "rain_prev1",      # mm/hr one hour ago
    "rain_sum3h",      # mm in the last 3 hours
    "rain_24h",        # mm in the last 24 hours
    "trend",           # rain_now - rain_prev1 (positive = intensifying)
    "lead_h",          # forecast lead time in hours (0 = now ... 3)
]

FRIENDLY = {
    "elevation": "Elevation",
    "rel_elev": "Local low spot (relative elevation)",
    "upslope": "Inflow from higher ground",
    "imperviousness": "Concrete / paved share",
    "drain_capacity": "Drain capacity",
    "blockage": "Drain blockage",
    "hotspot": "Past waterlogging history",
    "near_lake": "Next to lake / valley",
    "rain_now": "Current rainfall",
    "rain_prev1": "Rainfall 1 hr ago",
    "rain_sum3h": "Rainfall last 3 hrs",
    "rain_24h": "Rainfall last 24 hrs",
    "trend": "Rain trend",
    "lead_h": "Forecast lead time",
}

# How the "trend" selector in the dashboard maps to rainfall one hour ago
TREND_RATIO = {"increasing": 0.6, "steady": 1.0, "decreasing": 1.5}


# --------------------------------------------------------------------------------------
# Rule-based baseline (the formula from the first prototype)
# --------------------------------------------------------------------------------------
def formula_score(df):
    """risk = runoff x terrain factor / effective drain capacity (uses current rain only)."""
    terrain = 1 + 0.5 * np.clip(-df["rel_elev"] / 15.0, 0, 1)
    eff_cap = df["drain_capacity"] * (1 - df["blockage"])
    return df["rain_now"] * df["imperviousness"] * terrain / eff_cap


def fit_thresholds(score, y):
    """Calibrate the formula's class boundaries on the training data (quantile matching),
    so the baseline is a fair opponent for the ML model, not a straw man."""
    freqs = np.bincount(np.asarray(y, dtype=int), minlength=4) / len(y)
    cum = np.cumsum(freqs)[:3]
    return [float(t) for t in np.quantile(np.asarray(score), cum)]


def apply_thresholds(score, thresholds):
    return np.digitize(np.asarray(score), thresholds)


# --------------------------------------------------------------------------------------
# Build the model input for the dashboard
# --------------------------------------------------------------------------------------
def build_frame(locations, rain_now, trend, rain_24h, lead_h, extra_blockage=0.0):
    ratio = TREND_RATIO.get(trend, 1.0)
    prev1 = rain_now * ratio
    prev2 = prev1 * ratio
    sum3 = rain_now + prev1 + prev2
    rows = []
    for loc in locations:
        rows.append({
            "id": loc["id"], "name": loc["name"],
            "elevation": loc["elevation"], "rel_elev": loc["rel_elev"], "upslope": loc["upslope"],
            "imperviousness": loc["imperviousness"], "drain_capacity": loc["drain_capacity"],
            "blockage": float(np.clip(loc["base_blockage"] + extra_blockage, 0, 0.95)),
            "hotspot": loc["hotspot"], "near_lake": loc["near_lake"],
            "rain_now": rain_now, "rain_prev1": prev1, "rain_sum3h": sum3,
            "rain_24h": max(rain_24h, sum3), "trend": rain_now - prev1, "lead_h": lead_h,
        })
    return pd.DataFrame(rows)
