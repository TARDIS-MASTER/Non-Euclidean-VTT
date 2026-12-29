"""
Render.py the file that holds the rendering functions
"""
import math
import time

import pygame
from pygame.colordict import THECOLORS

from map import *
from helpers import grid_to_screen, shadow_quad, tangent_corners, side_visible
from portals import *
import random


# colours
background = (20,20,25)
terrainColours = {
    walkable: (200,195,180),
    wall: (60,60,70),
    diff: (150,120,70)
    ,void: (0,0,0)
    }
shadowColour = (0,0,0)
gridLine = (170,165,150)
chunkLine = (80,140,220)
edgeColours = {
    ewall: (30, 30, 30),
    edoor: (200, 60, 60),
    edooropen: (121, 36, 36),
    window: (3, 240, 252)
}
tokenColour = (240, 200, 40)
BRIGHT_COLORS = {
    "red": (255, 0, 0),
    "orange": (255, 128, 0),
    "yellow": (255, 255, 0),
    "lime": (128, 255, 0),
    "green": (0, 255, 0),
    "spring_green": (0, 255, 128),
    "cyan": (0, 255, 255),
    "sky_blue": (0, 128, 255),
    "blue": (0, 0, 255),
    "purple": (128, 0, 255),
    "magenta": (255, 0, 255),
    "hot_pink": (255, 0, 128),
}
LINK_COLOURS = list(BRIGHT_COLORS.values())


