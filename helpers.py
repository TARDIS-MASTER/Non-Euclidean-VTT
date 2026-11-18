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
    def far(p):
        dx, dy = p[0] - vx, p[1] - vy
        d = math.hypot(dx, dy)
        L = max(length, d + 1)               # never land behind the corner itself
        return (vx + dx / d * L, vy + dy / d * L)
    return [a, b, far(b), far(a)]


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