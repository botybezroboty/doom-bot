"""Draw selected Freedoom levels and optionally overlay recorded bot runs."""

import argparse
import json
import math
import os
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from struct import Struct

os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
import pygame
import vizdoom

ROOT = Path(__file__).resolve().parent
LEVELS = tuple(f'MAP{number:02d}' for number in range(1, 6))
HOLDOUT_LEVELS = tuple(f'MAP{number:02d}' for number in range(6, 16))
LUMP_NAMES = (
    b'THINGS', b'LINEDEFS', b'SIDEDEFS', b'VERTEXES', b'SEGS',
    b'SSECTORS', b'NODES', b'SECTORS', b'REJECT', b'BLOCKMAP',
)
MISSING_SIDE = 0xffff

# Classic Doom linedef actions and thing types. Tags connect remote triggers
# to their sectors. Manual doors instead move the sector on the back side.
MANUAL_DOORS = {1, 26, 27, 28, 31, 32, 33, 34, 117, 118}
REMOTE_DOORS = {
    2, 3, 4, 16, 29, 42, 46, 50, 61, 63, 75, 76, 86, 90, 99, 103,
    105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 133,
    134, 135, 136, 137,
}
LOCKS = {
    26: 'blue', 27: 'yellow', 28: 'red',
    32: 'blue', 33: 'red', 34: 'yellow',
    99: 'blue', 133: 'blue', 134: 'red', 135: 'red', 136: 'yellow', 137: 'yellow',
}
LIFTS = {10, 21, 62, 87, 88, 120, 121, 122, 123}
SWITCHES = {
    7, 9, 14, 15, 18, 20, 21, 23, 24, 29, 41, 42, 43, 45, 46, 47, 49,
    50, 51, 55, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 101,
    102, 103, 111, 112, 113, 114, 115, 116, 122, 123, 127, 131, 132,
    99, 133, 134, 135, 136, 137, 138, 139, 140,
}
EXITS = {11, 51, 52, 124}
KEYS = {5: 'blue', 6: 'yellow', 13: 'red', 38: 'red', 39: 'yellow', 40: 'blue'}

BACKGROUND = '#111c2a'
PANEL = '#192739'
INK = '#edf5fc'
MUTED = '#aabed1'
WALL = '#a2b5c7'
STEP = '#40576c'
DOOR = '#36dec8'
LOCK_COLORS = {'blue': '#638eff', 'yellow': '#ffd670', 'red': '#ff5c83'}
LIFT = '#bd9cfa'
SWITCH = '#ffa750'
START = '#75e893'
EXIT = '#f5fbff'
ROUTE = (88, 190, 255, 42)
DAMAGE = (255, 111, 80, 155)
PLAN = '#ffe377'
ACTUAL = '#58beff'


@dataclass(frozen=True)
class Line:
    start: tuple[int, int]
    end: tuple[int, int]
    flags: int
    action: int
    tag: int
    front: int
    back: int | None


@dataclass(frozen=True)
class Level:
    vertices: list
    lines: list[Line]
    sectors: list
    things: list


def read_level(path, name, *, holdout=False):
    if name not in (HOLDOUT_LEVELS if holdout else LEVELS):
        raise ValueError(f'Unsupported level: {name}')
    header = Struct('<4sII')
    entry = Struct('<II8s')
    with path.open('rb') as wad:
        kind, count, directory = header.unpack(wad.read(header.size))
        if kind not in {b'IWAD', b'PWAD'}:
            raise ValueError('Expected a Doom WAD')
        wad.seek(directory)
        entries = list(entry.iter_unpack(wad.read(count * entry.size)))
        marker = next((i for i, (_, _, key) in enumerate(entries)
                       if key.rstrip(b'\0') == name.encode('ascii')), None)
        if marker is None:
            raise ValueError(f'{name} is missing from {path.name}')
        level_entries = entries[marker + 1:marker + 1 + len(LUMP_NAMES)]
        if tuple(key.rstrip(b'\0') for _, _, key in level_entries) != LUMP_NAMES:
            raise ValueError(f'{name} is not in classic Doom map format')
        offsets = {key: (offset, size) for key, (offset, size, _) in
                   zip(LUMP_NAMES, level_entries)}

        def records(key, format_code):
            offset, size = offsets[key]
            wad.seek(offset)
            return list(Struct(format_code).iter_unpack(wad.read(size)))

        vertices = records(b'VERTEXES', '<hh')
        sides = [side[-1] for side in records(b'SIDEDEFS', '<hh8s8s8sH')]
        sectors = records(b'SECTORS', '<hh8s8sHHH')
        things = records(b'THINGS', '<hhHHH')
        lines = [
            Line(vertices[a], vertices[b], flags, action, tag, sides[front],
                 None if back == MISSING_SIDE else sides[back])
            for a, b, flags, action, tag, front, back in records(b'LINEDEFS', '<7H')
        ]
    return Level(vertices, lines, sectors, things)


