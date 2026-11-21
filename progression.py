"""Search dependencies between reachable areas and map actions."""

from collections import deque
from dataclasses import dataclass, replace
from heapq import heappop, heappush
from itertools import count
import math

import numpy as np

from draw_level import KEYS, LIFTS, LOCKS, MANUAL_DOORS, REMOTE_DOORS, SWITCHES, Line
from navigation import MAX_STEP, PLAYER_HEIGHT, Navigation

TELEPORTS = {39, 97}
OPENING_ACTIONS = REMOTE_DOORS - {3, 16, 42, 50, 75, 76, 107, 110, 113, 116}
LOWEST_FLOOR = {23, 37, 38, 60, 82, 84}
LOWER_FLOOR = {19, 45, 83, 102}
LOWER_FAST = {36, 70, 71, 98}
NEXT_FLOOR = {18, 20, 22, 47, 68, 69, 95, 119, 128, 129, 130, 131, 132}
RAISE_FIXED = {14: 32, 15: 24, 58: 24, 59: 24, 66: 24, 67: 32, 92: 24, 93: 24, 140: 512}


class PlanningBudgetExceeded(ValueError):
    """The planner has reached the requested limit on geometry states."""


def midpoint(line):
    return tuple((a + b) / 2 for a, b in zip(line.start, line.end))


def offset(line, distance, fraction=0.5):
    """The positive side of an oriented Doom line is its front."""
    dx, dy = (b - a for a, b in zip(line.start, line.end))
    length = math.hypot(dx, dy)
    x, y = line.start[0] + dx * fraction, line.start[1] + dy * fraction
    return x + distance * dy / length, y - distance * dx / length


def sector_at(level, point):
    """A ray to the east reaches the boundary of the sector containing point."""
    x, y = point
    nearest = math.inf
    sector = None
    for line in level.lines:
        ax, ay = line.start
        bx, by = line.end
        if (ay > y) == (by > y):
            continue
        hit = ax + (y - ay) * (bx - ax) / (by - ay)
        if x <= hit < nearest:
            nearest = hit
            sector = line.front if by < ay else line.back
    return sector


@dataclass(frozen=True)
class Action:
    kind: str
    label: str
    approach: tuple
    target: tuple
    destination: tuple | None = None
    key: str | None = None
    doors: frozenset = frozenset()
    floor: int | None = None
    board: tuple | None = None
    floor_changes: frozenset = frozenset()
    boarding_access: tuple | None = None
    walk_trigger: bool = False
    key_sector: int | None = None
    lift_sector: int | None = None
    lift_top: int | None = None
    descending: bool = False
    crossing_line: tuple[Line, int] | None = None
    closes: frozenset = frozenset()
    consume: Line | None = None
    retreat: tuple | None = None


@dataclass(frozen=True)
class Step:
    action: Action
    points: tuple
    navigation: Navigation
    board_path: tuple = ()


class Geometry:
    def __init__(self, navigation):
        self.navigation = navigation
        self.regions = np.zeros((navigation.width, navigation.height), dtype=np.int32)
        self.next_region = 1
        self.mask = None

    def region(self, start):
        if self.regions[start]:
            return self.regions[start]
        import pygame
        if self.mask is None:
            grid = self.navigation.walkable_grid.T
            # Links between doubled cells express 4-connectivity in an 8-connected mask.
            pixels = np.zeros((grid.shape[0] * 2 - 1, grid.shape[1] * 2 - 1), dtype=np.int32)
            pixels[::2, ::2] = grid
            pixels[1::2, ::2] = grid[:-1] & grid[1:]
            pixels[::2, 1::2] = grid[:, :-1] & grid[:, 1:]
            surface = pygame.surfarray.make_surface(pixels)
            surface.set_colorkey(0)
            self.mask = pygame.mask.from_surface(surface)
        component = self.mask.connected_component((2 * start[0], 2 * start[1]))
        pixels = pygame.surfarray.pixels_alpha(component.to_surface(
            setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0)))
        region = self.next_region
        self.next_region += 1
        self.regions[pixels[::2, ::2] != 0] = region
        return region


