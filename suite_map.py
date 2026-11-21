"""Draw benchmark traces or the planner's initial reach on one map."""

import math
from bisect import bisect_left
from collections import defaultdict, deque

import pygame

from draw_level import DAMAGE, ROUTE, draw_level, draw_traces, features
from navigation import GRID

ROUTE_ONLY = (89, 232, 185, 44)
STUCK = '#ffe17e'
DEATH = '#ff6597'
TIMEOUT = '#f0f4ff'
REACH = (55, 205, 238, 78)
EXTRA_REACH = (170, 136, 247, 105)
MECHANISM = '#ffb954'
GEOMETRY = '#f08ce4'
STUCK_TICS = 105
STUCK_RADIUS = 24
STUCK_ATTEMPTS = 35


def position(row):
    return row['x'], row['y']


def stalls(rows):
    """Sample overlapping three-second windows with sustained attempts to move."""
    marked = []
    for end in range(STUCK_TICS, len(rows) + 1, 35):
        window = rows[end - STUCK_TICS:end]
        if sum(abs(row['action'][0]) >= 5 for row in window) < STUCK_ATTEMPTS:
            continue
        anchor = position(window[0])
        if any(math.dist(anchor, position(row)) > STUCK_RADIUS for row in window):
            continue
        point = position(window[-1])
        if all(math.dist(point, prior) > STUCK_RADIUS for prior in marked):
            marked.append(point)
    return marked


def symbol(surface, kind, point):
    x, y = point
    if kind == 'stuck':
        pygame.draw.circle(surface, STUCK, point, 6, 2)
    elif kind == 'death':
        pygame.draw.line(surface, DEATH, (x - 5, y - 5), (x + 5, y + 5), 3)
        pygame.draw.line(surface, DEATH, (x - 5, y + 5), (x + 5, y - 5), 3)
    else:
        pygame.draw.rect(surface, TIMEOUT, (x - 5, y - 5, 11, 11), 2)


class TraceOverlay:
    def __init__(self, modes):
        self.modes = modes

    def paint(self, surface, project):
        for mode, color in (('route_only', ROUTE_ONLY), ('monsters', ROUTE)):
            traces = self.modes[mode]
            if traces:
                draw_traces(surface, project, traces, color)
        for traces in self.modes.values():
            for rows, end in traces:
                for point in stalls(rows):
                    symbol(surface, 'stuck', project(point))
                if rows and end['outcome'] in {'death', 'timeout'}:
                    symbol(surface, end['outcome'], project(position(rows[-1])))

    def legend(self, surface, label, font):
        label('Series', (1307, 646))
        for index, (mode, color, text) in enumerate((
                ('monsters', ROUTE, 'With monsters'), ('route_only', ROUTE_ONLY, 'No monsters'))):
            y = 692 + 42 * index
            pygame.draw.line(surface, color[:3], (1307, y + 5), (1332, y + 5), 3)
            label(f'{text} ({len(self.modes[mode])})', (1344, y - 4), font)
        pygame.draw.circle(surface, DAMAGE[:3], (1319, 781), 5)
        label('Health loss', (1344, 772), font)
        for y, kind, caption in ((823, 'stuck', 'Stuck while moving'),
                                 (865, 'death', 'Death'),
                                 (907, 'timeout', 'Time limit reached')):
            symbol(surface, kind, (1319, y))
            label(caption, (1344, y - 9), font)


def reachable_cells(navigation):
    starts = navigation.nearby_cells(navigation.start, 20)
    if not starts:
        return set()
    reached = {starts[0]}
    queue = deque(reached)
    while queue:
        for cell, _ in navigation.neighbors(queue.popleft()):
            if cell not in reached:
                reached.add(cell)
                queue.append(cell)
    return reached


def barrier_lines(level, navigation, reached):
    doors, lifts = features(level)
    for line in level.lines:
        if line.back is None or line.front == line.back or not navigation.is_barrier(line, level.sectors):
            continue
        ax, ay = line.start
        dx, dy = line.end[0] - ax, line.end[1] - ay
        length = math.hypot(dx, dy)
        if not length:
            continue
        sections = max(1, math.ceil(length / 16))
        for index in range(sections):
            part = (index + 0.5) / sections
            x, y = ax + dx * part, ay + dy * part
            # Look past the clearance buffer on both sides of the line.
            sides = [any(navigation.to_cell((x + sign * distance * dy / length,
                                            y - sign * distance * dx / length)) in reached
                         for distance in (18, 24, 32, 40)) for sign in (1, -1)]
            if sides[0] != sides[1]:
                mechanism = any(sector in doors or sector in lifts for sector in (line.front, line.back))
                yield line, MECHANISM if mechanism else GEOMETRY
                break


def interior_cells(level, navigation, cells):
    """Keep diagnostic shading inside WAD sectors, including complex outlines."""
    by_row = defaultdict(list)
    for column, row in cells:
        by_row[row].append(column)
    inside = set()
    for row, columns in by_row.items():
        _, y = navigation.to_point((0, row))
        intersections = []
        for line in level.lines:
            ax, ay = line.start
            bx, by = line.end
            if (ay > y) != (by > y):
                hit = ax + (y - ay) * (bx - ax) / (by - ay)
                west_sector = line.front if by < ay else line.back
                intersections.append((hit, west_sector is not None))
        intersections.sort(key=lambda item: item[0])
        positions = [hit for hit, _ in intersections]
        for column in columns:
            x, _ = navigation.to_point((column, row))
            index = bisect_left(positions, x)
            if index < len(intersections) and intersections[index][1]:
                inside.add((column, row))
    return inside


class FrontierOverlay:
    def __init__(self, level, navigation, searched):
        self.navigation = navigation
        initial = reachable_cells(navigation)
        inside = interior_cells(level, navigation, initial | searched)
        self.reached = initial & inside
        self.extra = inside - initial
        self.barriers = list(barrier_lines(level, navigation, self.reached | self.extra))

    def paint(self, surface, project):
        layer = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        for cells, color in ((self.reached, REACH), (self.extra, EXTRA_REACH)):
            for cell in cells:
                x, y = self.navigation.to_point(cell)
                half = GRID / 2
                a, b = project((x - half, y + half)), project((x + half, y - half))
                pygame.draw.rect(layer, color, (a[0], a[1], max(1, b[0] - a[0]), max(1, b[1] - a[1])))
        surface.blit(layer, (0, 0))
        for line, color in self.barriers:
            pygame.draw.line(surface, color, project(line.start), project(line.end), 4)

    def legend(self, surface, label, font):
        label('Planning diagnostics', (1307, 646))
        pygame.draw.rect(surface, REACH[:3], (1307, 690, 24, 13))
        label('Initial reachable area', (1344, 686), font)
        pygame.draw.rect(surface, EXTRA_REACH[:3], (1307, 731, 24, 13))
        label('Extra reach after actions', (1344, 727), font)
        for y, color, caption in ((781, MECHANISM, 'Door or lift at boundary'),
                                  (823, GEOMETRY, 'Height or barrier')):
            pygame.draw.line(surface, color, (1307, y), (1332, y), 4)
            label(caption, (1344, y - 9), font)
        label('No runs started', (1307, 880), font)


def draw_suite_map(name, level, navigation, path, modes, status, searched):
    if status:
        overlay = FrontierOverlay(level, navigation, searched)
        caption = f'Freedoom 2 / {status}'
    else:
        overlay = TraceOverlay(modes)
        caption = 'Freedoom 2 / Benchmark routes and interruptions'
    draw_level(name, level, path, run_caption=caption, overlay=overlay)
