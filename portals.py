"""
portals.py - the maths for one-sided two way portals . Pure functions: no file or map loading here.

A link means: leaving cell A through its side `side_a` puts you in cell B,
having come in through B's side `side_b`. A two-way portal is two links.
"""
import math
from dataclasses import dataclass

chunksize = 16  # avoid circular import with map.py


SIDE_DIR = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}
OPPOSITE = {"N": "S", "S": "N", "E": "W", "W": "E"}


# ---- Chunk / Local coordinate conversion ----
def abs_to_chunk_local(x, y):
    """Convert absolute (x, y) to (chunk_x, chunk_y, local_x, local_y)."""
    cx, cy = x // chunksize, y // chunksize
    lx, ly = x % chunksize, y % chunksize
    return cx, cy, lx, ly


def chunk_local_to_abs(cx, cy, lx, ly):
    """Convert (chunk_x, chunk_y, local_x, local_y) to absolute (x, y)."""
    return cx * chunksize + lx, cy * chunksize + ly


def link_key(x, y, side):
    """Key for Map.links: (cx, cy, lx, ly, side) from absolute coords."""
    cx, cy, lx, ly = abs_to_chunk_local(x, y)
    return (cx, cy, lx, ly, side)


def link_key_from_parts(cx, cy, lx, ly, side):
    """Key for Map.links from chunk/local parts."""
    return (cx, cy, lx, ly, side)


def link_dest(key):
    """Resolve a link key to absolute (bx, by, bside)."""
    cx, cy, lx, ly, side = key
    # This is a placeholder; actual resolution happens in Map.neighbor()
    # because we need the Map to get the destination chunk/local.
    raise NotImplementedError("Use Map.neighbor() instead")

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


def neighbor(m, x, y, side):
    """Where you end up stepping out of cell (x, y) through `side`.
    Returns (new_x, new_y, heading). Every other piece of code should ask this,
    and never add 1 to coordinates itself."""
    cx, cy, lx, ly = abs_to_chunk_local(x, y)
    link = m.links.get((cx, cy, lx, ly, side))
    if link is None:
        dx, dy = SIDE_DIR[side]
        return x + dx, y + dy, side
    bcx, bcy, blx, bly, bside = link
    bx, by = chunk_local_to_abs(bcx, bcy, blx, bly)
    return bx, by, OPPOSITE[bside]        # you land in B, heading away from the side you came in by

DIR_TO_SIDE = {v: k for k, v in SIDE_DIR.items()}

@dataclass(frozen=True)
class Transform:
    """p' = rot(p, r) + (tx, ty). Frozen, so it can go in sets and be compared."""
    r: int = 0
    tx: float = 0
    ty: float = 0

    def point(self, p):
        x, y = rot(p, self.r)
        return x + self.tx, y + self.ty

    def cell(self, c):
        x, y = self.point((c[0] + 0.5, c[1] + 0.5))
        return math.floor(x), math.floor(y)

    def side(self, s):
        return DIR_TO_SIDE[rot(SIDE_DIR[s], self.r)]

    def then(self, child):                    # self is the parent frame
        x, y = rot((child.tx, child.ty), self.r)
        return Transform((self.r + child.r) % 4, x + self.tx, y + self.ty)


@dataclass(frozen=True)
class Portal:
    a_cell: tuple
    a_side: str
    b_cell: tuple
    b_side: str

    @property
    def pa(self): return side_midpoint(self.a_cell, self.a_side)
    @property
    def pb(self): return side_midpoint(self.b_cell, self.b_side)
    @property
    def r(self):
        want = tuple(-v for v in SIDE_DIR[self.b_side])
        return next(k for k in range(4) if rot(SIDE_DIR[self.a_side], k) == want)

    def a_to_b(self, pt):                     # what `transform` did
        qx, qy = rot((pt[0] - self.pa[0], pt[1] - self.pa[1]), self.r)
        return qx + self.pb[0], qy + self.pb[1]

    def b_to_a(self):                         # what `portal_inverse` did, now a Transform
        inv = (-self.r) % 4
        bx, by = rot(self.pb, inv)
        return Transform(inv, self.pa[0] - bx, self.pa[1] - by)

if __name__ == "__main__":
    class FakeMap:
        # New format: (cx, cy, lx, ly, side) -> (bcx, bcy, blx, bly, bside)
        # (5,5) -> chunk (0,0), local (5,5); (20,8) -> chunk (1,0), local (4,8)
        # Two-way portal needs both directions
        links = {
            (0, 0, 5, 5, "E"): (1, 0, 4, 8, "N"),
            (1, 0, 4, 8, "N"): (0, 0, 5, 5, "E"),
        }


    p = Portal((5, 5), "E", (20, 8), "N")
    print("quarter turns:", p.r)  # 1
    print("exit midpoint -> entry midpoint:", p.a_to_b(p.pa) == p.pb)
    print("cell centre beyond the exit -> centre of B:", p.a_to_b((6.5, 5.5)) == (20.5, 8.5))
    print("portal then its reverse is the identity:",
          p.b_to_a().then(Portal((20, 8), "N", (5, 5), "E").b_to_a()) == Transform())

    # Test neighbor with new format
    m = FakeMap()
    print("neighbor(5,5,E) ->", neighbor(m, 5, 5, "E"))  # should be (20, 8, "S")
    print("neighbor(20,8,N) ->", neighbor(m, 20, 8, "N"))  # should be (5, 5, "W")