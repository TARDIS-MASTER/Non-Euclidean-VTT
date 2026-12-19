"""
mapeditor.py - the map editor window.
"""
import math
import sys

import pygame
import pygame_gui

from map import (Map, walkable, wall, diff, water, void,
                 none, ewall, edoor, edooropen, window, DIRECTIONS)
from helpers import pickMapFile, saveAsPath, grid_to_screen
from render import background, drawMap, terrainColours, edgeColours, draw_links
from stamps import copy_region, paste_stamp, clear_region, TRANSFORMS
from portals import *
from tokens import *

w, h = 1000, 600          # window size
PANEL_W = 200             # map editor panel width
BTN_W = 160               # narrower than the panel, to leave room for the scrollbar
panelColour = (40, 40, 48)
highlight = (255, 230, 0)
sourceColour = (255, 120, 0)     # outline of where a selection came from

m = Map()

pygame.init()
screen = pygame.display.set_mode((w, h))
clock = pygame.time.Clock()

path = pickMapFile()
if path:
    m.load(path)
else:
    path = saveAsPath()
    if not path:
        pygame.quit()
        sys.exit()

# ---------------------------------------------------------------- UI
manager = pygame_gui.UIManager((w, h))
scroll = pygame_gui.elements.UIScrollingContainer(
    pygame.Rect(0, 0, PANEL_W, h - 40), manager=manager)
status = pygame_gui.elements.UILabel(
    pygame.Rect(0, h - 40, PANEL_W, 40), "", manager=manager)

mode_definitions = [
    ("Paint",  "Paint cells or edges (L-click place, R-click erase)", "paint"),
    ("Room",   "Drag a rectangle: floor inside, edge walls around it", "room"),
    ("Select", "Drag to select a region, then rotate or flip it",     "select"),
    ("Link", "Click a departure side, then an arrival side (one-way portal)", "link"),
]
material_definitions = [
    ("Floor",      "Walkable floor",    "terrain", walkable),
    ("Wall",       "Solid wall cell",   "terrain", wall),
    ("Difficult",  "Difficult terrain", "terrain", diff),
    ("Water",      "Water",             "terrain", water),
    ("Void",       "Erase the cell",    "terrain", void),
    ("Edge wall",  "Wall on an edge",   "edge",    ewall),
    ("Door",       "Door on an edge",   "edge",    edoor),
    ("Open door",  "Open door",         "edge",    edooropen),
    ("Window",     "Window on an edge", "edge",    window),
    ("Clear edge", "Remove an edge",    "edge",    none),
]
side_definitions = [
    ("Auto",  "Nearest side to the mouse", None),
    ("North", "North edge",                "N"),
    ("South", "South edge",                "S"),
    ("East",  "East edge",                 "E"),
    ("West",  "West edge",                 "W"),
]
transform_definitions = [
    ("Rotate CW",  "Rotate the selection 90° clockwise",     "cw"),
    ("Rotate CCW", "Rotate the selection 90° anticlockwise", "ccw"),
    ("Flip H",     "Mirror the selection left-right",        "fh"),
    ("Flip V",     "Mirror the selection top-bottom",        "fv"),
]


def add_label(text, y):
    pygame_gui.elements.UILabel(
        pygame.Rect(0, y, BTN_W, 24), text, manager=manager, container=scroll)
    return y + 28


def add_buttons(definitions, y):
    buttons = {}
    for label, tip, *rest in definitions:
        button = pygame_gui.elements.UIButton(
            pygame.Rect(0, y, BTN_W, 30), label,
            manager=manager, container=scroll, tool_tip_text=tip)
        buttons[button] = (label, rest)
        y += 32
    return buttons, y


y_cursor = add_label("Mode", 0)
modeButtons, y_cursor = add_buttons(mode_definitions, y_cursor)
y_cursor = add_label("Material", y_cursor)
materialButtons, y_cursor = add_buttons(material_definitions, y_cursor)
y_cursor = add_label("Side (edges)", y_cursor)
sideButtons, y_cursor = add_buttons(side_definitions, y_cursor)
y_cursor = add_label("Transform", y_cursor)
transformButtons, y_cursor = add_buttons(transform_definitions, y_cursor)

