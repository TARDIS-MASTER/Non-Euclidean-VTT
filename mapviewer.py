from map import *
from render import drawMap, draw_shadows, background, tokenColour
import os
from helpers import pickMapFile
from tkinter import filedialog
import numpy as np
import sys
from tokens import *

mode = sys.argv[1] if len(sys.argv) > 1 else "dm"
print("mode is", mode)




MIN_SIZE, MAX_SIZE = 16, 100        # pixels per cell; tune MIN_SIZE by looking at the real screen




def buildTest():
    m = Map()

    # room: x 14 to 19, y 0 to 3 (crosses the chunk boundary at x = 16)
    for y in range(0, 4):
        for x in range(14, 20):
            m.set_cell(x, y, walkable)

    # one tile of difficult terrain and one solid wall cell
    m.set_cell(15, 2, diff)
    m.set_cell(18, 1, wall)

    # edge walls around the room
    for x in range(14, 20):
        m.set_wall(x, 0, "N")
        m.set_wall(x, 3, "S")
    for y in range(0, 4):
        m.set_wall(14, y, "W")
        m.set_wall(19, y, "E")

    m.set_wall(16, 3, "S", edoor)    # a door in the south wall
    m.set_wall(16, 1, "E")               # a wall edge inside the room
    print("map Built")
    return m



def main():
    pygame.init()
    if mode == "player":
        screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN, display=1)
        pygame.mouse.set_visible(False)
    else:
        screen = pygame.display.set_mode((1000, 700), pygame.RESIZABLE)
    clock = pygame.time.Clock()

    screen_w, screen_h = screen.get_size()
    path = pickMapFile()
    if path is np.empty:
        filedialog.asksaveasfilename(
            initialdir="/", filetypes=[("Map JSON", "*.json")], initialfile="map.json")
    else:
        m = Map();
        m.load(path)

    last_mtime = os.path.getmtime(path)


    tokens = load_tokens("tokens.json")


    players = [t for t in tokens if t.faction == Faction.Player]

    size = 40
    cam_x, cam_y = 12*size, -2*size
    show_chunks = True
    show_shadows = True
    running = True
    dragging = False


    while running:
        mouse_pos = pygame.mouse.get_pos()
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            if mode == "dm":
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_c:
                        show_chunks = not show_chunks
                    elif event.key == pygame.K_f:
                        show_shadows = not show_shadows
                    elif event.key == pygame.K_F5:
                        m.save("test_map.json")
                        print("saved")
                elif event.type == pygame.MOUSEWHEEL:
                    gx = (mouse_pos[0] + cam_x) / size  # zoom around the mouse
                    gy = (mouse_pos[1] + cam_y) / size
                    size = max(8, min(100, size + event.y * 4))
                    cam_x = gx * size - mouse_pos[0]
                    cam_y = gy * size - mouse_pos[1]

                elif event.type == pygame.MOUSEBUTTONDOWN:
                    x = (mouse_pos[0] + cam_x) / size
                    y = (mouse_pos[1] + cam_y) / size
                    if event.button == 1:
                        print(f"cell ({x}, {y}) terrain={m.get_cell(x, y)} "
                              f"N={m.edge_of(x, y, 'N')} S={m.edge_of(x, y, 'S')} "
                              f"E={m.edge_of(x, y, 'E')} W={m.edge_of(x, y, 'W')}")
                    elif event.button == 2:
                        dragging = True
                elif event.type == pygame.MOUSEBUTTONUP:
                        if event.button == 2:
                            dragging = False
                elif event.type == pygame.MOUSEMOTION:
                        if dragging:
                            cam_x -= event.rel[0]
                            cam_y -= event.rel[1]
        if mode == "player":
            xs = [t.x + 0.5 for t in players]
            ys = [t.y + 0.5 for t in players]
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
        keys = pygame.key.get_pressed()


        screen.fill(background)
        drawMap(screen, m, cam_x, cam_y, size, show_chunks, terrain_on=True)

        if show_shadows:
            match mode:
                case "player" :draw_shadows(screen, m, players, size, cam_x, cam_y, shadow_alpha=255, scale=1)
                case "dm": draw_shadows(screen, m, players, size, cam_x, cam_y, shadow_alpha=110)

        for token in tokens:
            token.drawToken(screen, size, cam_x, cam_y)



        pygame.display.flip()
        clock.tick(60)
        mtime = os.path.getmtime(path)
        if mtime != last_mtime:
            print("loading")
            m.load(path)
            last_mtime = mtime

    pygame.quit()


if __name__ == "__main__":
    main()