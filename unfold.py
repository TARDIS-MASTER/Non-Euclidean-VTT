"""unfold.py - lay a room, and everything its portals lead to, out in one frame."""
import math
from map import void, visionblockingedge, ewall
from portals import Portal, Transform, SIDE_DIR, OPPOSITE, abs_to_chunk_local
IDENTITY = Transform()

def ray_clear(m, start, end, chain):
    """Walk a straight line cell by cell, passing through the chain's portals in order."""
    (x0, y0), (x1, y1) = start, end
    cx, cy = math.floor(x0), math.floor(y0)
    dx, dy = x1 - x0, y1 - y0
    tdx = abs(1 / dx) if dx else math.inf
    tdy = abs(1 / dy) if dy else math.inf
    tx = (cx + 1 - x0 if dx > 0 else x0 - cx) * tdx if dx else math.inf
    ty = (cy + 1 - y0 if dy > 0 else y0 - cy) * tdy if dy else math.inf
    i = 0
    for _ in range(abs(math.floor(x1) - cx) + abs(math.floor(y1) - cy)):
        if tx < ty:
            side, nxt, tx = ("E" if dx > 0 else "W"), (cx + (1 if dx > 0 else -1), cy), tx + tdx
        else:
            side, nxt, ty = ("S" if dy > 0 else "N"), (cx, cy + (1 if dy > 0 else -1)), ty + tdy
        lookup, tf, exits = chain[i]
        real = lookup.get((cx, cy))
        if real is None:
            return False
        rside = next(s for s in "NSEW" if tf.side(s) == side)
        if (real, rside) in exits:
            i += 1                                   # through the next portal
        else:
            chx, chy, lx, ly = abs_to_chunk_local(*real)
            if (m.edge_of(*real, rside) in visionblockingedge
                    or (chx, chy, lx, ly, rside) in m.links or nxt not in lookup):
                return False
        cx, cy = nxt
    return i == len(chain) - 1 and (cx, cy) in chain[i][0]


def room_cells(m, start):
    """Everything sight-connected to start, not crossing walls, closed doors or portal sides."""
    if m.isSightBlocked(*start):
        return set()  # a wall or void cell is not part of any room
    seen, stack = {start}, [start]
    while stack:
        x, y = stack.pop()
        for side, (dx, dy) in SIDE_DIR.items():
            n = (x + dx, y + dy)
            if n in seen or m.isSightBlocked(*n):
                continue
            cx, cy, lx, ly = abs_to_chunk_local(x, y)
            if m.edge_of(x, y, side) in visionblockingedge or (cx, cy, lx, ly, side) in m.links:
                continue
            seen.add(n)
            stack.append(n)
    return seen

EYES = [(.5,.5), (.2,.2), (.8,.2), (.2,.8), (.8,.8)]
T = (.02, .25, .5, .75, .98)
EDGE_POINTS = {"N": [(t, .05) for t in T], "S": [(t, .95) for t in T],
               "W": [(.05, t) for t in T], "E": [(.95, t) for t in T]}


def can_see(m, viewer, cell, points, path):
    """True if any eye point has a clear ray to any point in the cell."""
    return any(ray_clear(m, (viewer[0] + ex, viewer[1] + ey),
                         (cell[0] + px, cell[1] + py), path)
               for ex, ey in EYES for px, py in points)


