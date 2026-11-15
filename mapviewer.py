import pygame
from map import (
Map, walkable, wall, diff, void, ewall, edoor, chunksize
)
from helpers import grid_to_screen, shadow_quad, tangent_corners

# colours
background = (20,20,25)
terrainColours = {
    walkable: (200,195,180),
    wall: (60,60,70),
    diff: (150,120,70),
    void: (0,0,0)
    }
shadowColour = (0,0,0)
gridLine = (170,165,150)
chunkLine = (80,140,220)
edgeColours = {
    ewall: (30, 30, 30),
    edoor: (200, 60, 60),
}
tokenColour = (240, 200, 40)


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

def draw_shadows(screen, m, token, size, cam_x, cam_y, radius=12):
    tx,ty = token
    viewer = (tx + 0.5, ty + 0.5)
    cells, segments = m.shadowblockers(tx,ty, radius)

    def to_screen(quad):
        return [grid_to_screen(px, py, size, cam_x,cam_y) for px, py in quad]

    for (x,y) in cells:
        a, b = tangent_corners(viewer, x,y)
        pygame.draw.polygon(screen,shadowColour,to_screen(shadow_quad(viewer,a,b)))

    for a,b in segments:
        pygame.draw.polygon(screen, shadowColour,to_screen(shadow_quad(viewer,a,b)))

    #redraw blocking cells so the visible face stats lit

    for (x,y) in cells:
        t = m.get_cell(x, y)
        if t in terrainColours:
            sx, sy = grid_to_screen(x, y, size, cam_x, cam_y)
            pygame.draw.rect(screen,terrainColours[t], (sx,sy,size,size))

def drawToken(screen, token, size, cam_x, cam_y):
    sx, sy = grid_to_screen(token[0] + 0.5, token[1] + 0.5, size, cam_x, cam_y)
    pygame.draw.circle(screen, tokenColour, (sx, sy), size * 0.35)
    pygame.draw.circle(screen, (0, 0, 0), (sx, sy), size * 0.35, 2)


def main():
    pygame.init()
    screen = pygame.display.set_mode((1000,700), pygame.RESIZABLE)
    clock = pygame.time.Clock()

    m = buildTest()
    token = [15,1]
    size = 40
    cam_x, cam_y = 12*size, -2*size
    show_chunks = True
    show_shadows = True
    running = True
    dragging = False


    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_c:
                    show_chunks = not show_chunks
                elif event.key == pygame.K_f:
                    show_shadows = not show_shadows
                elif event.key == pygame.K_F5:
                    m.save("test_map.json")
                    print("saved")
            elif event.type == pygame.MOUSEWHEEL:
                size = max(8, min(100, size + event.y *4))
            elif event.type == pygame.MOUSEBUTTONDOWN:
                mx, my = event.pos
                x = (mx + cam_x) // size
                y = (my + cam_y) // size
                if event.button == 1:
                    print(f"cell ({x}, {y}) terrain={m.get_cell(x, y)} "
                          f"N={m.edge_of(x, y, 'N')} S={m.edge_of(x, y, 'S')} "
                          f"E={m.edge_of(x, y, 'E')} W={m.edge_of(x, y, 'W')}")
                elif event.button == 3:  # right click: move the token
                    token = [int(x), int(y)]
                elif event.button == 2:
                    dragging = True
            elif event.type == pygame.MOUSEBUTTONUP:
                if event.button == 2:
                    dragging = False
            elif event.type == pygame.MOUSEMOTION:
                    if dragging:
                        rel_x, rel_y = event.rel
                        cam_x -= rel_x
                        cam_y -= rel_y

        keys = pygame.key.get_pressed()
        speed = 8
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            cam_x -= speed
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            cam_x += speed
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            cam_y -= speed
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            cam_y += speed

        screen.fill(background)
        drawMap(screen, m, cam_x, cam_y, size, show_chunks)
        if show_shadows:
            draw_shadows(screen, m, token, size, cam_x, cam_y)
            # edge walls were covered by shadows, so draw them again on top
            drawMap(screen, m, cam_x, cam_y, size, False, terrain_on=False)
        drawToken(screen, token, size, cam_x, cam_y)
        pygame.display.flip()
        clock.tick(60)

    pygame.quit()


if __name__ == "__main__":
    main()