"""
mapviewer.py - DM and player map viewers.

DM mode:  top-down map + token manager panel on the left.
Player mode: fullscreen on second monitor, camera follows the party.

UI is now driven by viewer_dm_ui.json / viewer_player_ui.json via ui_manager.py
"""
import sys
from map import *
from render import drawMap, draw_shadows, background, draw_links, cell_visible
from tokens import *
import copy
from collections import Counter
from types import SimpleNamespace
from unfold import room_cells, unfold, build
from ui_manager import UIManager


# Arguments: mapviewer.py <map_path> <mode>
# Default to dm mode if not specified
if len(sys.argv) >= 3:
    map_path_arg = sys.argv[1]
    mode = sys.argv[2]
elif len(sys.argv) == 2:
    map_path_arg = sys.argv[1]
    mode = "dm"
else:
    map_path_arg = None
    mode = "dm"
print("mode is", mode, "map:", map_path_arg)


MIN_SIZE, MAX_SIZE = 16, 100
PANEL_W = 340
BTN_W = 200

class Quadrant:
    """One screen quadrant for player view.

    Tracks a focused token, its own unfolded map, camera position, zoom,
    and an offscreen surface. Each quadrant renders independently so that
    shadow calculations and unfoldings are per-quadrant rather than global,
    avoiding the layering issues that come from folding all tokens into one
    global unfolding.
    """

    def __init__(self, rect,mappath):
        self.rect = rect
        self.surface = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
        self.focused_token = None
        self.focused_token_list = []
        self.unfolded = Map()
        self.instances = []
        self.size = 40
        self.needs_rebuild = True
        self.rebuild_key = None
        self.debug = None
        self.mappath = mappath




    def focus_token(self,token):
        self.focused_token = token
        self.focused_token_list.append(self.focused_token)
        self.needs_rebuild = True

    def rebuild_unfolding(self, m, max_depth=4):
        """Build this quadrant's unfolding from its focused token's room."""
        if self.focused_token is None:
            self.instances = []
            self.unfolded = Map()
            self.needs_rebuild = False
            return
        print("unfolding")
        start = (self.focused_token.x, self.focused_token.y)
        room = frozenset(room_cells(m, start))
        if not room:
            self.instances = []
            self.unfolded = Map()
            self.needs_rebuild = False
            return

        anchor = next(iter(room))
        print(f"quadrant {self.rect.topleft}: token {start}, "
              f"room {min(room)}, {len(room)} cells, map v{m.version}")
        self.instances = build(m, unfold(m, anchor, max_depth), self.unfolded)
        print("   built (room, depth):", [(min(r), d) for r, tf, d in self.instances])
        self.needs_rebuild = False

    def displayed_positions(self, x, y):
        """Every place a real cell appears in this view, shallowest first."""
        if not self.instances:
            return [(x, y)]
        copies = sorted((depth, n, tf.cell((x, y)))
                        for n, (room, tf, depth) in enumerate(self.instances)
                        if (x, y) in room)
        return [cell for _, _, cell in copies]

    def ghost_at(self, token, x, y):
        """A copy of a token at a displayed position; the real one doesn't move."""
        ghost = copy.copy(token)
        ghost.x, ghost.y = x, y
        return ghost

    def draw(self, screen, map, tokens, unfold_depth):
        surface = self.surface
        surface.fill((0, 0, 0, 0))
        focus = self.focused_token
        if focus is None:
            return
        latest = {t.id: t for t in tokens or []}
        self.focused_token = latest.get(self.focused_token.id, self.focused_token)
        self.focused_token_list = [latest.get(t.id, t) for t in self.focused_token_list]
        focus = self.focused_token


        key = (focus.x, focus.y, map.version)
        if self.needs_rebuild or key != self.rebuild_key:
            self.rebuild_unfolding(map, unfold_depth)
            self.rebuild_key = key



        view_map = self.unfolded if self.instances else map

        viewers = []
        for t in self.focused_token_list:
            positions = self.displayed_positions(t.x, t.y)
            if positions:
                viewers.append(self.ghost_at(t ,*positions[0]))

        #camera follows the main focused token
        positions = self.displayed_positions(focus.x, focus.y)
        if not positions:
            return
        fx,fy = positions[0]

        cam_x = fx * self.size - self.rect.width / 2
        cam_y = fy * self.size - self.rect.height / 2

        #Draw the map with cell culling based on an invisible shadow mask
        shadow_surface = draw_shadows(surface, view_map, viewers,self.size,cam_x,cam_y,makesurface=True)
        drawMap(surface, view_map, cam_x,cam_y, self.size, False, True, True, shadow_surface)

        for token in tokens or []:
            for x, y in self.displayed_positions(token.x, token.y):
                self.ghost_at(token, x, y).drawToken(surface, self.size, cam_x, cam_y)

        #draw shadows for quadrant
        draw_shadows(surface,view_map,self.focused_token_list,self.size,cam_x,cam_y,shadow_alpha=255,scale=1.0,makesurface=False)

        info = (focus.x, focus.y, map.version, id(map), id(focus))
        if info != self.debug:
            self.debug = info
            print("x, y, version, map, token:", info)
        screen.blit(surface, (self.rect.x,self.rect.y))
        pygame.draw.rect(screen, (200, 200, 200), self.rect, width=3)