def features(level):
    doors = {}
    lift_tags = set()
    door_tags = {}
    for line in level.lines:
        color = LOCK_COLORS.get(LOCKS.get(line.action), DOOR)
        if line.action in MANUAL_DOORS and line.back is not None:
            doors[line.back] = color
        if line.tag and line.action in REMOTE_DOORS:
            door_tags[line.tag] = color
        if line.tag and line.action in LIFTS:
            lift_tags.add(line.tag)
    lifts = set()
    for index, sector in enumerate(level.sectors):
        tag = sector[-1]
        if tag in door_tags:
            doors[index] = door_tags[tag]
        if tag in lift_tags:
            lifts.add(index)
    return doors, lifts


def read_traces(directory, name, seed_list):
    seeds = json.loads(seed_list.read_text(encoding='utf-8'))
    if not seeds or len({seed for seed, _ in seeds}) != len(seeds):
        raise ValueError('Expected a nonempty list of distinct [seed, engine_seed] pairs')
    traces = []
    for seed, engine_seed in seeds:
        logs = sorted(directory.glob(f'{name.lower()}_new_{seed}_*.jsonl'), reverse=True)
        for log in logs:
            if not log.with_suffix('.lmp').is_file():
                continue
            rows = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
            if (len(rows) < 3 or rows[0].get('type') != 'start'
                    or rows[0].get('engine_seed') != engine_seed or rows[-1].get('type') != 'end'):
                continue
            traces.append((rows[1:-1], rows[-1]))
            break
        else:
            raise ValueError(f'No complete {name} recording for seed {seed} in {directory}')
    return traces


def trajectory_segments(rows):
    """Split sampled motion at jumps such as teleportation."""
    segment = []
    for row in rows:
        point = row['x'], row['y']
        if segment and math.dist(segment[-1], point) > 128:
            yield segment
            segment = []
        segment.append(point)
    if segment:
        yield segment


def draw_traces(surface, project, traces, route_color=ROUTE):
    bounds = surface.get_clip()
    layer = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    damage_layer = layer.copy()
    layer.set_clip(bounds)
    damage_layer.set_clip(bounds)
    hits = 0
    for rows, end in traces:
        layer.fill((0, 0, 0, 0))
        for segment in trajectory_segments(rows):
            if len(segment) > 1:
                pygame.draw.lines(layer, route_color, False, [project(point) for point in segment], 2)
        surface.blit(layer, (0, 0))
        for before, after in pairwise(rows + [end]):
            lost = max(0, before['health']) - max(0, after['health'])
            if lost <= 0:
                continue
            hits += 1
            # A regular tick has a new position; the end record only has HP.
            position = after if 'x' in after else before
            point = project((position['x'], position['y']))
            radius = min(9, round(2 + math.sqrt(lost)))
            pygame.draw.circle(damage_layer, DAMAGE, point, radius)
            pygame.draw.circle(damage_layer, '#ffb088', point, 1)
    surface.blit(damage_layer, (0, 0))
    return hits


