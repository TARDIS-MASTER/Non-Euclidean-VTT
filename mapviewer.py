"""mapviewer.py - DM and player map viewers.

DM mode:  top-down map + token manager panel on the left.
Player mode: fullscreen on second monitor, camera follows the party.

The two modes coordinate through files: the DM view writes the token file,
the player view polls its modification time.
"""
import math
import os
import sys
import tkinter as tk
from tkinter import filedialog

import pygame
import pygame_gui

from map import *
from render import drawMap, draw_shadows, background, tokenColour, draw_links, cell_visible
from helpers import pickMapFile, grid_to_screen
from tokens import *
import copy
from collections import Counter
from types import SimpleNamespace
from unfold import room_cells, unfold, build


mode = sys.argv[1] if len(sys.argv) > 1 else "dm"
map_path_arg = sys.argv[2] if len(sys.argv) > 2 else None
print("mode is", mode)


MIN_SIZE, MAX_SIZE = 16, 100        # pixels per cell
PANEL_W = 340                       # DM token-manager panel width
BTN_W = 200



def main():
    print("Getting map")
    path = pickMapFile()



    pygame.init()
    if mode == "player":
        screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN, display=1)
        pygame.mouse.set_visible(False)
    else:
        # DM view: map area plus token-manager panel on the left.
        screen = pygame.display.set_mode((1000 + PANEL_W, 700))
    clock = pygame.time.Clock()

    screen_w, screen_h = screen.get_size()
    m = Map()
    m.load(path)

    last_mtime = os.path.getmtime(path)

    SIDE_KEYS = {pygame.K_UP: "N", pygame.K_DOWN: "S", pygame.K_LEFT: "W", pygame.K_RIGHT: "E"}
    selected = None
    tpath = tokens_path(path)

    # ---- load tokens: prefer the map's .tokens.json, fall back to tokens.json defaults.
    tokens = load_tokens(tpath) or []
    if not tokens:
        # fall back to the starter party file next to this script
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
    # ---- portal unfolding (player view only) ----
    unfolded = Map()  # one scratch Map reused by build(). Never recreate it: render caches key on its version.
    used = []  # [(room, transform, depth)] laid out around the anchor room
    viewers = []  # one stand-in per player, at their closest copy, in the unfolded frame
    rebuild_key = None
    last_layout_key = None
    UNFOLD_DEPTH = 2

    size = 40
    # Shift the map right so it starts at the panel's right edge (DM only).
    cam_x, cam_y = (12 * size - PANEL_W, -2 * size) if mode == "dm" else (12 * size, -2 * size)
    show_chunks = True
    show_shadows = True
    running = True
    dragging = False
    dt = 1 / 60.0
    shadow_alpha = 255

    # ---- free movement mode: when True, movement budget is not enforced.
    free_move = False

    map_rect = pygame.Rect(PANEL_W, 0, screen_w - PANEL_W, screen_h) if mode == "dm" \
        else screen.get_rect()

    def cell_at(pos):
        return (math.floor((pos[0] + cam_x) / size),
                math.floor((pos[1] + cam_y) / size))

    # click-to-move state
    move_target = None          # (x, y) cell the selected token is moving toward
    preview_path = []           # path from selected token to the hovered cell
    preview_target = None       # last cell preview_path was computed for
    reach_cache = None          # ((x, y, remaining, version), set of reachable cells)
    last_tmtime = None          # token-file mtime last seen in player mode

    # ---- turn order ----
    turn_index = 0              # index into the initiative-sorted turn order

    def turn_order():
        return sorted(tokens, key=lambda t: -t.initiative)

    def current_token():
        order = turn_order()
        if not order:
            return None
        return order[turn_index % len(order)]

    # ---- DM token-manager UI ----
    manager = None
    roster_text_box = None
    sel_label = None
    stat_label = None
    hp_entry = None
    init_entry = None
    speed_entry = None
    btn_new = btn_next = btn_del = btn_apply = btn_free_move = None
    # new-token creation state
    new_token_mode = False            # True when waiting for a map click to place
    new_token_pending = None          # pending token data waiting for map placement
    new_token_name_entry = None       # UITextEntryLine for the name
    new_token_faction_menu = None     # UIDropDownMenu for faction
    btn_new_confirm = btn_new_cancel = None

    if mode == "dm":
        manager = pygame_gui.UIManager((screen_w, screen_h))
        panel = pygame_gui.elements.UIPanel(
            pygame.Rect(0, 0, PANEL_W, screen_h), manager=manager)

        # Everything inside the panel lives in a scrolling container so the
        # whole UI fits regardless of screen height.
        scroll = pygame_gui.elements.UIScrollingContainer(
            pygame.Rect(0, 0, PANEL_W, screen_h), manager=manager,
            container=panel)

        # Roster text box (multi-line, scrollable).
        # UITextBox handles wrapping and scrolling natively, unlike UILabel.
        roster_text_box = pygame_gui.elements.UITextBox(
            html_text="",
            relative_rect=pygame.Rect(10, 10, PANEL_W - 30, 260),
            manager=manager,
            container=scroll)

        sel_label = pygame_gui.elements.UILabel(
            pygame.Rect(10, 280, PANEL_W - 20, 22), "Selected: none",
            manager=manager, container=scroll)

        stat_label = pygame_gui.elements.UILabel(
            pygame.Rect(10, 306, PANEL_W - 20, 60), "", manager=manager,
            container=scroll)

        # ---- direct value entry fields ----
        entry_y = 395
        pygame_gui.elements.UILabel(
            pygame.Rect(10, entry_y, 60, 20), "HP:", manager=manager,
            container=scroll)
        hp_entry = pygame_gui.elements.UITextEntryLine(
            pygame.Rect(70, entry_y - 4, 100, 24), manager=manager,
            container=scroll)

        pygame_gui.elements.UILabel(
            pygame.Rect(10, entry_y + 34, 60, 20), "Init:", manager=manager,
            container=scroll)
        init_entry = pygame_gui.elements.UITextEntryLine(
            pygame.Rect(70, entry_y + 30, 100, 24), manager=manager,
            container=scroll)

        pygame_gui.elements.UILabel(
            pygame.Rect(10, entry_y + 68, 60, 20), "Spd:", manager=manager,
            container=scroll)
        speed_entry = pygame_gui.elements.UITextEntryLine(
            pygame.Rect(70, entry_y + 64, 100, 24), manager=manager,
            container=scroll)

        btn_apply = pygame_gui.elements.UIButton(
            pygame.Rect(180, entry_y + 64, 140, 24), "Apply", manager=manager,
            container=scroll)

        btn_y = entry_y + 110
        btn_new = pygame_gui.elements.UIButton(
            pygame.Rect(10, btn_y, BTN_W, 30), "New Enemy", manager=manager,
            container=scroll)
        btn_next = pygame_gui.elements.UIButton(
            pygame.Rect(10, btn_y + 36, BTN_W, 30), "Next Turn", manager=manager,
            container=scroll)
        btn_del = pygame_gui.elements.UIButton(
            pygame.Rect(10, btn_y + 72, BTN_W, 30), "Delete Selected", manager=manager,
            container=scroll)

        # New-token creation fields (hidden until "New Enemy" is clicked).
        new_token_label = pygame_gui.elements.UILabel(
            pygame.Rect(10, btn_y + 148, BTN_W, 20), "New token name:",
            manager=manager, container=scroll)
        new_token_name_entry = pygame_gui.elements.UITextEntryLine(
            pygame.Rect(10, btn_y + 168, BTN_W, 24),
            manager=manager, container=scroll)
        new_token_name_entry.set_text("Goblin")

        pygame_gui.elements.UILabel(
            pygame.Rect(10, btn_y + 196, BTN_W, 20), "Faction:",
            manager=manager, container=scroll)
        new_token_faction_menu = pygame_gui.elements.UIDropDownMenu(
            options_list=[f.name for f in Faction],
            starting_option="Monster",
            relative_rect=pygame.Rect(10, btn_y + 216, BTN_W, 24),
            manager=manager, container=scroll)

        btn_new_confirm = pygame_gui.elements.UIButton(
            pygame.Rect(10, btn_y + 244, 100, 24), "Place on map", manager=manager,
            container=scroll)
        btn_new_cancel = pygame_gui.elements.UIButton(
            pygame.Rect(120, btn_y + 244, 100, 24), "Cancel", manager=manager,
            container=scroll)

        # Hide the new-token fields until needed.
        for el in (new_token_label, new_token_name_entry,
                   new_token_faction_menu, btn_new_confirm, btn_new_cancel):
            el.hide()

        btn_free_move = pygame_gui.elements.UIButton(
            pygame.Rect(10, btn_y + 276, BTN_W, 30), "Free Move: OFF", manager=manager,
            container=scroll)

        # Total content height so the scroll container knows how far to scroll.
        scroll.set_scrollable_area_dimensions((PANEL_W - 10, btn_y + 310))

    def save_tokens_now():
        save_tokens(tpath, tokens)

    def refresh_ui():
        """Redraw the roster and selected-token stats."""
        if stat_label is None or roster_text_box is None:
            return  # player mode has no token-manager UI
        order = turn_order()
        cur = current_token()
        lines = []
        for t in tokens:
            mark = " <<TURN>>" if cur is not None and t.id == cur.id else ""
            faction_short = t.faction.name[:1].upper()
            lines.append(
                f"{t.name} [{faction_short}]{mark}")
            lines.append(
                f"   HP: {t.hp}/{t.max_hp}   Init: {t.initiative}   "
                f"Spd: {t.speed}   Mov: {t.moved}")
            lines.append("")  # blank line between tokens
        roster_text = "\n".join(lines) if lines else "(no tokens)"
        roster_text_box.set_text(roster_text)

        if selected is not None:
            sel_label.set_text(f"Selected: {selected.name}")
            stat_label.set_text(
                f"HP {selected.hp}/{selected.max_hp}\n"
                f"Init {selected.initiative}  Spd {selected.speed}\n"
                f"Moved {selected.moved} / {selected.speed}\n"
                f"Pos ({selected.x},{selected.y})")
            hp_entry.set_text(str(selected.hp))
            init_entry.set_text(str(selected.initiative))
            speed_entry.set_text(str(selected.speed))
            btn_del.enable()
        else:
            sel_label.set_text("Selected: none (click a token)")
            hp_entry.set_text("")
            init_entry.set_text("")
            speed_entry.set_text("")
            btn_del.disable()

    if mode == "dm":
        refresh_ui()

    while running:
        mouse_pos = pygame.mouse.get_pos()
        over_map = map_rect.collidepoint(mouse_pos)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
                continue

            if mode == "dm":
                manager.process_events(event)

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif mode == "dm":
                    if event.key == pygame.K_c:
                        show_chunks = not show_chunks
                    elif event.key == pygame.K_f:
                        show_shadows = not show_shadows
                    elif event.key == pygame.K_t:
                        # toggle free movement mode on/off
                        free_move = not free_move
                        if btn_free_move is not None:
                            btn_free_move.set_text("Free Move: ON" if free_move else "Free Move: OFF")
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
                            # Place the new token at the clicked cell.
                            p = new_token_pending
                            new_t = Token(
                                p["name"], p["faction"], p["colour"],
                                cell[0], cell[1],
                            )
                            tokens.append(new_t)
                            selected = new_t
                            new_token_mode = False
                            new_token_pending = None
                            new_token_label.hide()
                            new_token_name_entry.hide()
                            new_token_faction_menu.hide()
                            btn_new_confirm.hide()
                            btn_new_cancel.hide()
                            save_tokens_now()
                            refresh_ui()
                            if manager is not None:
                                manager.update(0)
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
                        if manager is not None:
                            manager.update(0)
                    elif event.button == 2:
                        dragging = True
                    elif event.button == 3 and selected is not None:
                        if free_move:
                            # free movement: walk the full path, no budget limit
                            route = m.findpath((selected.x, selected.y), cell)
                        else:
                            remaining = selected.remaining()
                            reach = m.reachable((selected.x, selected.y), remaining)
                            if cell not in reach:
                                route = None
                            else:
                                route = m.findpath((selected.x, selected.y), cell,
                                                   budget=remaining)

                        if route and len(route) > 1:
                            cur_cell = (selected.x, selected.y)
                            moved_any = False
                            for nxt in route[1:]:
                                for side in ("N", "S", "E", "W"):
                                    nx, ny, _ = neighbor(m, *cur_cell, side)
                                    if (nx, ny) == nxt:
                                        if selected.try_step(m, side,
                                                             free_move=free_move):
                                            moved_any = True
                                        break
                                cur_cell = nxt
                            if moved_any:
                                save_tokens_now()
                                move_target = cell
                                preview_path = []
                                preview_target = None
                                refresh_ui()
                                if manager is not None:
                                    manager.update(0)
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
                                    preview_path = m.findpath(
                                        (selected.x, selected.y), cell,
                                        budget=budget) or []

            # ---- token-manager button actions (DM) ----
            if mode == "dm" and event.type == pygame.USEREVENT:
                ui_type = getattr(event, 'user_type', event.type)
                if ui_type == pygame_gui.UI_BUTTON_PRESSED:
                    print(f"DEBUG button pressed: {event.ui_element}")
                    if event.ui_element == btn_new:
                        # Enter new-token placement mode: show fields, wait for map click.
                        new_token_mode = True
                        new_token_label.show()
                        new_token_name_entry.show()
                        new_token_faction_menu.show()
                        btn_new_confirm.show()
                        btn_new_cancel.show()
                        print("DEBUG: new token placement mode - click map to place")
                    elif event.ui_element == btn_new_confirm:
                        if new_token_mode:
                            name = new_token_name_entry.get_text().strip() or "Goblin"
                            faction_name = new_token_faction_menu.selected_option
                            # pygame_gui may return a tuple (option, option) in some versions
                            if isinstance(faction_name, tuple):
                                faction_name = faction_name[0]
                            faction = Faction[faction_name]
                            # Color by faction
                            faction_colours = {
                                "Player": (0, 120, 255),
                                "Neutral": (200, 200, 200),
                                "Monster": (200, 50, 50),
                                "AEGIS": (50, 200, 50),
                                "Whispered": (200, 50, 200),
                            }
                            colour = faction_colours.get(faction_name, (200, 200, 200))
                            # Will be placed on next map click; pre-create with pending flag
                            new_token_pending = {
                                "name": name,
                                "faction": faction,
                                "colour": colour,
                            }
                            print(f"DEBUG: token '{name}' [{faction_name}] ready - click map to place")
                        # Keep placement mode active so the next map click places the token.
                        # Only hide the input fields; the map click will finalize placement.
                        new_token_label.hide()
                        new_token_name_entry.hide()
                        new_token_faction_menu.hide()
                        btn_new_confirm.hide()
                        btn_new_cancel.hide()
                        if manager is not None:
                            manager.update(0)
                    elif event.ui_element == btn_new_cancel:
                        new_token_mode = False
                        new_token_label.hide()
                        new_token_name_entry.hide()
                        new_token_faction_menu.hide()
                        btn_new_confirm.hide()
                        btn_new_cancel.hide()
                        print("DEBUG: new token cancelled")
                        if manager is not None:
                            manager.update(0)
                    elif event.ui_element == btn_next:
                        turn_index += 1
                        cur = current_token()
                        if cur is not None:
                            cur.reset_turn()
                        selected = cur
                        save_tokens_now()
                        refresh_ui()
                        if manager is not None:
                            manager.update(0)
                        print("turn:", cur.name if cur else "none")
                        print("DEBUG: next turn")
                    elif event.ui_element == btn_del and selected is not None:
                        tokens.remove(selected)
                        turn_index = max(0, min(turn_index, len(turn_order()) - 1)) if tokens else 0
                        selected = None
                        save_tokens_now()
                        refresh_ui()
                        if manager is not None:
                            manager.update(0)
                        print("DEBUG: token deleted")
                    elif event.ui_element == btn_free_move:
                        free_move = not free_move
                        btn_free_move.set_text("Free Move: ON" if free_move else "Free Move: OFF")
                        print("free movement:", "ON" if free_move else "OFF")
                        print("DEBUG: free move toggled")
                    elif event.ui_element == btn_apply and selected is not None:
                        ok = False
                        try:
                            selected.hp = int(hp_entry.get_text())
                            ok = True
                        except ValueError:
                            pass
                        try:
                            selected.initiative = int(init_entry.get_text())
                            ok = True
                        except ValueError:
                            pass
                        try:
                            selected.speed = int(speed_entry.get_text())
                            ok = True
                        except ValueError:
                            pass
                        if ok:
                            save_tokens_now()
                            refresh_ui()
                            if manager is not None:
                                manager.update(0)
                            print(f"applied stats to {selected.name}")
                        else:
                            print("apply failed: no valid numeric fields")
                elif ui_type == pygame_gui.UI_TEXT_ENTRY_CHANGED:
                    pass  # values applied via the Apply button

        if mode == "player":
            # each frame, reload the token file if the DM view changed it
            try:
                t = os.path.getmtime(tpath)
            except OSError:
                t = None  # file doesn't exist yet
            if t is not None and t != last_tmtime:
                new = load_tokens(tpath)
                if new is not None:  # only accept a good read
                    tokens = new
                    players = [tk for tk in tokens if tk.faction == Faction.Player]
                    last_tmtime = t

            # ---- lay out the rooms connected to the majority room ----
            if players:
                positions_key = (tuple((p.x, p.y) for p in players), m.version)
                if positions_key != rebuild_key:
                    rebuild_key = positions_key
                    rooms = [r for r in (frozenset(room_cells(m, (p.x, p.y))) for p in players) if r]
                    if rooms:
                        anchor = Counter(rooms[::-1]).most_common(1)[0][
                            0]  # majority room; a tie goes to the last player
                        layout_key = (anchor, m.version)
                        if layout_key != last_layout_key:  # re-unfold only if the anchor room or the map changed
                            last_layout_key = layout_key
                            used = build(m, unfold(m, next(iter(anchor)), UNFOLD_DEPTH), unfolded)
                    else:
                        used, last_layout_key = [], None
                    viewers = []
                    for p in players:
                        copies = [(depth, n, tf.cell((p.x, p.y)))
                                  for n, (room, tf, depth) in enumerate(used) if (p.x, p.y) in room]
                        if copies:
                            _, _, (cx, cy) = min(copies)  # the copy closest to the anchor room
                            viewers.append(SimpleNamespace(id=p.id, name=p.name, x=cx, y=cy))
            else:
                used, viewers = [], []
                rebuild_key = last_layout_key = None

            cam_src = viewers or players
            if cam_src:
                xs = [t.x + 0.5 for t in cam_src]
                ys = [t.y + 0.5 for t in cam_src]
                margin = 3  # cells of space around the party

                need_w = (max(xs) - min(xs)) + 2 * margin
                need_h = (max(ys) - min(ys)) + 2 * margin
                target_size = clamp(min(screen_w / need_w, screen_h / need_h), MIN_SIZE, MAX_SIZE)

                centre_x = (min(xs) + max(xs)) / 2
                centre_y = (min(ys) + max(ys)) / 2
                target_cam_x = centre_x * target_size - screen_w / 2  # matches grid_to_screen
                target_cam_y = centre_y * target_size - screen_h / 2

                # smoothing, so the camera glides instead of snapping
                size += (target_size - size) * 0.1
                cam_x += (target_cam_x - cam_x) * 0.1
                cam_y += (target_cam_y - cam_y) * 0.1
                if abs(target_cam_x - cam_x) < 0.5:  cam_x = target_cam_x
                if abs(target_cam_y - cam_y) < 0.5:  cam_y = target_cam_y
                if abs(target_size - size) < 0.5:  size = target_size

        # ---- draw ----
        use_unfolded = mode == "player" and bool(viewers)
        view_map = unfolded if use_unfolded else m
        view_players = viewers if use_unfolded else players
        screen.fill(background)
        screen.set_clip(map_rect)
        drawMap(screen, view_map, cam_x, cam_y, size, show_chunks, terrain_on=True)
        screen.set_clip(None)
        if mode == "dm":
            draw_links(screen, m, cam_x, cam_y, size)
        mask = None
        # --- Tokens ---
        cur_tok = current_token() if mode == "dm" else None
        if use_unfolded:
            for token in tokens:
                for room, tf, depth in used:
                    if (token.x, token.y) not in room:
                        continue
                    cx, cy = tf.cell((token.x, token.y))
                    if token.faction != Faction.Player and not cell_visible(mask, cx, cy, size, cam_x, cam_y):
                        continue
                    ghost = copy.copy(token)  # drawn at the unfolded position; the real token is untouched
                    ghost.x, ghost.y = cx, cy
                    ghost.heading = tf.side(token.heading)
                    ghost.drawToken(screen, size, cam_x, cam_y)
        else:
            for token in tokens:
                # ---- visibility culling ----
                if mode == "player":
                    # Player view: player tokens always show; enemies/neutrals only
                    # if visible in the shadow mask.
                    if token.faction != Faction.Player:
                        if not cell_visible(mask, token.x, token.y, size, cam_x, cam_y):
                            continue
                elif mode == "dm":
                    # DM view: everything shows, but tokens hidden in shadow are
                    # drawn translucent so the DM knows they're obscured.
                    if mask is not None and not cell_visible(mask, token.x, token.y, size, cam_x, cam_y):
                        shadow_alpha = 90  # translucent
                    else:
                        shadow_alpha = 255
                else:
                    shadow_alpha = 255

                sx, sy = token.drawToken(screen, size, cam_x, cam_y)
                # apply translucency for hidden tokens in DM view
                if shadow_alpha < 255:
                    overlay = pygame.Surface((int(size * 0.7), int(size * 0.7)), pygame.SRCALPHA)
                    overlay.fill((0, 0, 0, 255 - shadow_alpha))
                    screen.blit(overlay, (int(sx - size * 0.35), int(sy - size * 0.35)))
                # turn / selection highlight rings
                if cur_tok is not None and token.id == cur_tok.id:
                    pygame.draw.circle(screen, (0, 150, 255), (int(sx), int(sy)),
                                       int(size * 0.45), 3)
                elif selected is not None and token.id == selected.id:
                    pygame.draw.circle(screen, (255, 240, 60), (int(sx), int(sy)),
                                       int(size * 0.45), 3)

        mask = None
        if show_shadows:
            if mode == "dm":
                mask = draw_shadows(screen, view_map, view_players, size, cam_x, cam_y, shadow_alpha=128, scale=1)
            else:
                mask = draw_shadows(screen, view_map, view_players, size, cam_x, cam_y, shadow_alpha=255, scale=1)

        if mode == "dm" and selected is not None:
            # movement range highlight (respects remaining movement budget)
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

            # path preview to the hovered cell
            if preview_path:
                pts = [grid_to_screen(x + 0.5, y + 0.5, size, cam_x, cam_y)
                       for (x, y) in preview_path]
                if len(pts) > 1:
                    pygame.draw.lines(screen, (255, 240, 60), False, pts, 3)
                for px, py in pts:
                    pygame.draw.circle(screen, (255, 240, 60), (int(px), int(py)), 5, 2)
            if move_target is not None:
                mx, my = grid_to_screen(move_target[0] + 0.5, move_target[1] + 0.5,
                                        size, cam_x, cam_y)
                pygame.draw.circle(screen, (255, 240, 60), (int(mx), int(my)), 8, 3)


        # ---- initiative order bar at the top (initials) ----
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

        if mode == "dm":
            manager.update(dt)
            manager.draw_ui(screen)

        pygame.display.flip()
        dt = clock.tick(60) / 1000.0
        mtime = os.path.getmtime(path)
        if mtime != last_mtime:
            print("loading")
            m.load(path)
            last_mtime = mtime

    pygame.quit()


if __name__ == "__main__":
    main()
