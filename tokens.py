"""
Tokens.py, module that handles tokens
"""
import numpy as np
from dataclasses import dataclass
from enum import Enum
import pygame
from helpers import *


class Faction(Enum):
    Player = -1
    Neutral = 0
    MORAL = 1
    AEGIS = 2
    Whispered = 3
    Monster = 4




class Token:

    def __init__(self, name: str,faction: Faction, colour: tuple, x: float = 0, y: float = 0):
        self.name = name
        self.x = x
        self.y = y
        self.faction = faction
        self.colour = colour

    def __str__(self):
        return self.name

    def astar(self,x1,y1,x2,y2):
        #TODO: A* pathfinder
        pass

    def todict(self):
        return {'name':self.name, 'faction':self.faction.name, 'colour':self.colour, 'x':self.x, 'y':self.y}

    def savetoken(self,path):
        writeJsonAtomically(path, self.todict())

    @classmethod
    def fromdict(cls, d):
        return cls(d["name"], Faction[d["faction"]], tuple(d["colour"]), d["x"], d["y"])


    def drawToken(self, screen, size, cam_x, cam_y):
        sx, sy = grid_to_screen(self.x +0.5, self.y +0.5, size, cam_x, cam_y)
        pygame.draw.circle(screen, self.colour, (sx, sy), size * 0.35)
        pygame.draw.circle(screen, (0, 0, 0), (sx, sy), size * 0.35, 2)



token1 = Token("Kennit Ludluck", Faction.Player,(136, 3, 252), 15, 2)
token2 = Token("Tobi Determined", Faction.Player,(3, 32, 252), 15, 1)
token3 = Token("Cypher", Faction.Player,(252, 157, 3), 12,1)
token4 = Token("Evic Zander", Faction.Player,(252, 157, 3),14,3)
tokens = [token1, token2,token3,token4]

def save_tokens(path, tokens):
    writeJsonAtomically(path, [t.todict() for t in tokens])

def load_tokens(path):
    data = readJsonSafe(path)          # your safe reader: returns None if it fails
    if data is None:
        return None                    # let the caller keep its old list and retry
    return [Token.fromdict(d) for d in data]

save_tokens("tokens.json", tokens)