def draw_level(name, level, path, traces=None, *, plan=None, run_caption=None, steps=(), overlay=None):
    pygame.font.init()
    trace_caption_y = max(1137, 695 + 21 * len(steps))
    height = max(1210, trace_caption_y + 73)
    surface = pygame.Surface((1580, height))
    surface.fill(BACKGROUND)
    title = pygame.font.Font(None, 60)
    text = pygame.font.Font(None, 27)
    small = pygame.font.Font(None, 23)

    def label(value, position, font=text, color=INK):
        surface.blit(font.render(value, True, color), position)

    label(name, (37, 26), title)
    label(run_caption or ('Freedoom 2 / Bot routes and health loss' if traces else
                         'Freedoom 2 / Level geometry from WAD'), (38, 84), text, MUTED)
    area = pygame.Rect(28, 128, 1240, 1040)
    min_x, min_y = map(min, zip(*level.vertices))
    max_x, max_y = map(max, zip(*level.vertices))
    scale = min((area.width - 52) / (max_x - min_x), (area.height - 52) / (max_y - min_y))
    mid_x = (min_x + max_x) / 2
    mid_y = (min_y + max_y) / 2

    def project(point):
        x, y = point
        return round(area.centerx + (x - mid_x) * scale), round(area.centery - (y - mid_y) * scale)

    doors, lifts = features(level)
    highlights = []
    switches = set()
    exits = set()
    surface.set_clip(area)
    for line in level.lines:
        a, b = project(line.start), project(line.end)
        midpoint = ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2)
        if line.back is None or line.flags & 1:
            pygame.draw.line(surface, WALL, a, b, 2)
        elif level.sectors[line.front][:2] != level.sectors[line.back][:2]:
            pygame.draw.aaline(surface, STEP, a, b)
        if line.back is not None:
            for side, other in ((line.front, line.back), (line.back, line.front)):
                if side in doors and doors.get(other) != doors[side]:
                    highlights.append((doors[side], a, b))
                if side in lifts and other not in lifts:
                    highlights.append((LIFT, a, b))
        if line.action in EXITS:
            exits.add(midpoint)
            highlights.append((EXIT, a, b))
        elif line.action in SWITCHES:
            switches.add(midpoint)
    for color, a, b in highlights:
        pygame.draw.line(surface, color, a, b, 4)

    if overlay:
        overlay.paint(surface, project)
    elif steps:
        for step in steps:
            if len(step['segment']) > 1:
                pygame.draw.lines(surface, PLAN, False,
                                  [project(point) for point in step['segment']], 4)
    elif plan and len(plan) > 1:
        pygame.draw.lines(surface, PLAN, False, [project(point) for point in plan], 5)
    if plan is not None and traces:
        rows, _ = traces[0]
        for segment in trajectory_segments(rows):
            if len(segment) > 1:
                pygame.draw.lines(surface, ACTUAL, False, [project(point) for point in segment], 2)
        if rows:
            pygame.draw.circle(surface, ACTUAL, project((rows[-1]['x'], rows[-1]['y'])), 6, 2)
    elif traces:
        hits = draw_traces(surface, project, traces)
    for point in switches:
        pygame.draw.rect(surface, SWITCH, pygame.Rect(point[0] - 4, point[1] - 4, 9, 9))
    for point in exits:
        pygame.draw.circle(surface, EXIT, point, 9, 3)
    for x, y, angle, kind, flags in level.things:
        point = project((x, y))
        if kind == 1:
            direction = math.radians(angle)
            arrow = [(round(point[0] + math.cos(direction + offset) * radius),
                      round(point[1] - math.sin(direction + offset) * radius))
                     for offset, radius in ((0, 13), (2.45, 10), (-2.45, 10))]
            pygame.draw.polygon(surface, START, arrow)
        elif kind in KEYS and flags & 2 and not flags & 16:
            px, py = point
            diamond = [(px, py - 9), (px + 9, py), (px, py + 9), (px - 9, py)]
            pygame.draw.polygon(surface, LOCK_COLORS[KEYS[kind]], diamond)
            pygame.draw.polygon(surface, INK, diamond, 1)
    positions = []
    for number, step in enumerate(steps, 1):
        anchor = project(step['point'])
        for radius in (20, 34, 49, 64, 80):
            candidates = [(round(anchor[0] + radius * math.cos(i * math.pi / 4)),
                           round(anchor[1] + radius * math.sin(i * math.pi / 4)))
                          for i in range(8)]
            available = [point for point in candidates if area.inflate(-30, -30).collidepoint(point)
                         and all(math.dist(point, other) >= 26 for other in positions)]
            if available:
                break
        marker = available[0] if available else anchor
        positions.append(marker)
        pygame.draw.line(surface, PLAN, anchor, marker, 2)
        pygame.draw.circle(surface, BACKGROUND, marker, 11)
        pygame.draw.circle(surface, PLAN, marker, 11, 2)
        index = small.render(str(number), True, INK)
        surface.blit(index, index.get_rect(center=marker))
    surface.set_clip(None)
    pygame.draw.rect(surface, STEP, area, 1)

    sidebar = pygame.Rect(1284, 128, 274, height - 170)
    pygame.draw.rect(surface, PANEL, sidebar, border_radius=12)
    label('Map legend', (1307, 153))
    legend = [
        (WALL, 'Wall or barrier'), (STEP, 'Floor or ceiling edge'),
        (DOOR, 'Door'), (LOCK_COLORS['blue'], 'Blue lock / key'),
        (LOCK_COLORS['yellow'], 'Yellow lock / key'), (LOCK_COLORS['red'], 'Red lock / key'),
        (LIFT, 'Lift'), (SWITCH, 'Switch'), (START, 'Player start'), (EXIT, 'Exit'),
    ]
    for i, (color, caption) in enumerate(legend):
        y = 208 + i * 41
        if color in LOCK_COLORS.values():
            pygame.draw.line(surface, color, (1307, y + 7), (1320, y + 7), 4)
            pygame.draw.polygon(surface, color,
                                [(1328, y + 1), (1334, y + 7), (1328, y + 13), (1322, y + 7)])
        elif color == SWITCH:
            pygame.draw.rect(surface, color, (1315, y + 3, 9, 9))
        elif color == START:
            pygame.draw.polygon(surface, color,
                                [(1328, y + 7), (1313, y), (1313, y + 14)])
        elif color == EXIT:
            pygame.draw.circle(surface, color, (1319, y + 7), 6, 2)
        else:
            pygame.draw.line(surface, color, (1307, y + 7), (1332, y + 7), 4)
        label(caption, (1344, y - 2), small)
    if overlay:
        overlay.legend(surface, label, small)
    elif steps:
        label('Planned actions', (1307, 646))
        for number, step in enumerate(steps, 1):
            y = 680 + (number - 1) * 21
            label(f'{number:02}', (1307, y), small, PLAN)
            label(step['label'], (1344, y), small)
        if traces:
            label('Blue line: actual route', (1307, trace_caption_y), small, ACTUAL)
    elif plan is not None:
        pygame.draw.line(surface, PLAN, (1307, 663), (1332, 663), 4)
        label('Planned route', (1344, 654), small)
        pygame.draw.line(surface, ACTUAL, (1307, 704), (1332, 704), 3)
        label('Actual route', (1344, 695), small)
        pygame.draw.circle(surface, ACTUAL, (1319, 745), 6, 2)
        label('Last position', (1344, 736), small)
    elif traces:
        label(f'{len(traces)} recorded games', (1307, 653))
        pygame.draw.line(surface, ROUTE[:3], (1307, 705), (1332, 705), 3)
        label('Player paths', (1344, 696), small)
        pygame.draw.circle(surface, DAMAGE[:3], (1319, 747), 5)
        label('Health loss', (1344, 738), small)
        label(f'{hits:,} health drops', (1307, 792), small, MUTED)
        label('Larger dots = more HP lost', (1307, 823), small, MUTED)
    label('North up / Keys shown on skill 3', (38, 1178), small, MUTED)
    path.parent.mkdir(parents=True, exist_ok=True)
    pygame.image.save(surface, str(path))


