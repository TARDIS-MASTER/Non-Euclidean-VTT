"""
mapeditor.py - the map editor window.

UI is now driven by editor_ui.json via ui_manager.py
"""
import math
import sys
import os

import pygame
import pygame_gui

from map import (Map, walkable, wall, diff, water, void,
                 none, ewall, edoor, edooropen, window, DIRECTIONS)
from helpers import pickMapFile, saveAsPath, grid_to_screen
from render import background, drawMap, terrainColours, edgeColours, draw_links
from stamps import copy_region, paste_stamp, clear_region, TRANSFORMS
from portals import *
from tokens import *
from ui_manager import UIManager

# Window settings
W, H = 1000, 600
PANEL_W = 200

# Colours
PANEL_COLOUR = (40, 40, 48)
HIGHLIGHT = (255, 230, 0)
SOURCE_COLOUR = (255, 120, 0)

# Map instance
m = Map()

pygame.init()
screen = pygame.display.set_mode((W, H))
pygame.display.set_caption("Map Editor")
clock = pygame.time.Clock()

# Load or create map: prefer the map path passed on the command line (from main.py)
path = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None
if path and not os.path.exists(path):
    print(f"Map file not found: {path}")
    path = None
if not path:
    path = pickMapFile()
if path:
    m.load(path)
else:
    path = saveAsPath()
    if not path:
        pygame.quit()
        sys.exit()

# ---------------------------------------------------------------- UI
ui = UIManager((W, H))
ui.build_from_json(os.path.join(os.path.dirname(__file__), "editor_ui.json"))

# Map rect (area excluding panel)
map_rect = pygame.Rect(PANEL_W, 0, W - PANEL_W, H)

# ---------------------------------------------------------------- State
size = 40
cam_x, cam_y = 12 * size - PANEL_W, -2 * size

mode = "paint"
kind, value = "terrain", walkable
terrain_value, edge_value = walkable, ewall
material_label, terrain_label, edge_label = "Floor", "Floor", "Edge wall"
side, side_label = None, "Auto"

panning = False
painting = None
drag_start = None
link_from = None
dirty = False
history = []
show_chunks = True

sel = None
stamp = None
stamp_pos = None
nudge = {pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0),
         pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1)}


# ---------------------------------------------------------------- Helpers
def update_status():
    status_elem = ui.get_element("lbl_status")
    if status_elem:
        if mode == "room":
            status_elem.set_text(f"room: {terrain_label} + {edge_label}")
        elif mode == "select":
            status_elem.set_text("select: Enter / Esc")
        elif mode == "link":
            status_elem.set_text("link: arrival?" if link_from else "link: departure?")
        else:
            status_elem.set_text(f"paint: {material_label}, side {side_label}")


def cell_at(pos):
    return (math.floor((pos[0] + cam_x) / size),
            math.floor((pos[1] + cam_y) / size))


def nearest_side(pos):
    gx, gy = (pos[0] + cam_x) / size, (pos[1] + cam_y) / size
    fx, fy = gx - math.floor(gx), gy - math.floor(gy)
    return min([(fy, "N"), (1 - fy, "S"), (fx, "W"), (1 - fx, "E")])[1]


def edge_endpoints(x, y, s):
    if s == "N":
        return (x, y), (x + 1, y)
    if s == "S":
        return (x, y + 1), (x + 1, y + 1)
    if s == "W":
        return (x, y), (x, y + 1)
    return (x + 1, y), (x + 1, y + 1)


def snapshot():
    history.append(({k: {n: a.copy() for n, a in c.items()} for k, c in m.chunks.items()},
                    dict(m.links)))
    del history[:-30]


def wall_around(m, cells, value=ewall, overwrite=False):
    cells = set(cells)
    for (x, y) in cells:
        for s, (dx, dy) in DIRECTIONS.items():
            if (x + dx, y + dy) not in cells:
                if overwrite or m.edge_of(x, y, s) == none:
                    m.set_wall(x, y, s, value)


def paint(pos, erase):
    x, y = cell_at(pos)
    if kind == "terrain":
        new = void if erase else value
        if m.get_cell(x, y) == new:
            return False
        m.set_cell(x, y, new)
        return True
    s = side or nearest_side(pos)
    new = none if erase else value
    if m.edge_of(x, y, s) == new:
        return False
    m.set_wall(x, y, s, new)
    return True


def draw_hover(pos):
    x, y = cell_at(pos)
    if mode == "link" or (mode == "paint" and kind == "edge"):
        a, b = edge_endpoints(x, y, side or nearest_side(pos))
        pygame.draw.line(screen, HIGHLIGHT,
                         grid_to_screen(a[0], a[1], size, cam_x, cam_y),
                         grid_to_screen(b[0], b[1], size, cam_x, cam_y), 4)
    else:
        sx, sy = grid_to_screen(x, y, size, cam_x, cam_y)
        pygame.draw.rect(screen, HIGHLIGHT, (sx, sy, size, size), 3)


