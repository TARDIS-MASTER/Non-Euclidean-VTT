"""
Helper functions for mathematical operations
"""

__author__ = "Joshua Martin"

import math
import tkinter as tk
from tkinter import filedialog
import os
import json
import time
import pygame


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
    scored = []
    for px, py in corners:
        dx, dy = px - vx, py - vy
        angle = math.atan2(cross(refx, refy, dx, dy),  # sin part
                           refx * dx + refy * dy)  # cos part (dot product)
        scored.append((angle, (px, py)))
    return min(scored)[1], max(scored)[1]


def shadow_quad(viewer, a, b, length):
    vx, vy = viewer

    def unit(p):                                   # direction from viewer to p, length 1
        dx, dy = p[0] - vx, p[1] - vy
        d = math.hypot(dx, dy)
        return dx / d, dy / d

    ua, ub = unit(a), unit(b)

    mx, my = ua[0] + ub[0], ua[1] + ub[1]          # halfway between the two directions
    m = math.hypot(mx, my)
    um = (mx / m, my / m) if m > 1e-9 else ua      # guard: viewer exactly in line with a-b

    R = length * 1.5
    def far(u):
        return (vx + u[0] * R, vy + u[1] * R)

    return [a, b, far(ub), far(um), far(ua)]       # five points now


def grid_to_screen(gx, gy, size, cam_x, cam_y):
    return (gx * size - cam_x, gy * size - cam_y)

def pickMapFile():
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    path = filedialog.askopenfilename(
        title='Open map',
        filetypes=[("Map JSON", "*.json")],
    )
    root.destroy()
    return path

def saveAsPath():
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    path = filedialog.asksaveasfilename(
        title='New Map',
        filetypes=[("Map JSON", "*.json")],
    )
    root.destroy()
    return path


def writeJsonAtomically(filename, data):
    tmp = filename + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)

    for attempt in range(10):
        try:
            os.replace(tmp, filename)
            return
        except PermissionError:
            time.sleep(0.02)          # the reader has it open, wait and try again
    raise PermissionError(f"could not replace {filename}")


def readJsonSafe(filename):
    try:
        with open(filename) as f:
            return json.load(f)
    except (json.JSONDecodeError, PermissionError, FileNotFoundError):
        return None

def clamp(value, low, high):
    return max(low, min(high, value))

def runs(positions):
    """[3, 4, 5, 9, 10] -> [(3, 6), (9, 11)]"""
    positions = sorted(positions)
    out = []
    start = prev = positions[0]
    for p in positions[1:]:
        if p != prev + 1:              # gap: close the current run
            out.append((start, prev + 1))
            start = p
        prev = p
    out.append((start, prev + 1))      # close the last run
    return out


SIDE_POINTS = {"N": (0.5, 0.1), "S": (0.5, 0.9),
               "W": (0.1, 0.5), "E": (0.9, 0.5)}

def side_visible(mask, x, y, side, size, cam_x, cam_y):
    ox, oy = SIDE_POINTS[side]
    px = int((x + ox) * size - cam_x)
    py = int((y + oy) * size - cam_y)
    if not mask.get_rect().collidepoint(px, py):
        return False
    return is_lit(mask.get_at((px, py)))   # depends on how your mask is drawn