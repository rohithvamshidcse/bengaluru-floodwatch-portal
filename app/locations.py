"""
Study area: Bengaluru Urban district, Karnataka.

40 named locations (junctions / localities) across the city, with the static
attributes the flood model needs, plus a road graph used for safe-route search.

IMPORTANT - what is real and what is approximate
------------------------------------------------
* Names and approximate coordinates are real places in Bengaluru.
* Elevation is an APPROXIMATE value (Bengaluru sits at ~900 m; valleys are lower).
  Replace it with a real DEM (SRTM / Cartosat) sample for each point if you can.
* Imperviousness, drain capacity, base blockage and hotspot level are ASSUMED values
  chosen to reflect the character of each area (dense core, IT corridor, outskirts).
  Replace them with BBMP / BWSSB data when available.
* hotspot_level: 0 = rarely reported, 1 = occasionally reported, 2 = repeatedly
  reported waterlogging (e.g. ORR / Bellandur / Mahadevapura belt, Silk Board).
  Verify against BBMP's list of flood-prone spots before quoting it.
* The road graph links each location to its nearest neighbours. It is a simplified
  network for the prototype, not the real road map (see README for using OSM).
"""
import math

# name, lat, lon, elevation_m, imperviousness, drain_capacity_mm_hr, base_blockage, hotspot_level, near_lake
RAW = [
    ("Majestic (KSR Station)",       12.9767, 77.5713, 920, 0.95, 52, 0.20, 1, 0),
    ("Shivajinagar",                 12.9857, 77.6057, 915, 0.92, 50, 0.20, 1, 0),
    ("KR Circle Underpass",          12.9763, 77.5929, 918, 0.93, 48, 0.25, 2, 0),
    ("Indiranagar",                  12.9784, 77.6408, 910, 0.85, 50, 0.15, 0, 0),
    ("Domlur",                       12.9610, 77.6387, 905, 0.85, 48, 0.15, 0, 0),
    ("Koramangala",                  12.9352, 77.6245, 890, 0.88, 42, 0.22, 2, 0),
    ("Silk Board Junction",          12.9177, 77.6233, 888, 0.92, 40, 0.25, 2, 0),
    ("Madiwala",                     12.9220, 77.6180, 888, 0.90, 42, 0.22, 1, 1),
    ("HSR Layout",                   12.9116, 77.6474, 890, 0.80, 44, 0.15, 1, 0),
    ("BTM Layout",                   12.9166, 77.6101, 890, 0.85, 44, 0.20, 1, 0),
    ("Jayanagar",                    12.9250, 77.5938, 900, 0.82, 52, 0.12, 0, 0),
    ("JP Nagar",                     12.9063, 77.5857, 895, 0.78, 48, 0.12, 0, 0),
    ("Basavanagudi",                 12.9421, 77.5758, 915, 0.85, 55, 0.10, 0, 0),
    ("Banashankari",                 12.9255, 77.5468, 905, 0.80, 48, 0.15, 0, 0),
    ("RR Nagar",                     12.9260, 77.5190, 860, 0.72, 40, 0.20, 1, 0),
    ("Kengeri",                      12.9077, 77.4838, 840, 0.60, 38, 0.20, 1, 0),
    ("Rajajinagar",                  12.9910, 77.5530, 912, 0.85, 52, 0.12, 0, 0),
    ("Malleshwaram",                 13.0035, 77.5643, 925, 0.85, 54, 0.10, 0, 0),
    ("Yeshwanthpur",                 13.0285, 77.5400, 915, 0.85, 46, 0.18, 0, 0),
    ("Peenya",                       13.0290, 77.5197, 900, 0.80, 42, 0.22, 1, 0),
    ("Jalahalli",                    13.0480, 77.5360, 905, 0.75, 42, 0.18, 0, 0),
    ("Hebbal",                       13.0358, 77.5970, 900, 0.85, 42, 0.22, 2, 1),
    ("Nagawara / Manyata",           13.0450, 77.6200, 890, 0.82, 40, 0.22, 2, 1),
    ("Hennur",                       13.0360, 77.6420, 895, 0.72, 38, 0.20, 1, 0),
    ("Banaswadi",                    13.0130, 77.6500, 903, 0.80, 44, 0.15, 0, 0),
    ("Yelahanka",                    13.1007, 77.5963, 915, 0.65, 40, 0.15, 1, 1),
    ("KR Puram",                     13.0035, 77.6960, 880, 0.82, 40, 0.22, 2, 0),
    ("Mahadevapura",                 12.9910, 77.6960, 885, 0.85, 38, 0.25, 2, 0),
    ("Marathahalli",                 12.9591, 77.6974, 888, 0.88, 38, 0.25, 2, 0),
    ("Yemalur",                      12.9585, 77.6650, 890, 0.85, 38, 0.22, 2, 1),
    ("Bellandur",                    12.9304, 77.6784, 886, 0.85, 36, 0.28, 2, 1),
    ("Sarjapur Road (Wipro Jn)",     12.9150, 77.6730, 885, 0.80, 36, 0.25, 2, 0),
    ("Varthur",                      12.9390, 77.7440, 880, 0.70, 34, 0.25, 2, 1),
    ("Whitefield",                   12.9698, 77.7500, 895, 0.78, 38, 0.22, 1, 0),
    ("ITPL / Brookefield",           12.9870, 77.7380, 890, 0.82, 38, 0.20, 1, 0),
    ("Bommanahalli",                 12.9081, 77.6309, 888, 0.85, 40, 0.22, 1, 0),
    ("Electronic City",              12.8452, 77.6602, 885, 0.78, 40, 0.15, 1, 0),
    ("Gottigere (Bannerghatta Rd)",  12.8600, 77.5900, 900, 0.65, 36, 0.18, 0, 0),
    ("Konanakunte (Kanakapura Rd)",  12.8800, 77.5700, 900, 0.68, 38, 0.18, 0, 0),
    ("Ulsoor / MG Road",             12.9756, 77.6068, 915, 0.93, 50, 0.15, 0, 1),
]