def main():
    print("Getting map")
    # Use the map passed on the command line (from main.py) instead of asking again
    if map_path_arg and os.path.exists(map_path_arg):
        path = map_path_arg
    else:
        if map_path_arg:
            print(f"Map file not found: {map_path_arg}")
        path = pickMapFile()
        if not path:
            print("No map selected, exiting.")
            return

    pygame.init()
    if mode == "player":
        # Try second monitor, fallback to primary
        try:
            screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN, display=1)
        except:
            screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        pygame.mouse.set_visible(False)
    else:
        screen = pygame.display.set_mode((1000 + PANEL_W, 700))
    pygame.display.set_caption(f"VTT - {'DM View' if mode == 'dm' else 'Player View'}")
    clock = pygame.time.Clock()

    screen_w, screen_h = screen.get_size()
    m = Map()
    m.load(path)

    last_mtime = os.path.getmtime(path)

    SIDE_KEYS = {pygame.K_UP: "N", pygame.K_DOWN: "S", pygame.K_LEFT: "W", pygame.K_RIGHT: "E"}
    selected = None
    tpath = tokens_path(path)

    # ---- Load tokens ----
    tokens = load_tokens(tpath) or []
    if not tokens:
        default_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tokens.json")
        default_tokens = load_tokens(default_path) or []
        if default_tokens:
            tokens = default_tokens
            print(f"loaded {len(tokens)} default tokens from tokens.json")
        else:
            tokens = []
    if tokens:
        print(f"loaded {len(tokens)} tokens from {os.path.basename(tpath)}")

    players = [t for t in tokens if t.faction == Faction.Player]

    # ---- Quadrants (player mode only) ----
    quadrants = []
    if mode == "player":
        qw, qh = screen_w // 2, screen_h // 2
        quadrants = [
            Quadrant(pygame.Rect(0, 0, qw, qh),path),
            Quadrant(pygame.Rect(qw, 0, qw, qh),path),
            Quadrant(pygame.Rect(0, qh, qw, qh),path),
            Quadrant(pygame.Rect(qw, qh, qw, qh),path),
        ]
        # Assign players to quadrants round-robin
        for i, p in enumerate(players):
            quadrants[i % 4].focus_token(p)



    # ---- Portal unfolding (player view only) ----
    unfolded = Map()
    used = []
    viewers = []
    rebuild_key = None
    last_layout_key = None
    UNFOLD_DEPTH = 4

    size = 40
    cam_x, cam_y = (12 * size - PANEL_W, -2 * size) if mode == "dm" else (12 * size, -2 * size)
    show_chunks = True
    show_shadows = True
    running = True
    dragging = False
    dt = 1 / 60.0
    shadow_alpha = 255

    free_move = False

    map_rect = pygame.Rect(PANEL_W, 0, screen_w - PANEL_W, screen_h) if mode == "dm" \
        else screen.get_rect()

    def cell_at(pos):
        return (math.floor((pos[0] + cam_x) / size),
                math.floor((pos[1] + cam_y) / size))

    # click-to-move state
    move_target = None
    preview_path = []
    preview_target = None
    reach_cache = None
    last_tmtime = None

    # ---- Turn order ----
    turn_index = 0

    def turn_order():
        return sorted(tokens, key=lambda t: -t.initiative)

    def current_token():
        order = turn_order()
        if not order:
            return None
        return order[turn_index % len(order)]

    # ---- UI Manager (DM only) ----
    ui = None
    new_token_mode = False
    new_token_pending = None

    if mode == "dm":
        ui = UIManager((screen_w, screen_h))
        ui.build_from_json(os.path.join(os.path.dirname(__file__), "viewer_dm_ui.json"))

    def save_tokens_now():
        save_tokens(tpath, tokens)

    def refresh_ui():
        """Redraw the roster and selected-token stats."""
        if mode != "dm" or ui is None:
            return
        order = turn_order()
        cur = current_token()
        lines = []
        for t in tokens:
            # Escape HTML to prevent <<TURN>> being parsed as a tag
            mark = " &lt;&lt;TURN&gt;&gt;" if cur is not None and t.id == cur.id else ""
            faction_short = t.faction.name[:1].upper()
            lines.append(f"{t.name} [{faction_short}]{mark}")
            lines.append(f"   HP: {t.hp}/{t.max_hp}   Init: {t.initiative}   Spd: {t.speed}   Mov: {t.moved}")
            lines.append("")
        roster_text = "\n".join(lines) if lines else "(no tokens)"
        ui.set_element_text("roster_text", roster_text)

        if selected is not None:
            ui.set_element_text("sel_label", f"Selected: {selected.name}")
            ui.set_element_text("stat_label",
                f"HP {selected.hp}/{selected.max_hp}\n"
                f"Init {selected.initiative}  Spd {selected.speed}\n"
                f"Moved {selected.moved} / {selected.speed}\n"
                f"Pos ({selected.x},{selected.y})")
            ui.set_element_text("hp_entry", str(selected.hp))
            ui.set_element_text("init_entry", str(selected.initiative))
            ui.set_element_text("speed_entry", str(selected.speed))
            ui.enable_element("btn_delete")
        else:
            ui.set_element_text("sel_label", "Selected: none (click a token)")
            ui.set_element_text("hp_entry", "")
            ui.set_element_text("init_entry", "")
            ui.set_element_text("speed_entry", "")
            ui.disable_element("btn_delete")

    if mode == "dm":
        refresh_ui()

    # ---- UI Handlers ----
    def handle_new_enemy(event):
        nonlocal new_token_mode, new_token_pending
        new_token_mode = True
        new_token_pending = None
        ui.show_element("new_token_lbl_name")
        ui.show_element("new_token_name")
        ui.show_element("new_token_lbl_faction")
        ui.show_element("new_token_faction")
        ui.show_element("btn_new_confirm")
        ui.show_element("btn_new_cancel")
        print("DEBUG: new token placement mode - click map to place")

    def handle_new_token_confirm(event):
        nonlocal new_token_mode, new_token_pending
        if new_token_mode:
            name = ui.get_element_text("new_token_name").strip() or "Goblin"
            faction_name = ui.get_element_text("new_token_faction")
            if not faction_name:
                faction_name = "Monster"
            faction = Faction[faction_name]
            faction_colours = {
                "Player": (0, 120, 255),
                "Neutral": (200, 200, 200),
                "Monster": (200, 50, 50),
                "AEGIS": (50, 200, 50),
                "Whispered": (200, 50, 200),
            }
            colour = faction_colours.get(faction_name, (200, 200, 200))
            new_token_pending = {
                "name": name,
                "faction": faction,
                "colour": colour,
            }
            print(f"DEBUG: token '{name}' [{faction_name}] ready - click map to place")
        # Hide input fields; map click will finalize
        ui.hide_element("new_token_lbl_name")
        ui.hide_element("new_token_name")
        ui.hide_element("new_token_lbl_faction")
        ui.hide_element("new_token_faction")
        ui.hide_element("btn_new_confirm")
        ui.hide_element("btn_new_cancel")

    def handle_new_token_cancel(event):
        nonlocal new_token_mode, new_token_pending
        new_token_mode = False
        new_token_pending = None
        ui.hide_element("new_token_lbl_name")
        ui.hide_element("new_token_name")
        ui.hide_element("new_token_lbl_faction")
        ui.hide_element("new_token_faction")
        ui.hide_element("btn_new_confirm")
        ui.hide_element("btn_new_cancel")
        print("DEBUG: new token cancelled")

    def handle_next_turn(event):
        nonlocal turn_index, selected
        turn_index += 1
        cur = current_token()
        if cur is not None:
            cur.reset_turn()
        selected = cur
        save_tokens_now()
        refresh_ui()
        print("turn:", cur.name if cur else "none")

    def handle_delete_selected(event):
        nonlocal selected, turn_index, tokens
        if selected is not None:
            tokens.remove(selected)
            turn_index = max(0, min(turn_index, len(turn_order()) - 1)) if tokens else 0
            selected = None
            save_tokens_now()
            refresh_ui()
            print("DEBUG: token deleted")

    def handle_toggle_free_move(event):
        nonlocal free_move
        free_move = not free_move
        ui.set_element_text("btn_free_move", "Free Move: ON" if free_move else "Free Move: OFF")
        print("free movement:", "ON" if free_move else "OFF")

    def handle_apply_stats(event):
        nonlocal selected
        if selected is not None:
            ok = False
            try:
                selected.hp = int(ui.get_element_text("hp_entry"))
                ok = True
            except ValueError:
                pass
            try:
                selected.initiative = int(ui.get_element_text("init_entry"))
                ok = True
            except ValueError:
                pass
            try:
                selected.speed = int(ui.get_element_text("speed_entry"))
                ok = True
            except ValueError:
                pass
            if ok:
                save_tokens_now()
                refresh_ui()
                print(f"applied stats to {selected.name}")
            else:
                print("apply failed: no valid numeric fields")

    if mode == "dm":
        ui.register_handlers({
            "new_enemy": handle_new_enemy,
            "new_token_confirm": handle_new_token_confirm,
            "new_token_cancel": handle_new_token_cancel,
            "next_turn": handle_next_turn,
            "delete_selected": handle_delete_selected,
            "toggle_free_move": handle_toggle_free_move,
            "apply_stats": handle_apply_stats,
        })

    # ---------------------------------------------------------------- Main Loop
    while running:
        mouse_pos = pygame.mouse.get_pos()
        over_map = map_rect.collidepoint(mouse_pos)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
                continue

            if mode == "dm" and ui:
                ui_handled = ui.process_event(event)

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif mode == "dm":
                    if event.key == pygame.K_c:
                        show_chunks = not show_chunks
                    elif event.key == pygame.K_f:
                        show_shadows = not show_shadows
                    elif event.key == pygame.K_t:
                        free_move = not free_move
                        if ui:
                            ui.set_element_text("btn_free_move", "Free Move: ON" if free_move else "Free Move: OFF")
                        print("free movement:", "ON" if free_move else "OFF")
                    elif event.key in SIDE_KEYS and selected is not None:
                        if selected.try_step(m, SIDE_KEYS[event.key], free_move=free_move):
                            save_tokens_now()
                            move_target = None
                            preview_path = []

            elif mode == "dm":
                if event.type == pygame.MOUSEWHEEL and over_map:
                    gx = (mouse_pos[0] + cam_x) / size
                    gy = (mouse_pos[1] + cam_y) / size
                    size = max(8, min(100, size + event.y * 4))
                    cam_x = gx * size - mouse_pos[0]
                    cam_y = gy * size - mouse_pos[1]

                elif event.type == pygame.MOUSEBUTTONDOWN and over_map:
                    x = math.floor((event.pos[0] + cam_x) / size)
                    y = math.floor((event.pos[1] + cam_y) / size)
                    cell = (x, y)
                    if event.button == 1:
                        if new_token_mode and new_token_pending is not None:
                            p = new_token_pending
                            new_t = Token(p["name"], p["faction"], p["colour"], cell[0], cell[1])
                            tokens.append(new_t)
                            selected = new_t
                            new_token_mode = False
                            new_token_pending = None
                            save_tokens_now()
                            refresh_ui()
                            print(f"DEBUG: placed {new_t.name} at {cell}")
                        else:
                            selected = next((t for t in tokens if (t.x, t.y) == cell), None)
                            move_target = None
                            preview_path = []
                            preview_target = None
                            if selected is not None:
                                print(f"selected {selected.name} at {cell}")
                            else:
                                print(f"no token at cell {cell}")
                        refresh_ui()
                    elif event.button == 2:
                        dragging = True
                    elif event.button == 3 and selected is not None:
                        if free_move:
                            route = m.findpath((selected.x, selected.y), cell)
                        else:
                            remaining = selected.remaining()
                            reach = m.reachable((selected.x, selected.y), remaining)
                            if cell not in reach:
                                route = None
                            else:
                                route = m.findpath((selected.x, selected.y), cell, budget=remaining)

                        if route and len(route) > 1:
                            cur_cell = (selected.x, selected.y)
                            moved_any = False
                            for nxt in route[1:]:
                                for side in ("N", "S", "E", "W"):
                                    nx, ny, _ = neighbor(m, *cur_cell, side)
                                    if (nx, ny) == nxt:
                                        if selected.try_step(m, side, free_move=free_move):
                                            moved_any = True
                                        break
                                cur_cell = nxt
                            if moved_any:
                                save_tokens_now()
                                move_target = cell
                                preview_path = []
                                preview_target = None
                                refresh_ui()
                                print("moved", selected.name, "to", cell)

                elif event.type == pygame.MOUSEBUTTONUP:
                    if event.button == 2:
                        dragging = False

                elif event.type == pygame.MOUSEMOTION:
                    if dragging:
                        cam_x -= event.rel[0]
                        cam_y -= event.rel[1]
                    elif selected is not None:
                        rect = screen.get_rect()
                        if rect.collidepoint(event.pos):
                            cell = cell_at(event.pos)
                            if cell != preview_target:
                                preview_target = cell
                                if cell == (selected.x, selected.y):
                                    preview_path = []
                                else:
                                    budget = 9999 if free_move else selected.remaining()
                                    preview_path = m.findpath((selected.x, selected.y), cell, budget=budget) or []

        # ---- Player mode: poll token file ----
        if mode == "player":
            try:
                t = os.path.getmtime(tpath)
            except OSError:
                t = None
            if t is not None and t != last_tmtime:
                new = load_tokens(tpath)
                if new is not None:
                    tokens = new
                    players = [tk for tk in tokens if tk.faction == Faction.Player]
                    last_tmtime = t


            # if players:
            #     for quadrant in quadrants:
            #         positions_key = (tuple((p.x, p.y) for p in players), m.version)
            #         if positions_key != rebuild_key:
            #             rebuild_key = positions_key
            #             rooms = [r for r in (frozenset(room_cells(m, (p.x, p.y))) for p in players) if r]
            #             if rooms:
            #                 anchor = Counter(rooms[::-1]).most_common(1)[0][0]
            #                 layout_key = (anchor, m.version)
            #                 if layout_key != last_layout_key:
            #                     last_layout_key = layout_key
            #                     used = build(m, unfold(m, next(iter(anchor)), UNFOLD_DEPTH), unfolded)
            #             else:
            #                 used, last_layout_key = [], None
            #             viewers = []
            #             for p in players:
            #                 copies = [(depth, n, tf.cell((p.x, p.y)))
            #                           for n, (room, tf, depth) in enumerate(used) if (p.x, p.y) in room]
            #                 if copies:
            #                     _, _, (cx, cy) = min(copies)
            #                     viewers.append(SimpleNamespace(id=p.id, name=p.name, x=cx, y=cy))
            # else:
            #     used, viewers = [], []
            #     rebuild_key = last_layout_key = None

            # ---- Auto-camera for player view ----
            cam_src = viewers or players
            if cam_src:
                xs = [t.x + 0.5 for t in cam_src]
                ys = [t.y + 0.5 for t in cam_src]
                margin = 3
                need_w = (max(xs) - min(xs)) + 2 * margin
                need_h = (max(ys) - min(ys)) + 2 * margin
                target_size = clamp(min(screen_w / need_w, screen_h / need_h), MIN_SIZE, MAX_SIZE)

                centre_x = (min(xs) + max(xs)) / 2
                centre_y = (min(ys) + max(ys)) / 2
                target_cam_x = centre_x * target_size - screen_w / 2
                target_cam_y = centre_y * target_size - screen_h / 2

                size += (target_size - size) * 0.1
                cam_x += (target_cam_x - cam_x) * 0.1
                cam_y += (target_cam_y - cam_y) * 0.1
                if abs(target_cam_x - cam_x) < 0.5:
                    cam_x = target_cam_x
                if abs(target_cam_y - cam_y) < 0.5:
                    cam_y = target_cam_y
                if abs(target_size - size) < 0.5:
                    size = target_size

        # ---- Draw ----
        use_unfolded = mode == "player" and bool(viewers)
        view_map = unfolded if use_unfolded else m
        view_players = viewers if use_unfolded else players

        screen.fill(background)
        screen.set_clip(map_rect)
        mask = draw_shadows(screen, view_map, view_players, size, cam_x, cam_y, shadow_alpha=0, scale=1,
                                   makesurface=True)

        mtime = os.path.getmtime(path)
        if mtime != last_mtime:
            print("loading map")
            try:
                m.load(path)
            except (OSError, ValueError):
                pass  # half-saved file: retry next frame
            else:
                last_mtime = mtime
                for q in quadrants:
                    q.needs_rebuild = True

        if mode=="dm":
            drawMap(screen, view_map, cam_x, cam_y, size, False, terrain_on=True,shadowSurf=None)
        else:
            for quadrant in quadrants:
                quadrant.draw(screen, m, tokens, UNFOLD_DEPTH)

        screen.set_clip(None)

        if mode == "dm":
            draw_links(screen, m, cam_x, cam_y, size)

        cur_tok = current_token() if mode == "dm" else None

        if use_unfolded:
            for token in tokens:
                # for room, tf, depth in used:
                #     if (token.x, token.y) not in room:
                #         continue
                #     cx, cy = tf.cell((token.x, token.y))
                #     if token.faction != Faction.Player and not cell_visible(mask, cx, cy, size, cam_x, cam_y):
                #         continue
                #     ghost = copy.copy(token)
                #     ghost.x, ghost.y = cx, cy
                #     ghost.heading = tf.side(token.heading)
                #     ghost.drawToken(screen, size, cam_x, cam_y)
                pass
        else:
            for token in tokens:
                if mode == "player":
                    # if token.faction != Faction.Player:
                    #     if not cell_visible(mask, token.x, token.y, size, cam_x, cam_y):
                    #         continue
                    pass
                elif mode == "dm":
                    if mask is not None and not cell_visible(mask, token.x, token.y, size, cam_x, cam_y):
                        shadow_alpha = 90
                    else:
                        shadow_alpha = 255

                    sx, sy = token.drawToken(screen, size, cam_x, cam_y)

                if shadow_alpha < 255:
                    overlay = pygame.Surface((int(size * 0.7), int(size * 0.7)), pygame.SRCALPHA)
                    overlay.fill((0, 0, 0, 255 - shadow_alpha))
                    screen.blit(overlay, (int(sx - size * 0.35), int(sy - size * 0.35)))

                if cur_tok is not None and token.id == cur_tok.id:
                    pygame.draw.circle(screen, (0, 150, 255), (int(sx), int(sy)), int(size * 0.45), 3)
                elif selected is not None and token.id == selected.id:
                    pygame.draw.circle(screen, (255, 240, 60), (int(sx), int(sy)), int(size * 0.45), 3)


        if show_shadows:
            if mode == "dm":
                draw_shadows(screen, view_map, view_players, size, cam_x, cam_y, shadow_alpha=128, scale=1)

        if mode == "dm" and selected is not None:
            budget = 9999 if free_move else selected.remaining()
            key = (selected.x, selected.y, budget, m.version)
            if reach_cache is None or reach_cache[0] != key:
                reach_cache = (key, m.reachable((selected.x, selected.y), budget))
            reach_cells = reach_cache[1]
            ov = pygame.Surface((screen_w, screen_h), pygame.SRCALPHA)
            for (rx, ry) in reach_cells:
                sx = rx * size - cam_x
                sy = ry * size - cam_y
                if sx > screen_w or sy > screen_h or sx + size < 0 or sy + size < 0:
                    continue
                pygame.draw.rect(ov, (90, 200, 90, 70), (sx, sy, size, size))
            screen.blit(ov, (0, 0))

            if preview_path:
                pts = [grid_to_screen(x + 0.5, y + 0.5, size, cam_x, cam_y) for (x, y) in preview_path]
                if len(pts) > 1:
                    pygame.draw.lines(screen, (255, 240, 60), False, pts, 3)
                for px, py in pts:
                    pygame.draw.circle(screen, (255, 240, 60), (int(px), int(py)), 5, 2)
            if move_target is not None:
                mx, my = grid_to_screen(move_target[0] + 0.5, move_target[1] + 0.5, size, cam_x, cam_y)
                pygame.draw.circle(screen, (255, 240, 60), (int(mx), int(my)), 8, 3)

        # ---- Player view: initiative bar ----
        if mode == "player" and players:
            order = turn_order()
            font = pygame.font.Font(None, 26)
            bar_h = 34
            pygame.draw.rect(screen, (30, 30, 40), (0, 0, screen_w, bar_h))
            pygame.draw.line(screen, (100, 100, 120), (0, bar_h), (screen_w, bar_h), 2)
            ox = 10
            for t in order:
                initials = t.name.split()[0][:2].upper() + t.name.split()[-1][:2].upper() \
                    if len(t.name.split()) > 1 else t.name[:4].upper()
                highlight = t.id == players[0].id if players else False
                color = (255, 240, 60) if highlight else (180, 180, 180)
                txt = font.render(f"{initials}  Init{t.initiative}", True, color)
                screen.blit(txt, (ox, 6))
                ox += txt.get_width() + 24
                if ox > screen_w - 20:
                    break

        if mode == "dm" and ui:
            ui.update(dt)
            ui.draw(screen)

        pygame.display.flip()
        dt = clock.tick(60) / 1000.0


    pygame.quit()


if __name__ == "__main__":
    main()