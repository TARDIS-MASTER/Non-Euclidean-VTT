"""
stamps.py - copy, transform and paste rectangular regions of the map.

A region w cells wide and h cells tall is held as three matrices:
    T  terrain      shape (h,   w)
    N  north edges  shape (h+1, w)     includes the line under the bottom row
    W  west edges   shape (h,   w+1)   includes the line right of the last column

A quarter turn turns horizontal lines into vertical ones, so rotating swaps
the roles of N and W. Flips don't swap anything.

Portal links are also copied: (T, N, W, portal_links) where portal_links is a list of
dicts with keys: src_lx, src_ly, src_side, dest_type, dest_data
  dest_type: "internal" or "external"
  if internal: dest_lx, dest_ly, dest_side (relative to stamp origin)
  if external: dest_cx, dest_cy, dest_lx, dest_ly, dest_side (absolute chunk/local)
"""
import numpy as np
from map import void
from portals import abs_to_chunk_local, chunk_local_to_abs


def copy_region(m, x0, y0, x1, y1):
    """Copy the cells x0..x1, y0..y1 (inclusive), their edge lines, and portal links.
    
    Returns (T, N, W, portal_links) where portal_links is a list of dicts:
      - src_lx, src_ly, src_side: source position relative to (x0, y0)
      - dest_type: "internal" or "external"
      - if internal: dest_lx, dest_ly, dest_side (relative to stamp origin)
      - if external: dest_cx, dest_cy, dest_lx, dest_ly, dest_side (absolute chunk/local)
    """
    w, h = x1 - x0 + 1, y1 - y0 + 1
    T = np.full((h, w), void, np.uint8)
    N = np.zeros((h + 1, w), np.uint8)
    W = np.zeros((h, w + 1), np.uint8)
    for j in range(h):
        for i in range(w):
            T[j, i] = m.get_cell(x0 + i, y0 + j)
    for j in range(h + 1):
        for i in range(w):
            N[j, i] = m.get_edge("north", x0 + i, y0 + j)
    for j in range(h):
        for i in range(w + 1):
            W[j, i] = m.get_edge("west", x0 + i, y0 + j)

    # Copy portal links where source is in the region
    portal_links = []
    # Region bounds in absolute coords
    x_min, x_max = x0, x1
    y_min, y_max = y0, y1
    
    for (cx, cy, lx, ly, side), (dcx, dcy, dlx, dly, dside) in m.links.items():
        # Convert source to absolute
        sx, sy = chunk_local_to_abs(cx, cy, lx, ly)
        if x_min <= sx <= x_max and y_min <= sy <= y_max:
            # Source is in region - copy this link
            src_lx, src_ly = sx - x0, sy - y0
            
            # Check if dest is also in region
            dx, dy = chunk_local_to_abs(dcx, dcy, dlx, dly)
            if x_min <= dx <= x_max and y_min <= dy <= y_max:
                # Internal portal - both ends in region
                dest_lx, dest_ly = dx - x0, dy - y0
                portal_links.append({
                    "src_lx": src_lx, "src_ly": src_ly, "src_side": side,
                    "dest_type": "internal",
                    "dest_lx": dest_lx, "dest_ly": dest_ly, "dest_side": dside,
                })
            else:
                # External portal - dest stays at original absolute position
                portal_links.append({
                    "src_lx": src_lx, "src_ly": src_ly, "src_side": side,
                    "dest_type": "external",
                    "dest_cx": dcx, "dest_cy": dcy, "dest_lx": dlx, "dest_ly": dly, "dest_side": dside,
                })
    
    return T, N, W, portal_links


def paste_stamp(m, stamp, x0, y0):
    """Write a stamp into the map with its top-left cell at (x0, y0).
    
    Stamp can be (T, N, W) or (T, N, W, portal_links).
    """
    if len(stamp) == 4:
        T, N, W, portal_links = stamp
    else:
        T, N, W = stamp
        portal_links = []
    
    h, w = T.shape
    for j in range(h):
        for i in range(w):
            m.set_cell(x0 + i, y0 + j, int(T[j, i]))
    for j in range(h + 1):
        for i in range(w):
            m.set_edge("north", x0 + i, y0 + j, int(N[j, i]))
    for j in range(h):
        for i in range(w + 1):
            m.set_edge("west", x0 + i, y0 + j, int(W[j, i]))

    # Restore portal links
    for link in portal_links:
        src_lx, src_ly = link["src_lx"], link["src_ly"]
        src_side = link["src_side"]
        sx, sy = x0 + src_lx, y0 + src_ly
        
        if link["dest_type"] == "internal":
            dest_lx, dest_ly = link["dest_lx"], link["dest_ly"]
            dest_side = link["dest_side"]
            dx, dy = x0 + dest_lx, y0 + dest_ly
            m.add_link(sx, sy, src_side, dx, dy, dest_side, two_way=True)
        else:  # external
            dcx, dcy = link["dest_cx"], link["dest_cy"]
            dlx, dly = link["dest_lx"], link["dest_ly"]
            dest_side = link["dest_side"]
            dx, dy = chunk_local_to_abs(dcx, dcy, dlx, dly)
            m.add_link(sx, sy, src_side, dx, dy, dest_side, two_way=True)