# the content height is wherever the last button ended (all sections added first)
scroll.set_scrollable_area_dimensions((BTN_W, y_cursor))

# ---------------------------------------------------------------- state
map_rect = pygame.Rect(PANEL_W, 0, w - PANEL_W, h)
size = 40
cam_x, cam_y = 12 * size - PANEL_W, -2 * size

mode = "paint"                          # "paint", "room" or "select"
kind, value = "terrain", walkable       # what paint mode places
terrain_value, edge_value = walkable, ewall      # what room mode uses
material_label, terrain_label, edge_label = "Floor", "Floor", "Edge wall"
side, side_label = None, "Auto"

panning = False
painting = None                         # None, "place" or "erase"
drag_start = None                       # first corner of a room / selection being dragged
link_from = None                        # (x, y, side) of a half-made link
dirty = False                           # unsaved changes
history = []                            # undo snapshots
show_chunks = True

sel = None                              # (x0, y0, x1, y1): the selected region in the map
stamp = None                            # (T, N, W): a copy of it, transformed in memory
stamp_pos = None                        # (x, y): where the stamp will be pasted
nudge = {pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0),
         pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1)}


# ---------------------------------------------------------------- helpers
def update_status():
    if mode == "room":
        status.set_text(f"room: {terrain_label} + {edge_label}")
    elif mode == "select":
        status.set_text("select: Enter / Esc")
    elif mode == "link":
        status.set_text("link: arrival?" if link_from else "link: departure?")
    else:
        status.set_text(f"paint: {material_label}, side {side_label}")


def cell_at(pos):
    return (math.floor((pos[0] + cam_x) / size),
            math.floor((pos[1] + cam_y) / size))


def nearest_side(pos):
    gx, gy = (pos[0] + cam_x) / size, (pos[1] + cam_y) / size
    fx, fy = gx - math.floor(gx), gy - math.floor(gy)      # position inside the cell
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
                if overwrite or m.edge_of(x, y, s) == none:    # keep existing doors
                    m.set_wall(x, y, s, value)


def paint(pos, erase):
    """Apply the current material under the mouse. Returns True if the map changed."""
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
        pygame.draw.line(screen, highlight,
                         grid_to_screen(a[0], a[1], size, cam_x, cam_y),
                         grid_to_screen(b[0], b[1], size, cam_x, cam_y), 4)
    else:
        sx, sy = grid_to_screen(x, y, size, cam_x, cam_y)
        pygame.draw.rect(screen, highlight, (sx, sy, size, size), 3)


def draw_drag_rect(start, pos):
    """The rectangle being dragged out (room and select modes)."""
    x1, y1 = cell_at(pos)
    left, right = sorted((start[0], x1))
    top, bottom = sorted((start[1], y1))
    sx, sy = grid_to_screen(left, top, size, cam_x, cam_y)
    pygame.draw.rect(screen, highlight,
                     (sx, sy, (right - left + 1) * size, (bottom - top + 1) * size), 3)


def draw_stamp_preview(stamp, x0, y0):
    """The transformed stamp, semi-transparent, with its top-left cell at (x0, y0)."""
    T, N, W = stamp
    sh, sw = T.shape
    pad = 3                                              # room for the edge lines on the far border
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
    pygame.draw.rect(screen, highlight, (sx, sy, sw * size, sh * size), 2)


update_status()

