"""
Helper functions for mathematical operations
"""

__author__ = "Joshua Martin"


def cross(ax, ay, bx, by):
    return ax * by - ay * bx

def tangent_corners(viewer, cellx, celly):
    """Finds the tewo corners of a cell that form its sillhoette, used in FOV calculations. May be useful elsewhere,
    such as for cones"""
    vx, vy = viewer
    cx, cy = cellx + 0.5, celly + 0.5
    refx, refy = cx - vx, cy - vy

    corners = [(cellx, celly), (cellx+1, celly), (cellx+1, celly+1), (cellx, celly+1)]

    # sideways offset of each corner relative to the reference direction
    scored = [(cross(refx, refy, px - vx, py - vy), (px, py)) for px, py in corners]
    return min(scored)[1],max(scored)[1]

def shadow_quad(viewer, a, b, reach=100):
    """Four-point polygon (grid units) shadowed behind the edge a-b."""
    vx,vy = viewer
    far_a = (a[0] + (a[0] - vx) * reach, a[1] + (a[1] - vy) * reach)
    far_b = (b[0] + (b[0] - vx) * reach, b[1] + (b[1] - vy) * reach)
    return [a,b,far_b,far_a]


def grid_to_screen(gx, gy, size, cam_x, cam_y):
    return (gx * size - cam_x, gy * size - cam_y)