def unfold(m, anchor_cell, max_depth=2, viewer=None, paths=None):
    """Returns [(room, transform, depth), ...]: the anchor room plus every room seen through portals."""
    cache = {}

    def room_of(cell):
        if cell not in cache:
            room = frozenset(room_cells(m, cell))
            if not room:
                return room
            for c in room:
                cache[c] = room
        return cache[cell]

    if m.isSightBlocked(*anchor_cell):
        print(f"the anchor cell {anchor_cell} is solid - start from a floor cell")
        return []

    queue, seen, instances = [(room_of(anchor_cell), IDENTITY, 0, ())], set(), []
    while queue:
        room, tf, depth, chain = queue.pop(0)
        if not room:
            print("a portal leads into a solid cell - check the link")
            continue
        if (room, tf) in seen:
            continue
        seen.add((room, tf))
        instances.append((room, tf, depth))

        here = {tf.cell(c): c for c in room}
        path = chain + ((here, tf, set()),)
        if paths is not None:
            paths[(room, tf)] = path
        if depth >= max_depth:
            continue

        onward = {}  # (room, transform) -> portal sides leading there
        for (x, y) in room:
            for side in "NSEW":
                cx, cy, lx, ly = abs_to_chunk_local(x, y)
                link = m.links.get((cx, cy, lx, ly, side))
                if not link:
                    continue
                bcx, bcy, blx, bly, bs = link
                bx, by = bcx * 16 + blx, bcy * 16 + bly
                if m.edge_of(x, y, side) in visionblockingedge:
                    continue
                if m.isSightBlocked(bx, by):
                    print(f"portal {(x, y, side)} arrives in a solid cell {(bx, by)}")
                    continue
                if viewer and not can_see(m, viewer, tf.cell((x, y)),
                                          EDGE_POINTS[tf.side(side)], path):
                    continue
                portal = Portal((x, y), side, (bx, by), bs)
                dest = (room_of((bx, by)), tf.then(portal.b_to_a()))
                onward.setdefault(dest, set()).add(((x, y), side))

        # outside the x, y and side loops
        for (next_room, next_tf), exits in onward.items():
            queue.append((next_room, next_tf, depth + 1, chain + ((here, tf, exits),)))
    return instances


def build(m, instances, out, paths=None, viewer=None):
    out.chunks = {}
    out.links = {}

    # which rooms want each displayed cell?
    wanted = {}
    for n, (room, tf, depth) in enumerate(instances):
        for c in room:
            wanted.setdefault(tf.cell(c), []).append((depth, n, c))

    # one winner per cell: visible first, then shallowest
    claim = {}
    for d, options in wanted.items():
        options.sort()
        best = options[0]
        if len(options) > 1 and viewer and paths:
            for option in options:
                room, tf, _ = instances[option[1]]
                if can_see(m, viewer, d, EYES, paths[(room, tf)]):
                    best = option
                    break
        claim[d] = best

    used = []
    for n, (room, tf, depth) in enumerate(instances):
        owned = frozenset(c for c in room if claim[tf.cell(c)][1] == n)
        if owned:
            used.append((owned, tf, depth))

    owner = {}
    for d, (_, n, c) in claim.items():
        owner[d] = n
        tf = instances[n][1]
        out.set_cell(*d, m.get_cell(*c))
        for side in "NSEW":
            v = m.edge_of(*c, side)
            if v:
                out.set_wall(*d, tf.side(side), v)

    exits = set()  # portal doorways, in the unfolded frame
    for room, tf, depth in used:
        for (x, y) in room:
            for side in "NSEW":
                cx, cy, lx, ly = abs_to_chunk_local(x, y)
                if (cx, cy, lx, ly, side) in m.links:
                    exits.add((tf.cell((x, y)), tf.side(side)))

    for (cx, cy), n in owner.items():
        for side, (dx, dy) in SIDE_DIR.items():
            nb = (cx + dx, cy + dy)
            if owner.get(nb, n) == n:
                continue
            if ((cx, cy), side) in exits or (nb, OPPOSITE[side]) in exits:
                continue
            if out.edge_of(cx, cy, side) not in visionblockingedge:
                out.set_wall(cx, cy, side, ewall)

    for room, tf, depth in used:  # the wall cells around each room
        for (x, y) in room:
            for dx, dy in SIDE_DIR.values():
                nb = (x + dx, y + dy)
                if nb in room or m.get_cell(*nb) == void:
                    continue
                c = tf.cell(nb)
                if c not in owner and out.get_cell(*c) == void:
                    out.set_cell(c[0], c[1], m.get_cell(*nb))
    return used