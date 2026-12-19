"""
Tokens.py, module that handles tokens
"""
import numpy as np
from dataclasses import dataclass
from enum import Enum
import pygame
from helpers import *
from portals import *
import uuid
import os


class Faction(Enum):
    Player = -1
    Neutral = 0
    MORAL = 1
    AEGIS = 2
    Whispered = 3
    Monster = 4

class Heading(Enum):
    South = "S"
    North = "N"
    West = "W"
    East = "E"


class Token:
    def __init__(self, name, faction, colour, x=0, y=0, heading="S",
                 hp=10, max_hp=10, initiative=0, speed=6, moved=0, id=None, image=None):
        self.id = id or uuid.uuid4().hex[:8]
        self.name, self.faction, self.colour = name, faction, colour
        self.x, self.y, self.heading = x, y, heading
        self.hp, self.max_hp, self.initiative = hp, max_hp, initiative
        self.speed = speed            # movement cells per turn (30 ft = 6 cells at 5 ft)
        self.moved = moved            # movement cost spent this turn
        self.image = image

    def remaining(self):
        """Movement cost left this turn."""
        return self.speed - self.moved

    def reset_turn(self):
        self.moved = 0

    def try_step(self, m, side, free_move=False):
        if m.is_blocked(self.x, self.y, side):
            return False
        cost = m.movement_cost(self.x, self.y, side)
        if cost is None:
            return False
        if not free_move and self.moved + cost > self.speed:
            return False
        self.x, self.y, self.heading = neighbor(m, self.x, self.y, side)
        if not free_move:
            self.moved += cost
        return True

    def astar(self, m, end):
        """Path from this token to `end` (an (x, y) cell), respecting portals,
        terrain cost and blocked cells. Returns a list of cells or None."""
        return m.findpath((self.x, self.y), end)

    def todict(self):
        return {"id": self.id, "name": self.name, "faction": self.faction.name,
                "colour": list(self.colour), "x": self.x, "y": self.y,
                "heading": self.heading, "hp": self.hp, "max_hp": self.max_hp,
                "initiative": self.initiative, "speed": self.speed,
                "moved": self.moved}

    @classmethod
    def fromdict(cls, d):
        return cls(d["name"], Faction[d["faction"]], tuple(d["colour"]), d["x"], d["y"],
                   d.get("heading", "S"), d.get("hp", 0), d.get("max_hp", 0),
                   d.get("initiative", 0), d.get("speed", 6),
                   d.get("moved", 0), d.get("id"))

    def savetoken(self,path):
        writeJsonAtomically(path, self.todict())

    def drawToken(self, screen, size, cam_x, cam_y):
        sx, sy = grid_to_screen(self.x + 0.5, self.y + 0.5, size, cam_x, cam_y)
        if self.image == None:
            pygame.draw.circle(screen, self.colour, (sx, sy), size * 0.35)
            pygame.draw.circle(screen, (0, 0, 0), (sx, sy), size * 0.35, 2)
        else:
            pass

        dx, dy = SIDE_DIR[self.heading]
        pygame.draw.line(screen, (0, 0, 0), (sx, sy), (sx + dx * size * 0.35, sy + dy * size * 0.35), 3)
        return sx, sy




def tokens_path(map_path):
    return os.path.splitext(map_path)[0] + ".tokens.json"      # dungeon.json -> dungeon.tokens.json

def save_tokens(path, tokens, state=None):
    writeJsonAtomically(path, {"tokens": [t.todict() for t in tokens], "state": state or {}})

def load_tokens(path):
    data = readJsonSafe(path)
    if data is None:
        return None                                    # unreadable right now: caller keeps its old list
    items = data["tokens"] if isinstance(data, dict) else data    # the old format was a bare list
    return [Token.fromdict(d) for d in items]




if __name__ == "__main__":
    token1 = Token("Kennit Ludluck", Faction.Player,(136, 3, 252), 15, 2)
    token2 = Token("Tobi Determined", Faction.Player,(3, 32, 252), 15, 1)
    token3 = Token("Cypher", Faction.Player,(252, 157, 3), 12,1)
    token4 = Token("Evic Zander", Faction.Player,(252, 157, 3),14,3)
    tokens = [token1, token2,token3,token4]

    save_tokens("tokens.json", tokens)