def draw_drag_rect(start, pos):
    x1, y1 = cell_at(pos)
    left, right = sorted((start[0], x1))
    top, bottom = sorted((start[1], y1))
    sx, sy = grid_to_screen(left, top, size, cam_x, cam_y)
    pygame.draw.rect(screen, HIGHLIGHT,
                     (sx, sy, (right - left + 1) * size, (bottom - top + 1) * size), 3)


def draw_stamp_preview(stamp, x0, y0):
    # Handle both old (T, N, W) and new (T, N, W, portal_links) stamp formats
    if len(stamp) == 4:
        T, N, W, _ = stamp
    else:
        T, N, W = stamp
    sh, sw = T.shape
    pad = 3
    surf = pygame.Surface((sw * size + 2 * pad, sh * size + 2 * pad), pygame.SRCALPHA)
    for j in range(sh):
        for i in range(sw):
            t = int(T[j, i])
            if t != void:
                colour = terrainColours.get(t, (255, 0, 255))
                pygame.draw.rect(surf, (*colour, 170),
                                 (pad + i * size, pad + j * size, size, size))
    for j in range(sh + 1):
        for i in range(sw):
            e = int(N[j, i])
            if e:
                pygame.draw.line(surf, edgeColours.get(e, (255, 0, 255)),
                                 (pad + i * size, pad + j * size),
                                 (pad + (i + 1) * size, pad + j * size), 5)
    for j in range(sh):
        for i in range(sw + 1):
            e = int(W[j, i])
            if e:
                pygame.draw.line(surf, edgeColours.get(e, (255, 0, 255)),
                                 (pad + i * size, pad + j * size),
                                 (pad + i * size, pad + (j + 1) * size), 5)
    sx, sy = grid_to_screen(x0, y0, size, cam_x, cam_y)
    screen.blit(surf, (sx - pad, sy - pad))
    pygame.draw.rect(screen, HIGHLIGHT, (sx, sy, sw * size, sh * size), 2)


# ---------------------------------------------------------------- UI Handlers
def set_mode(new_mode):
    global mode, drag_start, sel, stamp, stamp_pos
    mode = new_mode
    drag_start = None
    sel = stamp = stamp_pos = None
    update_status()


def set_material(material_kind, material_value, label):
    global kind, value, material_label, terrain_value, terrain_label, edge_value, edge_label
    kind = material_kind
    value = material_value
    material_label = label
    if material_kind == "terrain":
        terrain_value, terrain_label = material_value, label
    else:
        edge_value, edge_label = material_value, label
    update_status()


def set_side(side_val, label):
    global side, side_label
    side = side_val
    side_label = label
    update_status()


def apply_transform(transform_name):
    global stamp
    if stamp is not None:
        stamp = TRANSFORMS[transform_name](stamp)


# Register all handlers
handlers = {
    "mode_paint": lambda e: set_mode("paint"),
    "mode_room": lambda e: set_mode("room"),
    "mode_select": lambda e: set_mode("select"),
    "mode_link": lambda e: set_mode("link"),
    "material_floor": lambda e: set_material("terrain", walkable, "Floor"),
    "material_wall": lambda e: set_material("terrain", wall, "Wall"),
    "material_difficult": lambda e: set_material("terrain", diff, "Difficult"),
    "material_water": lambda e: set_material("terrain", water, "Water"),
    "material_void": lambda e: set_material("terrain", void, "Void"),
    "material_ewall": lambda e: set_material("edge", ewall, "Edge wall"),
    "material_edoor": lambda e: set_material("edge", edoor, "Door"),
    "material_edooropen": lambda e: set_material("edge", edooropen, "Open door"),
    "material_window": lambda e: set_material("edge", window, "Window"),
    "material_clear": lambda e: set_material("edge", none, "Clear edge"),
    "side_auto": lambda e: set_side(None, "Auto"),
    "side_north": lambda e: set_side("N", "North"),
    "side_south": lambda e: set_side("S", "South"),
    "side_east": lambda e: set_side("E", "East"),
    "side_west": lambda e: set_side("W", "West"),
    "transform_cw": lambda e: apply_transform("cw"),
    "transform_ccw": lambda e: apply_transform("ccw"),
    "transform_fh": lambda e: apply_transform("fh"),
    "transform_fv": lambda e: apply_transform("fv"),
}

ui.register_handlers(handlers)

update_status()

