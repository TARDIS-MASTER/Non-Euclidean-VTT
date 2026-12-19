"""
Map.py, the controller for the matrix based grid.

The format is a 16x16 matrix,
"""
__author__ = "Joshua Martin"

import heapq

import numpy as np
import json
import os
from portals import neighbor, abs_to_chunk_local, chunk_local_to_abs

from helpers import *

chunksize = 16

# Terrain designations
walkable, wall, diff, void, water = 0, 1, 2, 255, 3

blocked = [wall, void, water]
visionblocking = [wall, void]
#Edge designations

none, ewall, edoor, edooropen, window = 0, 1, 2, 3, 4

blockededge = [ewall, edoor, window]
visionblockingedge = [ewall, edoor]

DIRECTIONS = {
    "N": (0, -1),
    "S": (0, 1),
    "W": (-1, 0),
    "E": (1, 0),
}


class Map:
    def __init__(self):
        # (chunk_x, chunk_y) -> {"terrain": array, "north": array, "west": array}
        self.chunks = {}
        self.version = 0
        # (cx, cy, lx, ly, side) -> (bcx, bcy, blx, bly, bside)
        self.links = {}
    # ---- co ordinates ----
    @staticmethod
    def split(x, y):
        return (x // chunksize, y // chunksize), (x % chunksize, y % chunksize)

    def _new_chunk(self):
        return {
            "terrain": np.full((chunksize, chunksize), void, dtype=np.uint8),
            "north": np.zeros((chunksize, chunksize), dtype=np.uint8),
            "west": np.zeros((chunksize, chunksize), dtype=np.uint8),
        }
    # ---- terrain -----
    def get_cell(self,x,y):
        (cx, cy), (lx, ly) = self.split(x,y)
        chunk = self.chunks.get((cx, cy))
        if chunk is None:
            return void
        return int(chunk["terrain"][ly,lx])

    def set_cell(self,x,y,val):
        (cx, cy), (lx, ly) = self.split(x,y)
        if (cx, cy) not in self.chunks:
            self.chunks[(cx, cy)] = self._new_chunk()
        self.chunks[(cx, cy)]["terrain"][ly,lx] = val
        self.version += 1

    # --- edges ---
    # layer is "north" or "west": the edge at the top or left side of the cell (x,y)
    def get_edge(self, layer, x,y):
        (cx, cy), (lx, ly) = self.split(x,y)
        chunk = self.chunks.get((cx, cy))
        if chunk is None:
            return none
        return int(chunk[layer][ly,lx])

    def set_edge(self,layer,x,y,val):
        (cx, cy), (lx, ly) = self.split(x,y)
        if (cx, cy) not in self.chunks:
            self.chunks[(cx, cy)] = self._new_chunk()
        self.chunks[(cx, cy)][layer][ly,lx] = val
        self.version += 1

    def edge_of(self,x,y,side):
        """Edge value on the given side of a cell (x,y). reads one stored copy."""
        if side == "N":
            return self.get_edge("north", x,y)
        if side == "W":
            return self.get_edge("west", x,y)
        if side == "S":
            return self.get_edge("north", x,y+1)
        if side == "E":
            return self.get_edge("west", x+1,y)

    def set_wall(self,x,y, side, value=ewall):
        if side == "N":
            self.set_edge("north", x,y,value)
        if side == "W":
            self.set_edge("west", x,y,value)
        if side == "S":
            self.set_edge("north", x,y+1, value)
        if side == "E":
            self.set_edge("west", x+1,y, value)

    # ---- the following function is used by everything else -----
    def is_blocked(self,x,y,side):
        nx, ny, _ = neighbor(self, x, y, side)
        target = self.get_cell(nx, ny)
        if target in blocked:
            return True # void water and wall cells blocked
        cx, cy, lx, ly = abs_to_chunk_local(x, y)
        if (cx, cy, lx, ly, side) in self.links:
            return False # a portal link opens the passage regardless of the edge
        return self.edge_of(x, y, side) in blockededge

    def movement_cost(self, x, y, side):
        """Movement cost to step out of (x, y) through `side`, following portals.
        Returns None if the step is blocked. walkable=1, difficult terrain=2."""
        if self.is_blocked(x, y, side):
            return None
        nx, ny, _ = neighbor(self, x, y, side)
        t = self.get_cell(nx, ny)
        return 2 if t == diff else 1

    # ---- FOV math----
    def get_cellCenter(self, x, y):
        return (x + 0.5, y + 0.5)

    def get_cellCorner(self, x, y):
        return [(x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1)]

    def isSightBlocked(self,x,y):
        return self.get_cell(x,y) in visionblocking

    def shadowblockers(self,vx,vy,radius):
        """Sight blockers within `radius` cells of cell (vx, vy).
         Returns (cells, segments):
           cells    - list of (x, y) sight-blocking cells that touch see-through space
           segments - list of ((x1, y1), (x2, y2)) opaque edge walls, in grid units
         """
        cells = []
        segments = []
        for y in range(vy-radius, vy+radius+1):
            for x in range(vx-radius, vx+radius+1):
                if (x,y) == (vx,vy):
                    continue

                if self.isSightBlocked(x,y):
                    #skip cells buried in walls
                    exposed = any(
                        not self.isSightBlocked(x+dx,y+dy) for dx,dy in ((1,0),(-1,0),(0,1),(0,-1))
                    )
                    if exposed:
                        cells.append((x,y))
                else:
                    # edge walls only matter between two see-through cells;
                    # next to a blocking cell, that cell already casts the shadow
                    edge = self.get_edge("north", x, y)
                    if edge in visionblockingedge and not self.isSightBlocked(x, y - 1):
                        segments.append(((x, y), (x + 1, y), edge))

                    edge = self.get_edge("west", x, y)
                    if edge in visionblockingedge and not self.isSightBlocked(x - 1, y):
                        segments.append(((x, y), (x, y + 1), edge))

        return cells, segments

    def merged_segments(self, vx, vy, radius):
        """vx, vy: viewer's cell. Returns a list of (a, b, kind, into).
        kind: "wall" or "void" (cell faces), or an edge value (thin edge walls).
        into: direction pointing into the solid cell, or None for thin edge walls."""
        groups = {}  # (orientation, line, kind, into) -> positions along the line

        # horizontal lines: line y sits between row y-1 (above) and row y (below)
        for y in range(vy - radius, vy + radius + 2):
            for x in range(vx - radius, vx + radius + 1):
                above = self.isSightBlocked(x, y - 1)
                below = self.isSightBlocked(x, y)

                if above != below:  # a cell face
                    if below:  # solid below, face looks up
                        if vy >= y:
                            continue  # back face
                        solid, into = (x, y), (0, 1)
                    else:  # solid above, face looks down
                        if vy < y:
                            continue  # back face
                        solid, into = (x, y - 1), (0, -1)
                    kind = "void" if self.get_cell(*solid) == void else "wall"
                    groups.setdefault(("H", y, kind, into), []).append(x)

                elif not above:  # both open: maybe a thin edge wall
                    edge = self.get_edge("north", x, y)
                    if edge in visionblockingedge:
                        groups.setdefault(("H", y, edge, None), []).append(x)

        # vertical lines: line x sits between column x-1 (left) and column x (right)
        for x in range(vx - radius, vx + radius + 2):
            for y in range(vy - radius, vy + radius + 1):
                left = self.isSightBlocked(x - 1, y)
                right = self.isSightBlocked(x, y)

                if left != right:  # a cell face
                    if right:  # solid right, face looks left
                        if vx >= x:
                            continue  # back face
                        solid, into = (x, y), (1, 0)
                    else:  # solid left, face looks right
                        if vx < x:
                            continue  # back face
                        solid, into = (x - 1, y), (-1, 0)
                    kind = "void" if self.get_cell(*solid) == void else "wall"
                    groups.setdefault(("V", x, kind, into), []).append(y)

                elif not left:  # both open: maybe a thin edge wall
                    edge = self.get_edge("west", x, y)
                    if edge in visionblockingedge:
                        groups.setdefault(("V", x, edge, None), []).append(y)

        # join touching pieces into long segments
        segments = []
        for (orient, line, kind, into), positions in groups.items():
            for start, end in runs(positions):
                if orient == "H":
                    a, b = (start, line), (end, line)
                else:
                    a, b = (line, start), (line, end)
                segments.append((a, b, kind, into))
        return segments



    # pathfinding
    def findpath(self, start, end, budget=None):
        """Dijkstra over the cell graph. Every step goes through Map.neighbor(),
        so portal links are followed automatically. Terrain cost: walkable 1,
        difficult terrain 2. `budget` caps the accumulated cost (used for range
        highlights and click-to-move range checks).

        Returns the path as a list of (x, y) cells from start to end inclusive,
        or None when end is unreachable or beyond budget."""
        sx, sy = start
        ex, ey = end
        if (sx, sy) == (ex, ey):
            return [start]
        if self.get_cell(ex, ey) in blocked:
            return None

        def step_cost(x, y):
            t = self.get_cell(x, y)
            return 2 if t == diff else 1

        dist = {(sx, sy): 0}
        prev = {}
        heap = [(0, sx, sy)]
        while heap:
            d, x, y = heapq.heappop(heap)
            if d != dist.get((x, y)):
                continue
            if (x, y) == (ex, ey):
                break
            if budget is not None and d >= budget:
                continue
            for side in ("N", "S", "E", "W"):
                if self.is_blocked(x, y, side):
                    continue
                nx, ny, _ = neighbor(self, x, y, side)
                nd = d + step_cost(nx, ny)
                if budget is not None and nd > budget:
                    continue
                if nd < dist.get((nx, ny), float("inf")):
                    dist[(nx, ny)] = nd
                    prev[(nx, ny)] = (x, y)
                    heapq.heappush(heap, (nd, nx, ny))

        if (ex, ey) not in prev:
            return None
        path = []
        cur = (ex, ey)
        while cur != (sx, sy):
            path.append(cur)
            cur = prev[cur]
        path.append((sx, sy))
        path.reverse()
        return path

    def reachable(self, start, budget):
        """Cells reachable from `start` within movement cost `budget`
        (start itself excluded). Portal steps count normally."""
        if budget < 1:
            return set()
        sx, sy = start

        def step_cost(x, y):
            t = self.get_cell(x, y)
            return 2 if t == diff else 1

        dist = {(sx, sy): 0}
        heap = [(0, sx, sy)]
        while heap:
            d, x, y = heapq.heappop(heap)
            if d != dist.get((x, y)):
                continue
            if d >= budget:
                continue
            for side in ("N", "S", "E", "W"):
                if self.is_blocked(x, y, side):
                    continue
                nx, ny, _ = neighbor(self, x, y, side)
                nd = d + step_cost(nx, ny)
                if nd > budget:
                    continue
                if nd < dist.get((nx, ny), float("inf")):
                    dist[(nx, ny)] = nd
                    heapq.heappush(heap, (nd, nx, ny))
        return {c for c in dist if c != (sx, sy)}


    #--- Portals ---
    def add_link(self, x, y, side, bx, by, bside, two_way=True):
        cx, cy, lx, ly = abs_to_chunk_local(x, y)
        bcx, bcy, blx, bly = abs_to_chunk_local(bx, by)
        self.links[(cx, cy, lx, ly, side)] = (bcx, bcy, blx, bly, bside)
        if two_way:
            self.links[(bcx, bcy, blx, bly, bside)] = (cx, cy, lx, ly, side)
        self.version += 1

    def remove_link(self, x, y, side):
        cx, cy, lx, ly = abs_to_chunk_local(x, y)
        dest = self.links.pop((cx, cy, lx, ly, side), None)
        if dest is None:
            return
        # dest is (bcx, bcy, blx, bly, bside)
        if self.links.get(dest) == (cx, cy, lx, ly, side):  # take the partner too, but only if it points back
            del self.links[dest]
        self.version += 1

    def side_endpoints(cell, side):
        x, y = cell
        return {"N": ((x, y), (x + 1, y)), "S": ((x, y + 1), (x + 1, y + 1)),
                "W": ((x, y), (x, y + 1)), "E": ((x + 1, y), (x + 1, y + 1))}[side]


    #--- saving ---
    def save(self, filename):
        data = {}
        for (cx, cy), chunk in self.chunks.items():
            empty = (
            (chunk["terrain"] == void).all()
            and not chunk["north"].any()
            and not chunk["west"].any()
            )
            if empty:
                continue # dont save empty chunks, waste of space
            data[f"{cx},{cy}"] = {k: v.tolist() for k, v in chunk.items()}
        # New format: [cx, cy, lx, ly, side, bcx, bcy, blx, bly, bside] (10 ints)
        links_data = [
            [cx, cy, lx, ly, side, *dest]
            for (cx, cy, lx, ly, side), dest in self.links.items()
        ]
        writeJsonAtomically(filename, {"chunks": data, "links": links_data})

    def load(self, filename):

        print("loading", filename)
        with open(filename) as f:
            raw = json.load(f)
            data = raw["chunks"]

            self.chunks = {}
            for key, chunk in data.items():
                cx, cy = (int(n) for n in key.split(","))
                self.chunks[(cx, cy)] = {
                    k: np.array(v, dtype=np.uint8) for k, v in chunk.items()
                }

            self.links = {}
            for link in raw.get("links", []):
                if len(link) == 6:
                    # Old format: [x, y, side, bx, by, bside] (absolute coords)
                    x, y, s, bx, by, bs = link
                    cx, cy, lx, ly = abs_to_chunk_local(x, y)
                    bcx, bcy, blx, bly = abs_to_chunk_local(bx, by)
                    self.links[(cx, cy, lx, ly, s)] = (bcx, bcy, blx, bly, bs)
                elif len(link) == 10:
                    # New format: [cx, cy, lx, ly, side, bcx, bcy, blx, bly, bside]
                    cx, cy, lx, ly, s, bcx, bcy, blx, bly, bs = link
                    self.links[(cx, cy, lx, ly, s)] = (bcx, bcy, blx, bly, bs)
                else:
                    print(f"WARNING: Unknown link format length {len(link)}: {link}")
        self.version += 1





if __name__ == "__main__":
    m = Map()

    for y in range(4):
        for x in range(14, 20):
            m.set_cell(x,y, walkable)

    m.set_wall(16, 1, "E")

    print(m.is_blocked(15, 1, "E"))          # False: open floor
    print(m.is_blocked(16, 1, "E"))          # True: the wall
    print(m.is_blocked(17, 1, "W"))          # True: same wall from the other side
    print(m.is_blocked(14, 0, "N"))          # True: void above the room
    print(len(m.chunks), "chunks")