def draw_run(name, level, log_path):
    with log_path.open(encoding='utf-8') as stream:
        start, *rows, end = map(json.loads, stream)
    if start['type'] != 'start' or end['type'] != 'end':
        raise ValueError(f'Incomplete game log: {log_path}')
    plan = start['route']
    if rows and plan and not start.get('map'):
        plan = [(rows[0]['x'], rows[0]['y']), *plan]
    caption = f"Seed {start['seed']} / {end['outcome']} / {end['tic']} tics"
    if not start.get('monsters', True):
        caption += ' / no monsters'
    path = log_path.with_suffix('.png')
    steps = [step for step in start.get('plan_steps', ()) if 'segment' in step]
    draw_level(name, level, path, [(rows, end)], plan=plan, run_caption=caption, steps=steps)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('level', choices=LEVELS)
    parser.add_argument('--output', type=Path, required=True, help='Output PNG')
    parser.add_argument('--seed-list', type=Path, help='Overlay complete runs for [seed, engine_seed] pairs')
    parser.add_argument('--action-plan', action='store_true', help='Draw the ordered actions before a game')
    parser.add_argument('--replays', type=Path, default=ROOT / 'replays')
    args = parser.parse_args()
    if args.output.suffix.lower() != '.png':
        parser.error('--output must have a .png extension')
    try:
        if args.action_plan:
            from bot import load_route, describe_plan
            level, _, route = load_route(args.level)
            plan, steps = describe_plan(route)
            draw_level(args.level, level, args.output, plan=plan, steps=steps,
                       run_caption='Freedoom 2 / Start-to-exit plan')
        else:
            level = read_level(Path(vizdoom.install_path) / 'freedoom2.wad', args.level)
            traces = read_traces(args.replays, args.level, args.seed_list) if args.seed_list else None
            draw_level(args.level, level, args.output, traces)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(args.output)


if __name__ == '__main__':
    main()
