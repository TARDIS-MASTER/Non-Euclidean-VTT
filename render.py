"""
Render.py the file that holds the rendering functions
"""

from map import *
from helpers import grid_to_screen, shadow_quad, tangent_corners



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


def drawMap(screen, m, cam_x, cam_y, size, show_chunks, terrain_on=True, edges_on=True):
    w,h = screen.get_size()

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

                # skip all offscreen tiles
                if sx > w or sy > h or sx + size < 0 or sy + size < 0:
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

def get_surface(name, size):
    surf = _surfaces.get(name)
    if surf is None or surf.get_size() != size:      # first use, or the window changed size
        surf = pygame.Surface(size, pygame.SRCALPHA)
        _surfaces[name] = surf
    return surf


def dist2(viewer, px, py):
        return (px - viewer[0]) ** 2 + (py - viewer[1]) ** 2


_item_cache = {}


def seg_dist2(viewer, a, b):
    """Squared distance from the viewer to the nearest point on segment a-b."""
    px = max(min(a[0], b[0]), min(viewer[0], max(a[0], b[0])))
    py = max(min(a[1], b[1]), min(viewer[1], max(a[1], b[1])))
    return (px - viewer[0]) ** 2 + (py - viewer[1]) ** 2


def player_items(m, p, radius):
    """Sorted segment list for one player. Only rebuilt when they move or the map changes."""
    key = (int(p.x), int(p.y), m.version, radius)
    cached = _item_cache.get(p.name)
    if cached and cached[0] == key:
        return cached[1]

    viewer = (p.x + 0.5, p.y + 0.5)
    items = []
    for a, b, kind, into in m.merged_segments(int(p.x), int(p.y), radius):
        items.append((seg_dist2(viewer, a, b), a, b, kind, into))
    items.sort(key=lambda item: item[0], reverse=True)        # farthest first

    _item_cache[p.name] = (key, items)
    return items


def draw_shadows(screen, m, players, size, cam_x, cam_y, shadow_alpha=255, scale=1.0):
    if not players:
        return
    t_start = time.perf_counter()
    w, h = screen.get_size()

    # nothing changed since last frame: reuse the finished mask
    global _last_key
    key = (tuple((p.x, p.y) for p in players), m.version, round(size, 1),
           int(cam_x), int(cam_y), w, h, scale, shadow_alpha)
    if key == _last_key:
        out = _surfaces["out"] if scale != 1.0 else _surfaces["combined"]
        out.set_alpha(shadow_alpha)
        screen.blit(out, (0, 0))
        print_time = time.perf_counter() - t_start
        print(f"{time.perf_counter() - t_start:.5f}ms Total")
        return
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

    out.set_alpha(shadow_alpha)
    screen.blit(out, (0, 0))

    print(f"items {t_items * 1000:5.1f}  draw {t_draw * 1000:5.1f}  "
          f"total {(time.perf_counter() - t_start) * 1000:5.1f} ms")