K_NEIGHBOURS = 4        # each location is linked to its 4 nearest neighbours
ROAD_CIRCUITY = 1.3     # real roads are ~30% longer than the straight line


def haversine(lat1, lon1, lat2, lon2):
    """Straight-line distance in metres between two lat/lon points."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _build():
    locs = []
    for i, r in enumerate(RAW, 1):
        locs.append(dict(
            id=f"L{i:02d}", name=r[0], lat=r[1], lon=r[2], elevation=float(r[3]),
            imperviousness=r[4], drain_capacity=float(r[5]), base_blockage=r[6],
            hotspot=int(r[7]), near_lake=int(r[8]),
        ))
    n = len(locs)
    dist = [[haversine(locs[i]["lat"], locs[i]["lon"], locs[j]["lat"], locs[j]["lon"])
             for j in range(n)] for i in range(n)]

    pairs = set()
    for i in range(n):
        near = sorted((j for j in range(n) if j != i), key=lambda j: dist[i][j])[:K_NEIGHBOURS]
        e = locs[i]["elevation"]
        enb = [locs[j]["elevation"] for j in near]
        # terrain features derived from the neighbourhood
        locs[i]["rel_elev"] = round(e - sum(enb) / len(enb), 2)                     # <0 means a local low spot
        locs[i]["upslope"] = round(sum(max(0.0, x - e) for x in enb) / len(enb), 2)  # water arriving from higher ground
        for j in near:
            pairs.add((min(i, j), max(i, j)))

    # make sure the graph is connected
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        parent[find(a)] = find(b)
    while len({find(i) for i in range(n)}) > 1:
        best = min(((dist[i][j], i, j) for i in range(n) for j in range(n)
                    if find(i) != find(j)))
        _, a, b = best
        pairs.add((min(a, b), max(a, b)))
        parent[find(a)] = find(b)

    edges = [dict(a=locs[a]["id"], b=locs[b]["id"], length=round(dist[a][b] * ROAD_CIRCUITY))
             for a, b in sorted(pairs)]
    return locs, edges


LOCATIONS, EDGES = _build()

if __name__ == "__main__":
    print(len(LOCATIONS), "locations,", len(EDGES), "road links")
    for l in LOCATIONS[:5]:
        print(l)
