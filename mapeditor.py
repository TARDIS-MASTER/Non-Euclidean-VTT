"""
Map editor.py the file that handles editing the map.
"""
import tkinter as tk
import pygame
import pygame_gui
from map import *
from helpers import pickMapFile, saveAsPath
from render import background, drawMap

w,h = 1000,700

m = Map()

pygame.init()
screen = pygame.display.set_mode((w, h))
path = pickMapFile()
clock = pygame.time.Clock()
if path:
   m.load(path)
else:
    path = saveAsPath()
    if not path:
        pygame.quit()



manager = pygame_gui.UIManager((w,h))
panel = pygame_gui.elements.UIPanel(pygame.Rect(0,0,200,h),manager=manager)


material_definitions = [
    ("Floor",      "Walkable floor",   "terrain", walkable),
    ("Wall",       "Solid wall cell",  "terrain", wall),
    ("Difficult",  "Difficult terrain","terrain", diff),
    ("Water",      "Water",            "terrain", water),
    ("Void",       "Erase the cell",   "terrain", void),
    ("Edge wall",  "Wall on an edge",  "edge",    ewall),
    ("Door",       "Door on an edge",  "edge",    edoor),
    ("Open door",  "Open door",        "edge",    edooropen),
    ("Window",     "Window on an edge","edge",    window),
    ("Clear edge", "Remove an edge",   "edge",    none),
]
side_definitions = [
    ("Cell", "Whole cell",  None),
    ("North", "North edge", "N"),
    ("South", "South edge", "S"),
    ("East",  "East edge",  "E"),
    ("West",  "West edge",  "W"),
]


def make_buttons(definitions, start_y):
    buttons = {}
    for i, (label, tip, *rest) in enumerate(definitions):
        button = pygame_gui.elements.UIButton(
            pygame.Rect(0, start_y + i * 30, 180, 30),  # y moves down 30 per button
            label,
            manager=manager,
            container=panel,
            tool_tip_text=tip,
        )
        buttons[button] = rest
    return buttons

materialButtons = make_buttons(material_definitions, 30)
sidey = 30 + len(material_definitions)*30 + 10
sideButtons = make_buttons(side_definitions, sidey+30)


map_rect = pygame.Rect(200, 0, w - 200, h)
size = 40
cam_x, cam_y = 12*size, -2*size
running = True
dragging = False
kind, value, side = "terrain", walkable, None

while running:
    dt = clock.tick(60) / 1000

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False

        manager.process_events(event)
        manager.update(dt)

        manager.process_events(event)
        if event.type == pygame.MOUSEWHEEL:
            size = max(8, min(100, size + event.y * 4))

        elif event.type == pygame_gui.UI_BUTTON_PRESSED:
            if event.ui_element in materialButtons: kind, value = materialButtons[event.ui_element]
            elif event.ui_element in sideButtons: (side,) = sideButtons[event.ui_element]


        elif event.type == pygame.MOUSEBUTTONDOWN and map_rect.collidepoint(event.pos):
            mx, my = event.pos
            x = (mx + cam_x) // size
            y = (my + cam_y) // size
            if event.button == 2:
                dragging = True
        elif event.type == pygame.MOUSEBUTTONUP:
            if event.button == 2:
                dragging = False
            elif event.button == 1:
                m.save(path)
        elif event.type == pygame.MOUSEMOTION:
            if dragging:
                rel_x, rel_y = event.rel
                cam_x -= rel_x
                cam_y -= rel_y
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_s and event.mod & pygame.KMOD_CTRL:
                print("Saving map")


    buttons = pygame.mouse.get_pressed()
    mouse_pos = pygame.mouse.get_pos()
    if buttons[0] and map_rect.collidepoint(mouse_pos):
        x = (mouse_pos[0] + cam_x) // size
        y = (mouse_pos[1] + cam_y) // size
        if kind == "terrain":
            m.set_cell(x, y, value)
        elif side is not None:
            m.set_wall(x, y, side, value)

    screen.fill(background)
    drawMap(screen, m, cam_x, cam_y, size, show_chunks=True)

    manager.draw_ui(screen)

    pygame.display.flip()
    clock.tick(60)