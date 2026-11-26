"""
stamps.py - copy, transform and paste rectangular regions of the map.

A region w cells wide and h cells tall is held as three matrices:
    T  terrain      shape (h,   w)
    N  north edges  shape (h+1, w)     includes the line under the bottom row
    W  west edges   shape (h,   w+1)   includes the line right of the last column

A quarter turn turns horizontal lines into vertical ones, so rotating swaps
the roles of N and W. Flips don't swap anything.
"""
import numpy as np
from map import void


def copy_region(m, x0, y0, x1, y1):
    """Copy the cells x0..x1, y0..y1 (inclusive) and their edge lines."""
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
    return T, N, W


def paste_stamp(m, stamp, x0, y0):
    """Write a stamp into the map with its top-left cell at (x0, y0)."""
    T, N, W = stamp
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


def clear_region(m, x0, y0, x1, y1):
    """Wipe a region back to void with no edges."""
    w, h = x1 - x0 + 1, y1 - y0 + 1
    empty = (np.full((h, w), void, np.uint8),
             np.zeros((h + 1, w), np.uint8),
             np.zeros((h, w + 1), np.uint8))
    paste_stamp(m, empty, x0, y0)          # an empty stamp pasted over it wipes it


def rotate_cw(s):
    T, N, W = s
    return np.rot90(T, -1), np.rot90(W, -1), np.rot90(N, -1)    # new N from W, new W from N


def rotate_ccw(s):
    T, N, W = s
    return np.rot90(T, 1), np.rot90(W, 1), np.rot90(N, 1)


def flip_h(s):                                                    # mirror left-right
    T, N, W = s
    return np.fliplr(T), np.fliplr(N), np.fliplr(W)


def flip_v(s):                                                    # mirror top-bottom
    T, N, W = s
    return np.flipud(T), np.flipud(N), np.flipud(W)


TRANSFORMS = {"cw": rotate_cw, "ccw": rotate_ccw, "fh": flip_h, "fv": flip_v}


if __name__ == "__main__":
    # self-test, using a tiny stand-in for Map
    class FakeMap:
        def __init__(self):
            self.cells, self.edges = {}, {}
        def get_cell(self, x, y):
            return self.cells.get((x, y), void)
        def set_cell(self, x, y, v):
            self.cells[(x, y)] = v
        def get_edge(self, layer, x, y):
            return self.edges.get((layer, x, y), 0)
        def set_edge(self, layer, x, y, v):
            self.edges[(layer, x, y)] = v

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
    print("four clockwise turns give the original:", same(s, r))
    print("clockwise, then anticlockwise, gives the original:", same(rotate_ccw(rotate_cw(s)), s))
    print("door is now on the west side of the top-left cell:", rotate_cw(s)[2][0, 0] == 2)
    print("two flips give the original:", same(flip_h(flip_h(s)), s) and same(flip_v(flip_v(s)), s))

    clear_region(fm, 5, 7, 7, 8)
    print("cleared:", fm.get_cell(5, 7) == void and fm.get_edge("north", 5, 9) == 0)
    paste_stamp(fm, s, 5, 7)
    print("pasted back unchanged:", same(s, copy_region(fm, 5, 7, 7, 8)))