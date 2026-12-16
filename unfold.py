"""unfold.py - lay a room, and everything its portals lead to, out in one frame."""
import math
from map import void, visionblockingedge, ewall
from portals import Portal, Transform, SIDE_DIR, OPPOSITE
IDENTITY = Transform()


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
            if m.edge_of(x, y, side) in visionblockingedge or (x, y, side) in m.links:
                continue
            seen.add(n)
            stack.append(n)
    return seen


def unfold(m, anchor_cell, max_depth=2):
    """Returns [(room, transform, depth), ...]: the anchor room plus every room its portals reach."""
    cache = {}

    def room_of(cell):
        if cell not in cache:
            room = frozenset(room_cells(m, cell))
            if not room:
                return room  # a solid cell: there is no room to cache
            for c in room:
                cache[c] = room
        return cache[cell]

    if m.isSightBlocked(*anchor_cell):
        print(f"the anchor cell {anchor_cell} is solid (terrain {m.get_cell(*anchor_cell)}) - start from a floor cell")
        return []
    queue, seen, instances = [(room_of(anchor_cell), IDENTITY, 0)], set(), []
    while queue:
        room, tf, depth = queue.pop(0)
        if not room:
            print("a portal leads into a solid cell - check the link")
            continue
        if (room, tf) in seen:                       # a two-way link back lands on the same transform
            continue
        seen.add((room, tf))
        instances.append((room, tf, depth))
        if depth >= max_depth:
            continue
        for (x, y) in room:
            for side in "NSEW":
                link = m.links.get((x, y, side))
                if not link:
                    continue
                bx, by, bs = link
                if m.edge_of(x, y, side) in visionblockingedge:
                    continue  # a wall or closed door on the portal side
                if m.isSightBlocked(bx, by):
                    print(f"portal {(x, y, side)} arrives in a solid cell {(bx, by)} (terrain {m.get_cell(bx, by)})")
                    continue
                portal = Portal((x, y), side, (bx, by), bs)
                queue.append((room_of((bx, by)), tf.then(portal.b_to_a()), depth + 1))
    return instances


def build(m, instances, out, max_layers=4):
    """Fill `out` (a reused Map) with every instance. Returns the instances that fitted."""
    out.chunks = {}
    out.links = {}
    owner, used = {}, []

    for n, (room, tf, depth) in enumerate(instances):
        cells = {tf.cell(c) for c in room}

        layer = 0
        while layer < max_layers:
            overlap = False
            for c in cells:
                if c in owner and owner[c] == layer:
                    overlap = True
                    break
            if not overlap:
                break
            layer+=1

        if layer >= max_layers:
            print(f"room {n} exceeds max layers {max_layers}, skipping")
            continue

        for c in cells:
            owner[c] = layer

        used.append((room, tf, depth))

        for c in cells:
            nx, ny = c
            out.set_cell(nx, ny, m.get_cell(*c))
            for side in "NSEW":
                v = m.edge_of(nx, ny, side)
                if v:
                    out.set_wall(nx, ny, tf.side(side), v)
    exits = set()  # portal doorways, in the unfolded frame
    for room, tf, depth in used:
        for (x, y) in room:
            for side in "NSEW":
                if (x, y, side) in m.links:
                    exits.add((tf.cell((x, y)), tf.side(side)))

    for (cx, cy), n in owner.items():
        for side, (dx, dy) in SIDE_DIR.items():
            nb = (cx + dx, cy + dy)
            if owner.get(nb, n) == n:  # not owned, or the same room instance
                continue
            if ((cx, cy), side) in exits or (nb, OPPOSITE[side]) in exits:
                continue  # the doorway itself stays open
            if out.edge_of(cx, cy, side) not in visionblockingedge:
                out.set_wall(cx, cy, side, ewall)
    for room, tf, depth in used:                    # second pass: the wall cells around each room
        for (x, y) in room:
            for dx, dy in SIDE_DIR.values():
                nb = (x + dx, y + dy)
                if nb in room or m.get_cell(*nb) == void:
                    continue
                c = tf.cell(nb)
                if c not in owner and out.get_cell(*c) == void:
                    out.set_cell(c[0], c[1], m.get_cell(*nb))
    return used