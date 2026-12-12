"""
portals.py - the maths for one-sided portals. Pure functions: no file or map loading here.

A link means: leaving cell A through its side `side_a` puts you in cell B,
having come in through B's side `side_b`. A two-way portal is two links.
"""

SIDE_DIR = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}
OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}

def rot(v, r):
    """Rotate a vector r quarter turns clockwise (screen coordinates, y down)."""
    x, y = v
    for _ in range(r % 4):
        x, y = -y, x
    return x, y

def side_midpoint(cell, side):
    x, y = cell
    return {"N": (x + 0.5, y), "S": (x + 0.5, y + 1),
            "W": (x, y + 0.5), "E": (x + 1, y + 0.5)}[side]

def side_endpoints(cell, side):
    x, y = cell
    return {"N": ((x, y), (x + 1, y)), "S": ((x, y + 1), (x + 1, y + 1)),
            "W": ((x, y), (x, y + 1)), "E": ((x + 1, y), (x + 1, y + 1))}[side]

def make_portal(cell_a, side_a, cell_b, side_b):
    d_a, d_b = SIDE_DIR[side_a], SIDE_DIR[side_b]
    want = (-d_b[0], -d_b[1])             # you arrive heading opposite to the side you enter by
    r = next(k for k in range(4) if rot(d_a, k) == want)
    return {"r": r, "pa": side_midpoint(cell_a, side_a), "pb": side_midpoint(cell_b, side_b)}

def transform(portal, pt):
    """A point in A's frame -> the same point in B's frame."""
    qx, qy = rot((pt[0] - portal["pa"][0], pt[1] - portal["pa"][1]), portal["r"])
    return qx + portal["pb"][0], qy + portal["pb"][1]


def neighbor(m, x, y, side):
    """Where you end up stepping out of cell (x, y) through `side`.
    Returns (new_x, new_y, heading). Every other piece of code should ask this,
    and never add 1 to coordinates itself."""
    link = m.links.get((x, y, side))
    if link is None:
        dx, dy = SIDE_DIR[side]
        return x + dx, y + dy, side
    bx, by, bside = link
    return bx, by, OPPOSITE[bside]        # you land in B, heading away from the side you came in by



if __name__ == "__main__":
    class FakeMap:
        links = {(5, 5, "E"): (20, 8, "N")}

    p = make_portal((5, 5), "E", (20, 8), "N")
    print("quarter turns:", p["r"])
    print("exit midpoint -> entry midpoint:", transform(p, p["pa"]) == p["pb"])
    print("cell centre beyond the exit -> centre of B:", transform(p, (6.5, 5.5)) == (20.5, 8.5))
    print("normal step:", neighbor(FakeMap, 5, 5, "N"))
    print("through the portal:", neighbor(FakeMap, 5, 5, "E"))
    print("one-sided, nothing coming back:", neighbor(FakeMap, 20, 8, "N"))