class BarrierTemplate:
    def __init__(self, level, navigation, actions, decorations):
        changeable = {sector for action in actions for sector in action.doors}
        changeable.update(sector for action in actions for sector, _ in action.floor_changes)
        self.floors = navigation.floors
        self.clearance = np.full_like(navigation.clearance, 48.0)
        self.barriers = []
        for line in level.lines:
            if line.back is not None and not line.flags & 1 and (
                    line.front in changeable or line.back in changeable):
                self.barriers.append((line, *navigation.barrier_patch(line.start, line.end)))
            elif navigation.is_barrier(line, level.sectors):
                bounds, distances = navigation.barrier_patch(line.start, line.end)
                patch = self.clearance[bounds]
                np.minimum(patch, distances, out=patch)
        if decorations:
            navigation.add_decorations(level, self.clearance)


class Progression:
    def __init__(self, level, *, extended_lifts=False, geometry_limit=None):
        self.level = level
        self.extended_lifts = extended_lifts
        self.geometry_limit = geometry_limit
        self.closing_lines = tuple(line for line in level.lines if line.action == 3
                                   and line.tag and line.back is not None and line.start != line.end)
        self.base = Navigation(level, manual=False, bridge_islands=extended_lifts,
                               trigger_barriers=self.closing_lines)
        self.geometries = {(frozenset(), frozenset(), frozenset()): Geometry(self.base)}
        self.boundaries = [[] for _ in level.sectors]
        for line in level.lines:
            if line.front == line.back:
                continue
            self.boundaries[line.front].append(line)
            if line.back is not None:
                self.boundaries[line.back].append(line)
        self.possible_floors = {}
        if extended_lifts:
            sections = {}
            for sector, record in enumerate(level.sectors):
                if record[-1]:
                    sections.setdefault(record[-1], []).append(sector)
            for line in level.lines:
                if line.tag in sections:
                    for sector, height in self.floor_changes(line.action, sections[line.tag]):
                        self.possible_floors.setdefault(sector, set()).add(height)
        self.actions = (*self.map_actions(), *(self.gap_actions() if extended_lifts else ()))
        self.template = BarrierTemplate(level, self.base, self.actions, extended_lifts)

    def map_actions(self):
        level = self.level
        destinations = {sector_at(level, (x, y)): (x, y)
                        for x, y, _, kind, _ in level.things if kind == 14}
        for x, y, _, kind, flags in level.things:
            if kind in KEYS and flags & 2 and not flags & 16:
                key = KEYS[kind]
                sector = sector_at(level, (x, y))
                floor = level.sectors[sector][0] if sector is not None else None
                yield Action('key', f'Take {key} key', (x, y), (x, y), key=key, floor=floor,
                             key_sector=sector)
        for line in level.lines:
            if line.start == line.end:
                continue
            tagged = frozenset(i for i, s in enumerate(level.sectors)
                               if line.tag and s[-1] == line.tag)
            lock = LOCKS.get(line.action)
            aim = midpoint(line)
            approach = offset(line, 39)
            if line in self.closing_lines:
                for side in (1, -1):
                    yield Action('cross', 'Cross closing-door trigger', offset(line, side * 36),
                                 offset(line, -side * 28), crossing_line=(line, side),
                                 closes=tagged, consume=line)
            elif line.action in MANUAL_DOORS and line.back is not None:
                yield Action('use', f'Open {lock} door' if lock else 'Open door', approach, aim,
                             key=lock, doors=frozenset({line.back}))
            elif line.action in OPENING_ACTIONS and tagged:
                name = f'Use {lock} switch' if lock else 'Open remote door'
                if line.action in {46}:
                    yield Action('shoot', name, approach, aim, key=lock, doors=tagged)
                elif line.action in SWITCHES:
                    yield Action('use', name, approach, aim, key=lock, doors=tagged)
                elif line.back is not None:
                    for side in (1, -1):
                        yield Action('cross', name, offset(line, side * 36),
                                     offset(line, -side * 28), key=lock, doors=tagged,
                                     crossing_line=(line, side))
            elif line.action in TELEPORTS:
                for sector in sorted(tagged & destinations.keys()):
                    yield Action('teleport', 'Take teleporter', approach, offset(line, -32),
                                 destination=destinations[sector])
            elif line.action in LIFTS:
                if line.back in tagged and line.action in SWITCHES:
                    yield from self.lift_actions(line, line, line.back)
                if self.extended_lifts:
                    for sector in sorted(tagged):
                        yield from self.downward_lifts(line, sector)
                        for entry in self.boundaries[sector]:
                            if entry != line:
                                yield from self.lift_actions(line, entry, sector)
            elif tagged:
                changes = self.floor_changes(line.action, tagged)
                if changes:
                    if line.action in {47}:
                        yield Action('shoot', 'Activate floor switch', approach, aim, floor_changes=changes)
                    elif line.action in SWITCHES:
                        yield Action('use', 'Use floor switch', approach, aim, floor_changes=changes)
                    elif line.back is not None:
                        for side in (1, -1):
                            yield Action('cross', 'Cross floor trigger', offset(line, side * 36),
                                         offset(line, -side * 28), floor_changes=changes,
                                         crossing_line=(line, side))
            if math.dist(line.start, line.end) >= 24 and line.back is not None and not line.flags & 1:
                front, back = self.base.floors[line.front], self.base.floors[line.back]
                if abs(front - back) > MAX_STEP:
                    top, bottom = (line.front, line.back) if front > back else (line.back, line.front)
                    ceiling = min(level.sectors[top][1], level.sectors[bottom][1])
                    if ceiling - self.base.floors[top] >= PLAYER_HEIGHT:
                        sign = 1 if front > back else -1
                        yield from self.drop_actions(line, sign, top, bottom)

    @staticmethod
    def project_to_line(point, line):
        dx, dy = (b - a for a, b in zip(line.start, line.end))
        fraction = ((point[0] - line.start[0]) * dx + (point[1] - line.start[1]) * dy) / (dx * dx + dy * dy)
        fraction = max(0, min(1, fraction))
        return line.start[0] + dx * fraction, line.start[1] + dy * fraction

    def gap_actions(self):
        """A Doom player's square footprint can span a narrow drop, even at a corner."""
        for trench, edges in enumerate(self.boundaries):
            ledges = []
            for line in edges:
                if line.back is None or line.flags & 1 or line.start == line.end:
                    continue
                bank = line.front if line.back == trench else line.back
                if self.base.floors[bank] > self.base.floors[trench] and (
                        self.level.sectors[trench][1] - self.base.floors[bank] >= PLAYER_HEIGHT):
                    ledges.append((line, bank))
            for first, source in ledges:
                for second, destination in ledges:
                    height = self.base.floors[destination] - self.base.floors[source]
                    if source == destination or height > MAX_STEP or (
                            self.base.floors[destination] - self.base.floors[trench] <= MAX_STEP):
                        continue
                    pairs = [(point, self.project_to_line(point, second)) for point in (first.start, first.end)]
                    pairs.extend((self.project_to_line(point, first), point) for point in (second.start, second.end))
                    for a, b in pairs:
                        dx, dy = b[0] - a[0], b[1] - a[1]
                        if not 0 < max(abs(dx), abs(dy)) < 32:
                            continue
                        length = math.hypot(dx, dy)
                        start = a[0] - 42 * dx / length, a[1] - 42 * dy / length
                        landing = b[0] + 30 * dx / length, b[1] + 30 * dy / length
                        if sector_at(self.level, start) != source or sector_at(self.level, landing) != destination:
                            continue
                        tagged = [i for i, entry in enumerate(self.level.sectors) if second.tag and entry[-1] == second.tag]
                        changes = self.floor_changes(second.action, tagged)
                        yield Action('cross', 'Run across narrow gap', start, landing,
                                     destination=landing, floor_changes=changes)
                        break

    def can_cross(self, navigation, crossing):
        line, side = crossing
        source, destination = (line.front, line.back) if side == 1 else (line.back, line.front)
        if line.flags & 1 or destination is None:
            return False
        if not navigation.is_barrier(line, self.level.sectors):
            return True
        high = navigation.floors[source]
        return (high - navigation.floors[destination] > MAX_STEP
                and min(self.level.sectors[s][1] for s in (source, destination)) - high >= PLAYER_HEIGHT)

    def drop_actions(self, line, sign, top, bottom):
        fractions = (0.5, 0.25, 0.75) if self.extended_lifts else (0.5,)
        gaps = (32, 20, 44) if self.extended_lifts else (36,)
        for fraction in fractions:
            for gap in gaps:
                start = offset(line, sign * gap, fraction)
                landing = offset(line, -sign * gap, fraction)
                source_sector = sector_at(self.level, start)
                landing_sector = sector_at(self.level, landing)
                if (source_sector is not None and landing_sector is not None
                        and abs(self.base.floors[source_sector] - self.base.floors[top]) <= MAX_STEP
                        and abs(self.base.floors[landing_sector] - self.base.floors[bottom]) <= MAX_STEP
                        and self.base.floors[source_sector] - self.base.floors[landing_sector] > MAX_STEP):
                    yield Action('cross', 'Drop to lower floor', start, landing, destination=landing)

    def floor_changes(self, action, sectors):
        if action == 9:
            return self.donut_changes(sectors)
        changes = set()
        for sector in sectors:
            base = self.level.sectors[sector][0]
            neighbors = {other for edge in self.boundaries[sector] if edge.back is not None
                         for other in (edge.front, edge.back) if other != sector}
            floors = [self.level.sectors[other][0] for other in neighbors]
            lowered = [floor for floor in floors if floor < base]
            if action in LOWEST_FLOOR:
                target = min(floors + [base])
            elif action in LOWER_FLOOR:
                target = max(lowered, default=base)
            elif action in LOWER_FAST:
                target = min(base, max(lowered, default=base - 8) + 8)
            elif action in NEXT_FLOOR:
                target = min((floor for floor in floors if floor > base), default=base)
            else:
                target = base + RAISE_FIXED.get(action, 0)
            if target != base:
                changes.add((sector, target))
        return frozenset(changes)

    def adjacent_sectors(self, sector):
        return dict.fromkeys(edge.front if edge.back == sector else edge.back
                             for edge in self.boundaries[sector] if edge.back is not None)

    def donut_changes(self, sectors):
        heights = {}
        for pillar in sorted(sectors):
            ring = next(iter(self.adjacent_sectors(pillar)), None)
            if ring is None:
                continue
            model = next((s for s in self.adjacent_sectors(ring) if s != pillar), None)
            if model is not None:
                target = self.level.sectors[model][0]
                heights[pillar] = target
                heights[ring] = target
        return frozenset(heights.items())

    def lift_actions(self, trigger, entry, sector):
        lower = entry.front if entry.back == sector else entry.back
        if lower is None or entry.flags & 1:
            return
        for floor in self.lift_heights(sector):
            if floor - self.level.sectors[lower][0] > MAX_STEP:
                yield from self.upward_lifts(trigger, entry, sector, floor)

    def lift_heights(self, sector):
        return sorted({self.level.sectors[sector][0]} | self.possible_floors.get(sector, set()))

    def lift_center(self, sector):
        vertices = {point for edge in self.boundaries[sector] for point in (edge.start, edge.end)}
        center = tuple(sum(axis) / len(vertices) for axis in zip(*vertices))
        return center if sector_at(self.level, center) == sector else None

    def upward_lifts(self, trigger, entry, sector, floor):
        level = self.level
        edges = self.boundaries[sector]
        center = self.lift_center(sector)
        if center is None:
            return
        remote = trigger != entry or trigger.action not in SWITCHES
        walk_trigger = trigger.action not in SWITCHES
        entry_side = 1 if entry.back == sector else -1
        boarding = offset(entry, entry_side * 34) if remote else None
        minimum = 16 if self.extended_lifts else 32
        if math.dist(entry.start, entry.end) < minimum:
            return
        for edge in edges:
            if edge.back is None or edge.flags & 1 or math.dist(edge.start, edge.end) < minimum:
                continue
            other = edge.front if edge.back == sector else edge.back
            if abs(level.sectors[other][0] - floor) <= MAX_STEP:
                sign = 1 if edge.back == sector else -1
                aim = offset(trigger, -28) if walk_trigger else midpoint(trigger)
                yield Action('lift', 'Ride lift', offset(trigger, 38), aim,
                             destination=offset(edge, sign * 30), floor=floor, board=center,
                             boarding_access=boarding, walk_trigger=walk_trigger,
                             lift_sector=sector, lift_top=floor)

    def downward_lifts(self, trigger, sector):
        center = self.lift_center(sector)
        if center is None:
            return
        neighbor_floors = [self.level.sectors[s][0] for s in self.adjacent_sectors(sector)]
        if not neighbor_floors:
            return
        low = min(neighbor_floors)
        for top in self.lift_heights(sector):
            if top - low <= MAX_STEP:
                continue
            for edge in self.boundaries[sector]:
                if edge.back is None or edge.flags & 1 or math.dist(edge.start, edge.end) < 16:
                    continue
                other = edge.front if edge.back == sector else edge.back
                if abs(low - self.level.sectors[other][0]) > MAX_STEP:
                    continue
                sign = 1 if edge.back == sector else -1
                walk_trigger = trigger.action not in SWITCHES
                for side in ((1, -1) if walk_trigger else (1,)):
                    approach = offset(trigger, side * 34)
                    target = offset(trigger, -side * 28) if walk_trigger else midpoint(trigger)
                    boarding = target if sector_at(self.level, target) == sector else center
                    yield Action('lift', 'Ride lift down', approach, target,
                                 destination=offset(edge, sign * 30), floor=low, board=center,
                                 boarding_access=boarding, walk_trigger=walk_trigger,
                                 lift_sector=sector, lift_top=top, descending=True)

    def geometry(self, opened, floors, consumed):
        key = opened, floors, consumed
        if key not in self.geometries:
            if self.geometry_limit is not None and len(self.geometries) >= self.geometry_limit:
                raise PlanningBudgetExceeded(f'Planning reached {self.geometry_limit} geometry states')
            self.geometries[key] = Geometry(Navigation(
                self.level, opened, manual=False, floor_changes=floors, template=self.template,
                trigger_barriers=(line for line in self.closing_lines if line not in consumed)))
        return self.geometries[key]

    def exit_options(self, navigation):
        options = {cell: (aim, line) for cell, (aim, line) in navigation.approach_cells().items()
                   if line.action in {11, 51}}
        for line in navigation.exits:
            if line.action not in {52, 124} or line.back is None or line.start == line.end:
                continue
            for side in (1, -1):
                if not self.can_cross(navigation, (line, side)):
                    continue
                for cell in navigation.nearby_cells(offset(line, 34 * side), 10):
                    options.setdefault(cell, (offset(line, -32 * side), line))
        return options

    def plan(self, visited=None):
        origin = self.base.start
        starts = self.base.nearby_cells(origin, 20)
        if not starts:
            return None
        initial = (frozenset(), frozenset(), frozenset(), frozenset())
        queue = deque()
        priority_queue = []
        order = count()
        queued = set()
        scheduled = set()
        reported_regions = set()
        walk_exit_sectors = {sector for line in self.base.exits if line.action in {52, 124}
                             for sector in (line.front, line.back) if sector is not None}

        def enqueue(transition):
            (keys, doors, floors, consumed), position, steps = transition
            state = keys, doors, floors, consumed, self.base.to_cell(position)
            if state in queued:
                return
            queued.add(state)
            if self.extended_lifts:
                score = len(steps) - 12 * len(keys)
                if steps and any(sector in walk_exit_sectors for sector, _ in steps[-1][0].floor_changes):
                    # Try the now-accessible exit before exploring optional switches elsewhere.
                    score -= 32
                heappush(priority_queue, (score, next(order), transition))
            else:
                queue.append(transition)

        enqueue((initial, origin, ()))
        while queue or priority_queue:
            transition = heappop(priority_queue)[2] if priority_queue else queue.popleft()
            (keys, doors, floors, consumed), position, steps = transition
            geometry = self.geometry(doors, floors, consumed)
            nav = geometry.navigation
            starts = nav.nearby_cells(position, 20 if not steps else 12)
            if not starts:
                continue
            cell = starts[0]
            region = geometry.region(cell)
            state = keys, doors, floors, consumed, region
            if state in scheduled:
                continue
            scheduled.add(state)
            if visited is not None and (doors, floors, consumed, region) not in reported_regions:
                reported_regions.add((doors, floors, consumed, region))
                visited.update(zip(*np.nonzero(geometry.regions == region)))
            goals = {goal: value for goal, value in self.exit_options(nav).items()
                     if geometry.regions[goal] == region}
            if goals:
                points, goal = nav.path(position, cell, goals)
                aim, line = goals[goal]
                action = Action('exit' if line.action in {11, 51} else 'walk_exit', 'Exit',
                                nav.to_point(goal), aim)
                return (*self.materialize(steps), Step(action, points, nav))
            transitions = []
            for action in self.actions:
                if action.kind == 'key':
                    if action.key in keys:
                        continue
                elif action.key and action.key not in keys:
                    continue
                if action.doors and action.doors <= doors:
                    continue
                if action.consume is not None and action.consume in consumed:
                    continue
                if action.floor_changes and action.floor_changes <= floors:
                    continue
                if action.lift_sector is not None and nav.floors[action.lift_sector] != action.lift_top:
                    continue
                if action.crossing_line and not self.can_cross(nav, action.crossing_line):
                    continue
                if action.kind == 'lift' and not nav.valid(*nav.to_cell(action.destination)):
                    landings = nav.nearby_cells(action.destination, 14)
                    if not landings:
                        continue
                    action = replace(action, destination=nav.to_point(landings[0]))
                cells = nav.nearby_cells(action.approach, 12)
                approach = next((point for point in cells if geometry.regions[point] == region), None)
                if action.kind == 'key':
                    if action.key_sector is not None:
                        action = replace(action, floor=nav.floors[action.key_sector])
                    if approach is None and self.extended_lifts:
                        for point in nav.nearby_cells(action.approach, 32):
                            target = nav.to_point(point)
                            sector = sector_at(self.level, target)
                            if (sector is not None and geometry.regions[point] == region
                                    and action.floor is not None
                                    and -8 <= action.floor - nav.floors[sector] <= PLAYER_HEIGHT):
                                approach = point
                                action = replace(action, target=target, floor=nav.floors[sector])
                                break
                if approach is None:
                    continue
                board_path = None
                if action.boarding_access:
                    board = nav.nearby_cells(action.boarding_access, 12)
                    start_point = action.target if action.walk_trigger else nav.to_point(approach)
                    from_cells = nav.nearby_cells(start_point, 12)
                    if not board or not from_cells or geometry.region(board[0]) != geometry.region(from_cells[0]):
                        continue
                    board_path = start_point, from_cells[0], board[0]
                target = action.destination or (
                    action.target if action.kind == 'cross' else nav.to_point(approach))
                next_keys = keys | {action.key} if action.kind == 'key' else keys
                next_doors = (doors | action.doors) - action.closes
                next_consumed = consumed | {action.consume} if action.consume is not None else consumed
                next_floors = frozenset((dict(floors) | dict(action.floor_changes)).items()) if action.floor_changes else floors
                if (not action.doors and not action.floor_changes and next_keys == keys
                        and next_consumed == consumed):
                    landings = nav.nearby_cells(target, 12)
                    if not landings or geometry.regions[landings[0]] == region:
                        continue
                transition = ((next_keys, next_doors, next_floors, next_consumed), target,
                              (*steps, (action, nav, position, cell, approach, board_path)))
                transitions.append((math.dist(position, action.approach), transition))
            for _, transition in sorted(transitions, key=lambda pair: pair[0]):
                enqueue(transition)
        return None

    def safe_retreat(self, action, nav, point):
        if action.kind != 'use' or not action.key or not action.doors:
            return None
        dx, dy = point[0] - action.target[0], point[1] - action.target[1]
        length = math.hypot(dx, dy)
        if length < 1:
            return None
        ux, uy = dx / length, dy / length
        barrels = [(x, y) for x, y, _, kind, flags in self.level.things
                   if kind == 2035 and flags & 2 and not flags & 16
                   and math.dist((x, y), action.target) <= 144
                   and (x - action.target[0]) * ux + (y - action.target[1]) * uy < 0]
        if len(barrels) < 3:
            return None
        direction = math.atan2(uy, ux)
        for distance in (80, 104, 128):
            for turn in (0, 25, -25, 45, -45):
                angle = direction + math.radians(turn)
                target = (point[0] + distance * math.cos(angle), point[1] + distance * math.sin(angle))
                if nav.clear_segment(point, target, margin=2) and all(
                        max(abs(x - target[0]), abs(y - target[1])) >= 146 for x, y in barrels):
                    return target
        return None

    def materialize(self, steps):
        for action, nav, position, start, goal, board in steps:
            points = nav.path(position, start, {goal})[0]
            retreat = self.safe_retreat(action, nav, points[-1])
            if retreat is not None:
                action = replace(action, retreat=retreat)
            yield Step(action, points, nav,
                       nav.path(board[0], board[1], {board[2]})[0] if board else ())