def drawMap(screen, m, cam_x, cam_y, size, show_chunks, terrain_on=True, edges_on=True, shadowSurf=None):
    """Draw all loaded map chunks to the screen.

    Args:
        screen:   pygame Surface to draw on.
        m:        Map instance.
        cam_x, cam_y: Camera offset in pixels.
        size:     Pixel size of one grid cell.
        show_chunks: Whether to draw chunk boundary outlines.
        terrain_on: Whether to draw filled terrain tiles.
        edges_on:   Whether to draw edge lines (walls, doors, windows).
    """
    w,h = screen.get_size()
    if shadowSurf is not None:
        shadow_mask = pygame.mask.from_surface(shadowSurf)
    rect_mask = pygame.mask.Mask((size, size), fill=True)

    def lit(px, py):
        if shadowSurf is None:
            return True
        mw, mh = shadowSurf.get_size()
        if px < 0 or py < 0 or px >= mw or py >= mh:
            return False
        return shadowSurf.get_at((int(px), int(py))).a < 128

    for (cx,cy), chunk in m.chunks.items():
        terrain = chunk['terrain']
        north = chunk['north']
        west = chunk['west']

        for ly in range(chunksize):
            for lx in range(chunksize):
                x = cx * chunksize + lx
                y = cy * chunksize + ly
                sx = x * size - cam_x
                sy = y * size - cam_y
                corners = [
                    (sx,sy),
                    (sx+size,sy),
                    (sx,sy+size),
                    (sx+size,sy+size)
                ]


                # skip all offscreen tiles
                if sx > w or sy > h or sx + size < 0 or sy + size < 0:
                    continue

                if shadowSurf is not None:
                    t = int(terrain[ly, lx])
                    if t != void:
                        mw, mh = shadowSurf.get_size()

                        def corner_shadowed(px, py):
                            if px < 0 or py < 0 or px >= mw or py >= mh:
                                return True  # treat out-of-bounds as shadowed (skip it)
                            return shadowSurf.get_at((int(px), int(py))).a >= 128



                        if size >= 4:
                            if (corner_shadowed(sx + 2, sy + 2) and
                                    corner_shadowed(sx + size - 3, sy + 2) and
                                    corner_shadowed(sx + 2, sy + size - 3) and
                                    corner_shadowed(sx + size - 3,sy + size - 3)):
                                continue
                        else:
                            # Tiny cell: fall back to center check
                            if corner_shadowed(sx + size // 2, sy + size // 2):
                                continue
                if terrain_on:
                    t = int(terrain[ly,lx])
                    if t != void:
                        pygame.draw.rect(screen, terrainColours.get(t, (255,0,255)), (sx,sy,size,size))
                        pygame.draw.rect(screen,gridLine, (sx,sy,size,size),1)

                if edges_on:

                    n = int(north[ly,lx])
                    if n:
                        pygame.draw.line(screen, edgeColours.get(n, (255,0,255)), (sx,sy), (sx + size, sy),5)
                    wv = int(west[ly,lx])
                    if wv:
                        pygame.draw.line(screen,edgeColours.get(wv, (255,0,255)), (sx,sy), (sx , sy + size),5)

        if show_chunks:
            r = (cx * chunksize * size - cam_x, cy * chunksize * size - cam_y,
                 chunksize*size, chunksize*size)
            pygame.draw.rect(screen, chunkLine, r,2)

_surfaces = {}
_last_key = None
_last_mask = None          # full-resolution visibility mask (alpha: 0=visible, 255=hidden)

def draw_shadows(screen, m, players, size, cam_x, cam_y, shadow_alpha=255, scale=1.0, makesurface=False):
    """Render a shadow mask over the screen based on player FOV.

    Uses shadowcasting: opaque cells and edges cast shadow polygons away from
    each player. The mask is cached per frame and reused if nothing changed.

    Args:
        screen:      pygame Surface to draw the shadow mask on.
        m:           Map instance.
        players:     List of token objects (light sources).
        size:        Pixel size of one grid cell.
        cam_x, cam_y: Camera offset in pixels.
        shadow_alpha: Alpha of the shadow overlay (0-255).
        scale:      Render scale (1.0 = full res, lower = faster but blurrier).

    Returns the mask surface, or None if there are no players.
    """
    if not players:
        return None
    t_start = time.perf_counter()
    w, h = screen.get_size()

    # nothing changed since last frame: reuse the finished mask
    global _last_key, _last_mask
    key = (tuple((p.x, p.y) for p in players), m.version, round(size, 1),
           int(cam_x), int(cam_y), w, h, scale, shadow_alpha)
    if key == _last_key:
        out = _surfaces["out"] if scale != 1.0 else _surfaces["combined"]
        _last_mask = _surfaces["combined"]
        out.set_alpha(shadow_alpha)
        screen.blit(out, (0, 0))
        return _last_mask
    _last_key = key

    # everything below is drawn at `scale` (1.0 = full resolution)
    s = size * scale
    cx, cy = cam_x * scale, cam_y * scale
    mask_size = (int(w * scale), int(h * scale))

    MAX_RADIUS = 30
    diag_cells = math.hypot(w, h) / size
    length = diag_cells + 2
    radius = min(int(diag_cells) + 1, MAX_RADIUS)

    def to_screen(points):
        return [grid_to_screen(px, py, s, cx, cy) for px, py in points]

    combined = get_surface("combined", mask_size)
    layer = get_surface("layer", mask_size)
    combined.fill((0, 0, 0, 255))                    # start with everything hidden

    t_items = t_draw = 0.0
    for p in players:
        viewer = (p.x + 0.5, p.y + 0.5)

        t0 = time.perf_counter()
        items = player_items(m, p, radius)
        t_items += time.perf_counter() - t0

        t0 = time.perf_counter()
        layer.fill((0, 0, 0, 0))                     # start fully visible

        from itertools import groupby  # top of render.py

        for _, group in groupby(items, key=lambda it: round(it[0], 6)):
            group = list(group)  # groupby hands out a one-shot iterator

            for _, a, b, kind, into in group:  # 1. every shadow in the group
                pygame.draw.polygon(layer, (0, 0, 0, 255),
                                    to_screen(shadow_quad(viewer, a, b, length)))

            for _, a, b, kind, into in group:  # 2. then every lit part
                if kind == "void":
                    continue
                if into is None:
                    pa, pb = to_screen([a, b])
                    pygame.draw.line(layer, (0, 0, 0, 0), pa, pb, max(1, int(5 * scale)))
                else:
                    strip = [a, b,
                             (b[0] + into[0], b[1] + into[1]),
                             (a[0] + into[0], a[1] + into[1])]
                    pygame.draw.polygon(layer, (0, 0, 0, 0), to_screen(strip))

        combined.blit(layer, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        t_draw += time.perf_counter() - t0

    if scale != 1.0:
        out = get_surface("out", (w, h))
        pygame.transform.smoothscale(combined, (w, h), out)
    else:
        out = combined

    _last_mask = combined
    out.set_alpha(shadow_alpha)
    if makesurface == False:
        screen.blit(out, (0, 0))
    return _last_mask

    #print(f"items {t_items * 1000:5.1f}  draw {t_draw * 1000:5.1f}  "f"total {(time.perf_counter() - t_start) * 1000:5.1f} ms")

def get_surface(name, size):
    surf = _surfaces.get(name)
    if surf is None or surf.get_size() != size:      # first use, or the window changed size
        surf = pygame.Surface(size, pygame.SRCALPHA)
        _surfaces[name] = surf
    return surf


def dist2(viewer, px, py):
    """Squared Euclidean distance from viewer to point (px, py)."""
    return (px - viewer[0]) ** 2 + (py - viewer[1]) ** 2


_item_cache = {}


def seg_dist2(viewer, a, b):
    """Squared distance from the viewer to the nearest point on segment a-b."""
    px = max(min(a[0], b[0]), min(viewer[0], max(a[0], b[0])))
    py = max(min(a[1], b[1]), min(viewer[1], max(a[1], b[1])))
    return (px - viewer[0]) ** 2 + (py - viewer[1]) ** 2


def cell_visible(mask_surf, x, y, size, cam_x, cam_y):
    """True if cell (x, y)'s center is visible in the shadow mask.
    Mask alpha: 0 = fully visible, 255 = fully hidden."""
    if mask_surf is None:
        return True
    sx, sy = grid_to_screen(x + 0.5, y + 0.5, size, cam_x, cam_y)
    ix, iy = int(sx), int(sy)
    mw, mh = mask_surf.get_size()
    if ix < 0 or iy < 0 or ix >= mw or iy >= mh:
        return False
    return mask_surf.get_at((ix, iy)).a < 128


def player_items(m, p, radius):
    """Sorted segment list for one player. Only rebuilt when they move or the map changes."""
    key = (int(p.x), int(p.y), m.version, radius)
    cached = _item_cache.get(p.id)
    if cached and cached[0] == key:
        return cached[1]

    viewer = (p.x + 0.5, p.y + 0.5)
    items = []
    for a, b, kind, into in m.merged_segments(int(p.x), int(p.y), radius):
        items.append((seg_dist2(viewer, a, b), a, b, kind, into))
    items.sort(key=lambda item: item[0], reverse=True)        # farthest first

    _item_cache[p.id] = (key, items)
    return items






def draw_links(screen, m, cam_x, cam_y, size):
    """Draw portal links on the map as colored lines between doorways.

    Two-way links get a filled dot at both ends; one-way links get a filled
    dot at the departure and a ring at the arrival. Each link gets a unique
    bright color from the LINK_COLOURS cycle.
    """
    from portals import chunk_local_to_abs
    for n, ((cx, cy, lx, ly, s), (bcx, bcy, blx, bly, bs)) in enumerate(m.links.items()):
        colour = LINK_COLOURS[n % len(LINK_COLOURS)]
        x, y = chunk_local_to_abs(cx, cy, lx, ly)
        bx, by = chunk_local_to_abs(bcx, bcy, blx, bly)

        for cell, side in (((x, y), s), ((bx, by), bs)):          # both doorways
            # Check if reverse link exists (two-way)
            # Need to check using chunk/local keys
            back_key = (bcx, bcy, blx, bly, bs)
            back = m.links.get(back_key) == (cx, cy, lx, ly, s)
            if back and back_key < (cx, cy, lx, ly, s):
                continue
            a, b = side_endpoints(cell, side)
            pygame.draw.line(screen, colour,
                             grid_to_screen(a[0], a[1], size, cam_x, cam_y),
                             grid_to_screen(b[0], b[1], size, cam_x, cam_y), 6)
        pa = side_midpoint((x, y), s)
        pb = side_midpoint((bx, by), bs)
        a = grid_to_screen(pa[0], pa[1], size, cam_x, cam_y)
        b = grid_to_screen(pb[0], pb[1], size, cam_x, cam_y)
        pygame.draw.line(screen, colour, a, b, 2)
        pygame.draw.circle(screen, colour, a, 6)  # filled dot at the start
        if back:
            pygame.draw.circle(screen, colour, b, 6)  # two-way: a filled dot at both ends
        else:
            pygame.draw.circle(screen, colour, b, 8, 2)  # one-way: a ring at the arrival