def clear_region(m, x0, y0, x1, y1):
    """Wipe a region back to void with no edges."""
    w, h = x1 - x0 + 1, y1 - y0 + 1
    empty = (np.full((h, w), void, np.uint8),
             np.zeros((h + 1, w), np.uint8),
             np.zeros((h, w + 1), np.uint8))
    paste_stamp(m, empty, x0, y0)          # an empty stamp pasted over it wipes it


# Side transformations for portal links
SIDE_CW = {"N": "E", "E": "S", "S": "W", "W": "N"}
SIDE_CCW = {"N": "W", "W": "S", "S": "E", "E": "N"}
SIDE_FLIP_H = {"N": "N", "S": "S", "E": "W", "W": "E"}
SIDE_FLIP_V = {"N": "S", "S": "N", "E": "E", "W": "W"}

def _transform_portal_links(links, w, h, transform_type):
    """Transform portal links for a stamp of size w×h.
    
    transform_type: "cw", "ccw", "fh", "fv"
    """
    new_links = []
    for link in links:
        src_lx, src_ly = link["src_lx"], link["src_ly"]
        src_side = link["src_side"]
        
        # Transform source position
        if transform_type == "cw":
            # (x, y) -> (h - 1 - y, x) for 90° CW
            new_src_lx = h - 1 - src_ly
            new_src_ly = src_lx
            new_src_side = SIDE_CW[src_side]
        elif transform_type == "ccw":
            # (x, y) -> (y, w - 1 - x) for 90° CCW
            new_src_lx = src_ly
            new_src_ly = w - 1 - src_lx
            new_src_side = SIDE_CCW[src_side]
        elif transform_type == "fh":
            # (x, y) -> (w - 1 - x, y) for horizontal flip
            new_src_lx = w - 1 - src_lx
            new_src_ly = src_ly
            new_src_side = SIDE_FLIP_H[src_side]
        elif transform_type == "fv":
            # (x, y) -> (x, h - 1 - y) for vertical flip
            new_src_lx = src_lx
            new_src_ly = h - 1 - src_ly
            new_src_side = SIDE_FLIP_V[src_side]
        else:
            new_src_lx, new_src_ly, new_src_side = src_lx, src_ly, src_side
        
        new_link = {
            "src_lx": new_src_lx, "src_ly": new_src_ly, "src_side": new_src_side,
            "dest_type": link["dest_type"],
        }
        
        if link["dest_type"] == "internal":
            dest_lx, dest_ly = link["dest_lx"], link["dest_ly"]
            dest_side = link["dest_side"]
            
            if transform_type == "cw":
                new_dest_lx = h - 1 - dest_ly
                new_dest_ly = dest_lx
                new_dest_side = SIDE_CW[dest_side]
            elif transform_type == "ccw":
                new_dest_lx = dest_ly
                new_dest_ly = w - 1 - dest_lx
                new_dest_side = SIDE_CCW[dest_side]
            elif transform_type == "fh":
                new_dest_lx = w - 1 - dest_lx
                new_dest_ly = dest_ly
                new_dest_side = SIDE_FLIP_H[dest_side]
            elif transform_type == "fv":
                new_dest_lx = dest_lx
                new_dest_ly = h - 1 - dest_ly
                new_dest_side = SIDE_FLIP_V[dest_side]
            else:
                new_dest_lx, new_dest_ly, new_dest_side = dest_lx, dest_ly, dest_side
            
            new_link["dest_lx"] = new_dest_lx
            new_link["dest_ly"] = new_dest_ly
            new_link["dest_side"] = new_dest_side
        else:
            # External dest stays the same (absolute chunk/local coords)
            new_link["dest_cx"] = link["dest_cx"]
            new_link["dest_cy"] = link["dest_cy"]
            new_link["dest_lx"] = link["dest_lx"]
            new_link["dest_ly"] = link["dest_ly"]
            new_link["dest_side"] = link["dest_side"]
        
        new_links.append(new_link)
    return new_links


def rotate_cw(s):
    if len(s) == 4:
        T, N, W, links = s
        new_links = _transform_portal_links(links, T.shape[1], T.shape[0], "cw")
        return np.rot90(T, -1), np.rot90(W, -1), np.rot90(N, -1), new_links
    T, N, W = s
    return np.rot90(T, -1), np.rot90(W, -1), np.rot90(N, -1)


def rotate_ccw(s):
    if len(s) == 4:
        T, N, W, links = s
        new_links = _transform_portal_links(links, T.shape[1], T.shape[0], "ccw")
        return np.rot90(T, 1), np.rot90(W, 1), np.rot90(N, 1), new_links
    T, N, W = s
    return np.rot90(T, 1), np.rot90(W, 1), np.rot90(N, 1)


def flip_h(s):
    if len(s) == 4:
        T, N, W, links = s
        new_links = _transform_portal_links(links, T.shape[1], T.shape[0], "fh")
        return np.fliplr(T), np.fliplr(N), np.fliplr(W), new_links
    T, N, W = s
    return np.fliplr(T), np.fliplr(N), np.fliplr(W)