# ---------------------------------------------------------------- main loop
running = True
while running:
    dt = clock.tick(60) / 1000
    mouse_pos = pygame.mouse.get_pos()
    over_map = map_rect.collidepoint(mouse_pos)

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
            continue

        manager.process_events(event)          # once per event, and update() is below

        if event.type == pygame.MOUSEWHEEL:
            if over_map:                       # over the panel, the wheel scrolls it instead
                gx = (mouse_pos[0] + cam_x) / size       # zoom around the mouse
                gy = (mouse_pos[1] + cam_y) / size
                size = max(8, min(100, size + event.y * 4))
                cam_x = gx * size - mouse_pos[0]
                cam_y = gy * size - mouse_pos[1]

        elif event.type == pygame_gui.UI_BUTTON_PRESSED:
            button = event.ui_element
            if button in modeButtons:
                _, (mode,) = modeButtons[button]
                drag_start = None
                sel = stamp = stamp_pos = None            # switching mode drops a selection
            elif button in materialButtons:
                label, (kind, value) = materialButtons[button]
                material_label = label
                if kind == "terrain":
                    terrain_value, terrain_label = value, label
                else:
                    edge_value, edge_label = value, label
            elif button in sideButtons:
                label, (side,) = sideButtons[button]
                side_label = label
            elif button in transformButtons:
                _, (name,) = transformButtons[button]
                if stamp is not None:
                    stamp = TRANSFORMS[name](stamp)       # only the copy changes, not the map
            update_status()

        elif event.type == pygame.MOUSEBUTTONDOWN and map_rect.collidepoint(event.pos):
            if event.button == 2:
                panning = True
            elif mode in ("room", "select"):
                if event.button == 1:
                    drag_start = cell_at(event.pos)
                    if mode == "select":
                        sel = stamp = stamp_pos = None    # a new drag drops the old selection
                elif event.button == 3:
                    drag_start = None                     # right-click cancels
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
                        link_from = None  # cancel a half-made link
                    else:
                        # Check for existing link using new key format
                        from portals import abs_to_chunk_local
                        cx, cy, lx, ly = abs_to_chunk_local(x, y)
                        if (cx, cy, lx, ly, s) in m.links:
                            snapshot()
                            m.remove_link(x, y, s)
                            dirty = True
                    update_status()
            elif event.button in (1, 3):
                snapshot()                     # one undo step per stroke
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
                sel = stamp = stamp_pos = None            # cancel: the map was never touched
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and stamp is not None:
                snapshot()                                # apply the transformed stamp
                clear_region(m, *sel)                     # old footprint first...
                paste_stamp(m, stamp, *stamp_pos)         # ...then the new one
                m.save(path)
                dirty = False
                sel = stamp = stamp_pos = None
            elif event.key in nudge and stamp is not None:
                stamp_pos = (stamp_pos[0] + nudge[event.key][0],
                             stamp_pos[1] + nudge[event.key][1])

    # paint while the button is held
    if painting and over_map:
        if paint(mouse_pos, erase=(painting == "erase")):
            dirty = True

    manager.update(dt)

    # ---- draw ----
    screen.fill(background)
    screen.set_clip(map_rect)                  # keep the map out from under the panel
    drawMap(screen, m, cam_x, cam_y, size, show_chunks)
    draw_links(screen, m, cam_x, cam_y, size)
    tpath = tokens_path(path)
    tokens = load_tokens(tpath) or []
    for token in tokens:
        token.drawToken(screen, size, cam_x, cam_y)
    if mode == "link" and link_from is not None:
        x, y, s = link_from
        a, b = edge_endpoints(x, y, s)
        pygame.draw.line(screen, highlight,
                         grid_to_screen(a[0], a[1], size, cam_x, cam_y),
                         grid_to_screen(b[0], b[1], size, cam_x, cam_y), 6)
        mid = side_midpoint((x, y), s)
        pygame.draw.line(screen, highlight,
                         grid_to_screen(mid[0], mid[1], size, cam_x, cam_y), mouse_pos, 2)
    if over_map and stamp is None:
        draw_hover(mouse_pos)
    if drag_start is not None:
        draw_drag_rect(drag_start, mouse_pos)
    if stamp is not None:
        sx, sy = grid_to_screen(sel[0], sel[1], size, cam_x, cam_y)
        pygame.draw.rect(screen, sourceColour,         # where the selection came from
                         (sx, sy, (sel[2] - sel[0] + 1) * size, (sel[3] - sel[1] + 1) * size), 2)
        draw_stamp_preview(stamp, *stamp_pos)
    screen.set_clip(None)

    pygame.draw.rect(screen, panelColour, (0, 0, PANEL_W, h))
    manager.draw_ui(screen)
    pygame.display.flip()

if dirty:
    m.save(path)
pygame.quit()