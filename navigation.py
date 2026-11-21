"""Plan walkable routes from classic Doom geometry."""

import math
from dataclasses import dataclass
from heapq import heappop, heappush

import numpy as np

from draw_level import EXITS, LOCKS, MANUAL_DOORS, Line

GRID = 8
PLAYER_RADIUS = 16
PLAYER_HEIGHT = 56
MAX_STEP = 24
NEIGHBORS = (
    (1, 0), (-1, 0), (0, 1), (0, -1),
    (1, 1), (1, -1), (-1, 1), (-1, -1),
)


@dataclass(frozen=True)
class Route:
    points: tuple[tuple[float, float], ...]
    exit_point: tuple[float, float]
    exit_line: Line


class Navigation:
    def __init__(self, level, opened=(), *, manual=True, floor_changes=()):
        self.start = next((x, y) for x, y, _, kind, _ in level.things if kind == 1)
        self.exits = [line for line in level.lines if line.action in EXITS]
        self.origin = tuple(min(axis) - GRID for axis in zip(*level.vertices))
        right, top = map(max, zip(*level.vertices))
        self.width = (right - self.origin[0]) // GRID + 2
        self.height = (top - self.origin[1]) // GRID + 2
        self.clearance = np.full((self.height, self.width), 48.0)
        self.doors = {
            line.back for line in level.lines
            if line.action in MANUAL_DOORS and line.action not in LOCKS and line.back is not None
        }
        locked = {line.back for line in level.lines if line.action in MANUAL_DOORS
                  and line.action in LOCKS and line.back is not None}
        self.doors = ((self.doors - locked) if manual else set()) | set(opened)
        # A player's footprint bridges a narrow trench between level floors.
        self.floors = self.walking_floors(level)
        for sector, floor in floor_changes:
            self.floors[sector] = floor
        for line in level.lines:
            if self.is_barrier(line, level.sectors):
                self.add_barrier(line.start, line.end)
        self.walkable = (self.clearance >= PLAYER_RADIUS).tolist()

    @staticmethod
    def walking_floors(level):
        boundaries = [[] for _ in level.sectors]
        for line in level.lines:
            if line.front == line.back:
                continue
            boundaries[line.front].append((line.start, line.end, line.back))
            if line.back is not None:
                boundaries[line.back].append((line.start, line.end, line.front))
        floors = [sector[0] for sector in level.sectors]
        for sector, edges in enumerate(boundaries):
            neighbors = {other for _, _, other in edges if other is not None}
            if len(neighbors) < 2:
                continue
            xs, ys = zip(*(point for a, b, _ in edges for point in (a, b)))
            if min(max(xs) - min(xs), max(ys) - min(ys)) >= 2 * PLAYER_RADIUS:
                continue
            levels = [level.sectors[other][0] for other in neighbors]
            if min(levels) - floors[sector] > MAX_STEP and max(levels) - min(levels) <= MAX_STEP:
                floors[sector] = min(levels)
        return floors

    def is_barrier(self, line, sectors):
        if line.back is None or line.flags & 1:
            return True
        if line.front == line.back:
            return False
        front_floor, back_floor = self.floors[line.front], self.floors[line.back]
        front_ceiling, back_ceiling = sectors[line.front][1], sectors[line.back][1]
        if line.front in self.doors:
            front_ceiling = max(front_ceiling, back_ceiling)
        if line.back in self.doors:
            back_ceiling = max(back_ceiling, front_ceiling)
        return (abs(front_floor - back_floor) > MAX_STEP
                or min(front_ceiling, back_ceiling) - max(front_floor, back_floor) < PLAYER_HEIGHT)

    def add_barrier(self, start, end):
        ax, ay = start
        bx, by = end
        ox, oy = self.origin
        padding = 48
        left = max(0, (min(ax, bx) - padding - ox) // GRID)
        right = min(self.width, (max(ax, bx) + padding - ox) // GRID + 1)
        bottom = max(0, (min(ay, by) - padding - oy) // GRID)
        top = min(self.height, (max(ay, by) + padding - oy) // GRID + 1)
        x = ox + GRID * np.arange(left, right)[None, :]
        y = oy + GRID * np.arange(bottom, top)[:, None]
        dx, dy = bx - ax, by - ay
        length_squared = dx * dx + dy * dy
        fraction = np.clip(((x - ax) * dx + (y - ay) * dy) / max(1, length_squared), 0, 1)
        distance = np.hypot(x - ax - fraction * dx, y - ay - fraction * dy)
        patch = self.clearance[bottom:top, left:right]
        np.minimum(patch, distance, out=patch)

    def to_cell(self, point):
        return tuple(round((value - origin) / GRID) for value, origin in zip(point, self.origin))

    def to_point(self, cell):
        return tuple(origin + value * GRID for value, origin in zip(cell, self.origin))

    def valid(self, x, y):
        return 0 <= x < self.width and 0 <= y < self.height and self.walkable[y][x]

    def nearby_cells(self, point, radius):
        cx, cy = self.to_cell(point)
        size = math.ceil(radius / GRID)
        matches = [(x, y) for x in range(cx - size, cx + size + 1)
                   for y in range(cy - size, cy + size + 1)
                   if self.valid(x, y) and math.dist(self.to_point((x, y)), point) <= radius]
        return sorted(matches, key=lambda cell: math.dist(self.to_point(cell), point))

    def approach_cells(self):
        goals = {}
        for line in self.exits:
            ax, ay = line.start
            bx, by = line.end
            length = math.hypot(bx - ax, by - ay)
            if not length:
                continue
            normal = ((by - ay) / length, (ax - bx) / length)
            aim = ((ax + bx) / 2, (ay + by) / 2)
            sign = -1 if line.action in {52, 124} else 1
            approach = tuple(p + sign * 40 * d for p, d in zip(aim, normal))
            for cell in self.nearby_cells(approach, 8):
                goals[cell] = aim, line
        return goals

    def clear_segment(self, start, end, margin=0):
        count = max(1, math.ceil(math.dist(start, end) / (GRID / 2)))
        for index in range(count + 1):
            point = tuple(a + (b - a) * index / count for a, b in zip(start, end))
            x, y = self.to_cell(point)
            if not self.valid(x, y) or self.clearance[y, x] < PLAYER_RADIUS + margin:
                return False
        return True

    def plan(self, position=None):
        position = self.start if position is None else position
        starts = self.nearby_cells(position, 20)
        goals = self.approach_cells()
        if not starts or not goals:
            return None
        result = self.path(position, starts[0], goals)
        if result is None:
            return None
        points, cell = result
        aim, line = goals[cell]
        return Route(points, aim, line)

    def neighbors(self, cell):
        x, y = cell
        for dx, dy in NEIGHBORS:
            nx, ny = x + dx, y + dy
            if not self.valid(nx, ny):
                continue
            if dx and dy and (not self.valid(nx, y) or not self.valid(x, ny)):
                continue
            yield (nx, ny), math.hypot(dx, dy)

    def path(self, position, start, goals):

        def estimate(cell):
            return min(math.dist(cell, goal) for goal in goals)

        todo = [(estimate(start), 0.0, start)]
        costs = {start: 0.0}
        previous = {}
        while todo:
            _, cost, cell = heappop(todo)
            if cost != costs[cell]:
                continue
            if cell in goals:
                path = [cell]
                while path[-1] in previous:
                    path.append(previous[path[-1]])
                points = [position, *(self.to_point(step) for step in reversed(path[:-1]))]
                return tuple(self.simplify(points)), cell
            for neighbor, distance in self.neighbors(cell):
                nx, ny = neighbor
                clearance = float(self.clearance[ny, nx])
                price = distance * (1 + max(0, 32 - clearance) / 28)
                next_cost = cost + price
                if next_cost < costs.get(neighbor, math.inf):
                    costs[neighbor] = next_cost
                    previous[neighbor] = cell
                    heappush(todo, (next_cost + estimate(neighbor), next_cost, neighbor))
        return None

    def simplify(self, points):
        start = 0
        yield points[start]
        while start < len(points) - 1:
            end = start + 1
            while (end + 1 < len(points) and math.dist(points[start], points[end + 1]) <= 256
                   and self.clear_segment(points[start], points[end + 1], margin=6)):
                end += 1
            yield points[end]
            start = end
