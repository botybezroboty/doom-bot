"""Search dependencies between reachable areas and map actions."""

from collections import deque
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count
import math

from draw_level import KEYS, LIFTS, LOCKS, MANUAL_DOORS, REMOTE_DOORS, SWITCHES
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


def offset(line, distance):
    """The positive side of an oriented Doom line is its front."""
    dx, dy = (b - a for a, b in zip(line.start, line.end))
    length = math.hypot(dx, dy)
    x, y = midpoint(line)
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


@dataclass(frozen=True)
class Step:
    action: Action
    points: tuple
    navigation: Navigation
    board_path: tuple = ()


class Geometry:
    def __init__(self, navigation):
        self.navigation = navigation
        self.regions = {}

    def region(self, start):
        if start in self.regions:
            return self.regions[start]
        self.regions[start] = start
        frontier = deque([start])
        while frontier:
            source = frontier.popleft()
            for cell, _ in self.navigation.neighbors(source):
                if cell not in self.regions:
                    self.regions[cell] = start
                    frontier.append(cell)
        return start


class Progression:
    def __init__(self, level, *, extended_lifts=False, geometry_limit=None):
        self.level = level
        self.extended_lifts = extended_lifts
        self.geometry_limit = geometry_limit
        self.base = Navigation(level, manual=False)
        self.geometries = {(frozenset(), frozenset()): Geometry(self.base)}
        self.boundaries = [[] for _ in level.sectors]
        for line in level.lines:
            if line.front == line.back:
                continue
            self.boundaries[line.front].append(line)
            if line.back is not None:
                self.boundaries[line.back].append(line)
        self.actions = tuple(self.map_actions())

    def map_actions(self):
        level = self.level
        destinations = {sector_at(level, (x, y)): (x, y)
                        for x, y, _, kind, _ in level.things if kind == 14}
        for x, y, _, kind, flags in level.things:
            if kind in KEYS and flags & 2 and not flags & 16:
                key = KEYS[kind]
                sector = sector_at(level, (x, y))
                floor = level.sectors[sector][0] if sector is not None else None
                yield Action('key', f'Take {key} key', (x, y), (x, y), key=key, floor=floor)
        for line in level.lines:
            if line.start == line.end:
                continue
            tagged = frozenset(i for i, s in enumerate(level.sectors)
                               if line.tag and s[-1] == line.tag)
            lock = LOCKS.get(line.action)
            aim = midpoint(line)
            approach = offset(line, 39)
            if line.action in MANUAL_DOORS and line.back is not None:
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
                                     offset(line, -side * 28), key=lock, doors=tagged)
            elif line.action in TELEPORTS:
                for sector in sorted(tagged & destinations.keys()):
                    yield Action('teleport', 'Take teleporter', approach, offset(line, -32),
                                 destination=destinations[sector])
            elif line.action in LIFTS:
                if line.back in tagged and line.action in SWITCHES:
                    yield from self.lift_actions(line, line, line.back)
                if self.extended_lifts:
                    for sector in sorted(tagged):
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
                                         offset(line, -side * 28), floor_changes=changes)
            if math.dist(line.start, line.end) >= 24 and line.back is not None and not line.flags & 1:
                front, back = self.base.floors[line.front], self.base.floors[line.back]
                if abs(front - back) > MAX_STEP:
                    top, bottom = (line.front, line.back) if front > back else (line.back, line.front)
                    ceiling = min(level.sectors[top][1], level.sectors[bottom][1])
                    if ceiling - self.base.floors[top] >= PLAYER_HEIGHT:
                        sign = 1 if front > back else -1
                        start = offset(line, sign * 36)
                        landing = offset(line, -sign * 36)
                        source_sector = sector_at(level, start)
                        landing_sector = sector_at(level, landing)
                        if (source_sector is not None and landing_sector is not None
                                and abs(self.base.floors[source_sector] - self.base.floors[top]) <= MAX_STEP
                                and abs(self.base.floors[landing_sector] - self.base.floors[bottom]) <= MAX_STEP
                                and self.base.floors[source_sector] - self.base.floors[landing_sector] > MAX_STEP):
                            yield Action('cross', 'Drop to lower floor', start,
                                         landing, destination=landing)

    def floor_changes(self, action, sectors):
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

    def lift_actions(self, trigger, entry, sector):
        level = self.level
        floor = level.sectors[sector][0]
        lower = entry.front if entry.back == sector else entry.back
        if lower is None or entry.flags & 1 or floor - level.sectors[lower][0] <= MAX_STEP:
            return
        edges = self.boundaries[sector]
        vertices = {point for edge in edges for point in (edge.start, edge.end)}
        center = tuple(sum(axis) / len(vertices) for axis in zip(*vertices))
        if sector_at(level, center) != sector:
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
                             boarding_access=boarding, walk_trigger=walk_trigger)

    def geometry(self, opened, floors):
        key = opened, floors
        if key not in self.geometries:
            if self.geometry_limit is not None and len(self.geometries) >= self.geometry_limit:
                raise PlanningBudgetExceeded(f'Planning reached {self.geometry_limit} geometry states')
            self.geometries[key] = Geometry(Navigation(
                self.level, opened, manual=False, floor_changes=floors))
        return self.geometries[key]

    def exit_options(self, navigation):
        options = {cell: (aim, line) for cell, (aim, line) in navigation.approach_cells().items()
                   if line.action in {11, 51}}
        for line in navigation.exits:
            if line.action not in {52, 124} or line.back is None or line.start == line.end:
                continue
            for side in (1, -1):
                for cell in navigation.nearby_cells(offset(line, 34 * side), 10):
                    options.setdefault(cell, (offset(line, -32 * side), line))
        return options

    def plan(self, visited=None):
        origin = self.base.start
        starts = self.base.nearby_cells(origin, 20)
        if not starts:
            return None
        initial = (frozenset(), frozenset(), frozenset(), starts[0])
        queue = deque()
        priority_queue = []
        order = count()
        scheduled = set()
        reported_regions = set()

        def enqueue(transition):
            (keys, doors, floors, cell), position, steps = transition
            geometry = self.geometry(doors, floors)
            state = keys, doors, floors, geometry.region(cell)
            if state in scheduled:
                return
            scheduled.add(state)
            if self.extended_lifts:
                score = len(steps) - 4 * len(keys)
                heappush(priority_queue, (score, next(order), transition))
            else:
                queue.append(transition)

        enqueue((initial, origin, ()))
        while queue or priority_queue:
            transition = heappop(priority_queue)[2] if priority_queue else queue.popleft()
            (keys, doors, floors, cell), position, steps = transition
            geometry = self.geometry(doors, floors)
            nav = geometry.navigation
            if not nav.valid(*cell):
                continue
            region = geometry.region(cell)
            if visited is not None and (doors, floors, region) not in reported_regions:
                reported_regions.add((doors, floors, region))
                visited.update(point for point, component in geometry.regions.items() if component == region)
            goals = {goal: value for goal, value in self.exit_options(nav).items()
                     if geometry.region(goal) == region}
            if goals:
                points, goal = nav.path(position, cell, goals)
                aim, line = goals[goal]
                action = Action('exit' if line.action in {11, 51} else 'walk_exit', 'Exit',
                                nav.to_point(goal), aim)
                return self.materialize(steps) + (Step(action, points, nav),)
            transitions = []
            for action in self.actions:
                if action.kind == 'key':
                    if action.key in keys:
                        continue
                elif action.key and action.key not in keys:
                    continue
                if action.doors and action.doors <= doors:
                    continue
                if action.floor_changes and action.floor_changes <= floors:
                    continue
                cells = nav.nearby_cells(action.approach, 12)
                if not cells or geometry.region(cells[0]) != region:
                    continue
                approach = cells[0]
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
                next_doors = doors | action.doors
                next_floors = frozenset((dict(floors) | dict(action.floor_changes)).items()) if action.floor_changes else floors
                next_nav = self.geometry(next_doors, next_floors).navigation
                landings = next_nav.nearby_cells(target, 12)
                if not landings:
                    continue
                landing = landings[0]
                if (not action.doors and not action.floor_changes
                        and next_keys == keys and geometry.region(landing) == region):
                    continue
                transition = ((next_keys, next_doors, next_floors, landing), target,
                              (*steps, (action, nav, position, cell, approach, board_path)))
                transitions.append((math.dist(position, action.approach), transition))
            for _, transition in sorted(transitions, key=lambda pair: pair[0]):
                enqueue(transition)
        return None

    @staticmethod
    def materialize(steps):
        return tuple(Step(action, nav.path(position, start, {goal})[0], nav,
                          nav.path(board[0], board[1], {board[2]})[0] if board else ())
                     for action, nav, position, start, goal, board in steps)