def flip_v(s):
    if len(s) == 4:
        T, N, W, links = s
        new_links = _transform_portal_links(links, T.shape[1], T.shape[0], "fv")
        return np.flipud(T), np.flipud(N), np.flipud(W), new_links
    T, N, W = s
    return np.flipud(T), np.flipud(N), np.flipud(W)


TRANSFORMS = {"cw": rotate_cw, "ccw": rotate_ccw, "fh": flip_h, "fv": flip_v}


if __name__ == "__main__":
    # self-test, using a tiny stand-in for Map
    class FakeMap:
        def __init__(self):
            self.cells, self.edges = {}, {}
            self.links = {}  # (cx, cy, lx, ly, side) -> (dcx, dcy, dlx, dly, dside)
        def get_cell(self, x, y):
            return self.cells.get((x, y), void)
        def set_cell(self, x, y, v):
            self.cells[(x, y)] = v
        def get_edge(self, layer, x, y):
            return self.edges.get((layer, x, y), 0)
        def set_edge(self, layer, x, y, v):
            self.edges[(layer, x, y)] = v
        def add_link(self, x, y, side, bx, by, bside, two_way=True):
            from portals import abs_to_chunk_local
            cx, cy, lx, ly = abs_to_chunk_local(x, y)
            bcx, bcy, blx, bly = abs_to_chunk_local(bx, by)
            self.links[(cx, cy, lx, ly, side)] = (bcx, bcy, blx, bly, bside)
            if two_way:
                self.links[(bcx, bcy, blx, bly, bside)] = (cx, cy, lx, ly, side)

    def same(a, b):
        return all(np.array_equal(p, q) for p, q in zip(a, b))

    fm = FakeMap()
    for j in range(2):                        # a 3 wide, 2 tall room at (5, 7)
        for i in range(3):
            fm.set_cell(5 + i, 7 + j, 0)
    fm.set_edge("north", 5, 9, 2)             # a door on the south side of the bottom-left cell

    s = copy_region(fm, 5, 7, 7, 8)
    r = s
    for _ in range(4):
        r = rotate_cw(r)
    print("four clockwise turns give the original:", same(s[:3], r[:3]))
    print("clockwise, then anticlockwise, gives the original:", same(rotate_ccw(rotate_cw(s))[:3], s[:3]))
    print("door is now on the west side of the top-left cell:", rotate_cw(s)[2][0, 0] == 2)
    print("two flips give the original:", same(flip_h(flip_h(s))[:3], s[:3]) and same(flip_v(flip_v(s))[:3], s[:3]))

    clear_region(fm, 5, 7, 7, 8)
    print("cleared:", fm.get_cell(5, 7) == void and fm.get_edge("north", 5, 9) == 0)
    paste_stamp(fm, s, 5, 7)
    print("pasted back unchanged:", same(s[:3], copy_region(fm, 5, 7, 7, 8)[:3]))

    # Test portal copy/paste
    print("\n--- Portal copy/paste test ---")
    fm2 = FakeMap()
    # Create a room at (10, 10) to (15, 15)
    for y in range(10, 16):
        for x in range(10, 16):
            fm2.set_cell(x, y, 0)
    # Add a portal from (12, 10) N to (20, 20) S (external)
    fm2.add_link(12, 10, "N", 20, 20, "S")
    # Add an internal portal from (13, 10) N to (13, 15) S
    fm2.add_link(13, 10, "N", 13, 15, "S")
    
    stamp = copy_region(fm2, 10, 10, 15, 15)
    print(f"Copied {len(stamp[3])} portal links")
    for link in stamp[3]:
        print(f"  {link}")
    
    # Paste at (30, 30)
    fm2.links.clear()  # clear original links
    paste_stamp(fm2, stamp, 30, 30)
    print(f"After paste, {len(fm2.links)} links:")
    for k, v in fm2.links.items():
        print(f"  {k} -> {v}")

    # Test transform with portal links
    print("\n--- Transform portal links test ---")
    fm3 = FakeMap()
    for y in range(10, 16):
        for x in range(10, 16):
            fm3.set_cell(x, y, 0)
    # Internal portal: (12, 10, N) <-> (12, 15, S)
    fm3.add_link(12, 10, "N", 12, 15, "S")
    
    stamp = copy_region(fm3, 10, 10, 15, 15)
    print(f"Original links: {stamp[3]}")
    
    # Rotate CW
    stamp_cw = rotate_cw(stamp)
    print(f"After CW: {stamp_cw[3]}")
    
    # The stamp is 6x6. Original source at (2, 0) N -> after CW should be at (5, 2) E
    # Original dest at (2, 5) S -> after CW should be at (0, 2) W
    # Let's verify by pasting
    fm3.links.clear()
    paste_stamp(fm3, stamp_cw, 30, 30)
    print(f"After paste rotated, {len(fm3.links)} links:")
    for k, v in fm3.links.items():
        print(f"  {k} -> {v}")