# ---------------------------------------------------------------- Main Loop
running = True
while running:
    dt = clock.tick(60) / 1000
    mouse_pos = pygame.mouse.get_pos()
    over_map = map_rect.collidepoint(mouse_pos)

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
            continue

        # Let UI manager handle events first
        ui_handled = ui.process_event(event)

        if event.type == pygame.MOUSEWHEEL:
            if over_map:
                gx = (mouse_pos[0] + cam_x) / size
                gy = (mouse_pos[1] + cam_y) / size
                size = max(8, min(100, size + event.y * 4))
                cam_x = gx * size - mouse_pos[0]
                cam_y = gy * size - mouse_pos[1]

        elif event.type == pygame.MOUSEBUTTONDOWN and map_rect.collidepoint(event.pos):
            if event.button == 2:
                panning = True
            elif mode in ("room", "select"):
                if event.button == 1:
                    drag_start = cell_at(event.pos)
                    if mode == "select":
                        sel = stamp = stamp_pos = None
                elif event.button == 3:
                    drag_start = None
                    sel = stamp = stamp_pos = None
            elif mode == "link":
                x, y = cell_at(event.pos)
                s = nearest_side(event.pos)
                if event.button == 1:
                    if link_from is None:
                        link_from = (x, y, s)
                    elif link_from != (x, y, s):
                        snapshot()
                        two_way = not (pygame.key.get_mods() & pygame.KMOD_SHIFT)
                        m.add_link(*link_from, x, y, s, two_way=two_way)
                        link_from = None
                        dirty = True
                elif event.button == 3:
                    if link_from is not None:
                        link_from = None
                    else:
                        from portals import abs_to_chunk_local
                        cx, cy, lx, ly = abs_to_chunk_local(x, y)
                        if (cx, cy, lx, ly, s) in m.links:
                            snapshot()
                            m.remove_link(x, y, s)
                            dirty = True
                    update_status()
            elif event.button in (1, 3):
                snapshot()
                painting = "place" if event.button == 1 else "erase"

        elif event.type == pygame.MOUSEBUTTONUP:
            if event.button == 2:
                panning = False
            if event.button == 1 and drag_start is not None:
                x1, y1 = cell_at(event.pos)
                left, right = sorted((drag_start[0], x1))
                top, bottom = sorted((drag_start[1], y1))
                if mode == "room":
                    cells = [(x, y) for y in range(top, bottom + 1)
                             for x in range(left, right + 1)]
                    snapshot()
                    for x, y in cells:
                        m.set_cell(x, y, terrain_value)
                    wall_around(m, cells, edge_value)
                    dirty = True
                elif mode == "select":
                    sel = (left, top, right, bottom)
                    stamp = copy_region(m, *sel)
                    stamp_pos = (left, top)
                drag_start = None
            if event.button in (1, 3):
                painting = None
                if dirty:
                    m.save(path)
                    dirty = False

        elif event.type == pygame.MOUSEMOTION:
            if panning:
                cam_x -= event.rel[0]
                cam_y -= event.rel[1]

        elif event.type == pygame.KEYDOWN:
            ctrl = event.mod & pygame.KMOD_CTRL
            if event.key == pygame.K_s and ctrl:
                m.save(path)
                dirty = False
                print("saved")
            elif event.key == pygame.K_z and ctrl:
                if history:
                    chunks, links = history.pop()
                    m.chunks = chunks
                    m.links = links
                    m.version += 1
                    m.save(path)
            elif event.key == pygame.K_c and not ctrl:
                show_chunks = not show_chunks
            elif event.key == pygame.K_ESCAPE:
                drag_start = None
                sel = stamp = stamp_pos = None
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and stamp is not None:
                snapshot()
                clear_region(m, *sel)
                paste_stamp(m, stamp, *stamp_pos)
                m.save(path)
                dirty = False
                sel = stamp = stamp_pos = None
            elif event.key in nudge and stamp is not None:
                stamp_pos = (stamp_pos[0] + nudge[event.key][0],
                             stamp_pos[1] + nudge[event.key][1])

    # Paint while button held
    if painting and over_map:
        if paint(mouse_pos, erase=(painting == "erase")):
            dirty = True

    ui.update(dt)

    # ---- Draw ----
    screen.fill(background)
    screen.set_clip(map_rect)
    drawMap(screen, m, cam_x, cam_y, size, show_chunks)
    draw_links(screen, m, cam_x, cam_y, size)
    tpath = tokens_path(path)
    tokens = load_tokens(tpath) or []
    for token in tokens:
        token.drawToken(screen, size, cam_x, cam_y)
    if mode == "link" and link_from is not None:
        x, y, s = link_from
        a, b = edge_endpoints(x, y, s)
        pygame.draw.line(screen, HIGHLIGHT,
                         grid_to_screen(a[0], a[1], size, cam_x, cam_y),
                         grid_to_screen(b[0], b[1], size, cam_x, cam_y), 6)
        mid = side_midpoint((x, y), s)
        pygame.draw.line(screen, HIGHLIGHT,
                         grid_to_screen(mid[0], mid[1], size, cam_x, cam_y), mouse_pos, 2)
    if over_map and stamp is None:
        draw_hover(mouse_pos)
    if drag_start is not None:
        draw_drag_rect(drag_start, mouse_pos)
    if stamp is not None:
        sx, sy = grid_to_screen(sel[0], sel[1], size, cam_x, cam_y)
        pygame.draw.rect(screen, SOURCE_COLOUR,
                         (sx, sy, (sel[2] - sel[0] + 1) * size, (sel[3] - sel[1] + 1) * size), 2)
        draw_stamp_preview(stamp, *stamp_pos)
    screen.set_clip(None)

    pygame.draw.rect(screen, PANEL_COLOUR, (0, 0, PANEL_W, H))
    ui.draw(screen)
    pygame.display.flip()

if dirty:
    m.save(path)
pygame.quit()