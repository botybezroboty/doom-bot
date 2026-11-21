"""A rule-based Freedoom bot that plans routes from the selected level."""

if __name__ == '__main__':
    from hidden_desktop import run_on_hidden_desktop
    run_on_hidden_desktop()

import argparse
import json
import math
import os
from datetime import datetime
from functools import cache
from pathlib import Path

os.environ['SDL_VIDEODRIVER'] = 'dummy'
import numpy as np
import vizdoom as vzd

from defend_the_center import precise_timer
from draw_level import LEVELS, draw_run, read_level
from navigation import Navigation
from progression import PlanningBudgetExceeded, Progression
from video import Video

ROOT = Path(__file__).resolve().parent
WAD = Path(vzd.install_path) / 'freedoom2.wad'
TIC_LIMIT = 3500
GEOMETRY_LIMIT = 256
MONSTERS = {
    'ZombieMan', 'ShotgunGuy', 'DoomImp', 'Demon', 'Spectre',
    'ChaingunGuy', 'MarineChainsawVzd', 'Zombieman',
}


class RouteUnavailable(ValueError):
    """The planner exhausted its modeled alternatives without reaching an exit."""


@cache
def load_route(name, geometry_limit=GEOMETRY_LIMIT):
    level = read_level(WAD, name)
    navigation = Navigation(level)
    return level, navigation, find_route(name, level, navigation, geometry_limit)


def find_route(name, level, navigation, geometry_limit=None, visited=None):
    route = navigation.plan()
    if route is None:
        budget_error = None
        for extended in (False, True):
            try:
                route = Progression(level, extended_lifts=extended, geometry_limit=geometry_limit).plan(visited)
            except PlanningBudgetExceeded as error:
                budget_error = error
            if route is not None:
                break
        if route is None:
            if budget_error is not None:
                raise budget_error
            raise RouteUnavailable(f'No walkable route to an exit in {name}')
    return route


def angle_error(position, angle, target):
    dx, dy = target[0] - position[0], target[1] - position[1]
    return (math.degrees(math.atan2(dy, dx)) - angle + 180) % 360 - 180


def steer(position, angle, target, tick, exit_switch=False):
    error = angle_error(position, angle, target)
    turn = max(-15, min(15, -error))
    if exit_switch:
        return [0, turn, 1, int(abs(error) < 15 and tick % 2 == 0), 0]
    distance = math.dist(position, target)
    speed = min(100, max(18, distance * 1.55)) if abs(error) < 28 else 0
    return [speed, turn, 1, int(tick % 8 == 0), 0]


def label_error(label):
    return label.x + label.width / 2 - 160


def aim_at(label, speed=0):
    turn = max(-12, min(12, label_error(label) * 0.18))
    return [speed, turn, 1, 0, int(label.x <= 160 < label.x + label.width)]


def fight_on_route(cmd, enemies, stalled):
    """Shoot when a threat crosses the view. Stop to clear a nearby blocker."""
    centered = [label for label in enemies if label.x <= 160 < label.x + label.width]
    close = [label for label in enemies if label.width >= 20 and abs(label_error(label)) < 48]
    if stalled and close:
        return aim_at(min(close, key=lambda label: abs(label_error(label)) / label.width))
    if centered and abs(cmd[1]) <= 8:
        cmd[4] = 1
    return cmd


def follow_route(navigation, route, waypoint, position):
    points = route.points
    while waypoint < len(points) - 1 and math.dist(position, points[waypoint]) < 16:
        waypoint += 1
    if waypoint < len(points) - 1 and math.dist(position, points[waypoint]) < 85:
        following = points[waypoint + 1]
        if math.dist(position, following) < 95 and navigation.clear_segment(position, following, margin=2):
            waypoint += 1
    return waypoint


def describe_plan(route):
    if not isinstance(route, tuple):
        plan = [*route.points, route.exit_point] if route.exit_line.action in {11, 51} else route.points
        return plan, []
    steps = []
    for step in route:
        action = step.action
        segment = list(step.points)
        if action.kind == 'lift':
            segment.extend(step.board_path)
            segment.extend((action.board, action.destination))
        elif action.kind in {'key', 'cross', 'teleport', 'walk_exit'}:
            segment.append(action.target)
        if action.retreat is not None:
            segment.extend((action.retreat, step.points[-1]))
        point = action.target if action.kind != 'teleport' else tuple(
            (a + b) / 2 for a, b in zip(action.approach, action.target))
        steps.append({'label': action.label, 'point': point, 'segment': segment})
    return [point for step in steps for point in step['segment']], steps


class StepController:
    def __init__(self, steps, *, crusher_bounds=()):
        self.steps = steps
        self.index = 0
        self.waypoint = min(1, len(steps[0].points) - 1)
        self.phase = 'approach'
        self.activated = 0
        self.last_bump = -100
        self.progress_tick = 0
        self.progress_position = steps[0].points[0]
        self.previous_position = steps[0].points[0]
        self.board_waypoint = 0
        self.route = steps[0]
        self.crusher_bounds = crusher_bounds

    def advance(self, position, tick):
        if self.index < len(self.steps) - 1:
            self.index += 1
            self.route = self.steps[self.index]
            self.waypoint = min(1, len(self.route.points) - 1)
            self.phase = 'approach'
            self.progress_tick, self.progress_position = tick, position

    def control(self, position, height, angle, tick):
        velocity = tuple(value - previous for value, previous in zip(position, self.previous_position))
        self.previous_position = position
        speed = math.hypot(*velocity)

        def move(target, precise=False):
            cmd = steer(position, angle, target, tick)
            cmd[3] = 0
            if precise:
                distance = math.dist(position, target)
                cmd[0] = min(cmd[0], max(5, distance * 0.42))
                if speed > max(0.9, distance * 0.16):
                    heading = math.radians(angle)
                    forward_speed = velocity[0] * math.cos(heading) + velocity[1] * math.sin(heading)
                    if forward_speed > 0.8:
                        cmd[0] = -min(45, forward_speed * 10)
            return cmd, target, False

        step = self.route
        action = step.action
        if self.phase == 'approach':
            if math.dist(position, self.progress_position) >= 30:
                self.progress_tick, self.progress_position = tick, position
            if tick - self.progress_tick >= 130:
                nav = step.navigation
                starts = nav.nearby_cells(position, 24)
                if starts:
                    found = nav.path(position, starts[0], {nav.to_cell(step.points[-1])})
                    if found:
                        self.route = step = type(step)(action, found[0], nav, step.board_path)
                        self.waypoint = min(1, len(step.points) - 1)
                self.progress_tick, self.progress_position = tick, position
            self.waypoint = follow_route(step.navigation, step, self.waypoint, position)
            target = step.points[self.waypoint]
            last = self.waypoint == len(step.points) - 1
            if not last or math.dist(position, target) > 12 or speed > 1.4:
                turning = False
                near_crusher = any(left <= position[0] <= right and bottom <= position[1] <= top
                                   for left, bottom, right, top in self.crusher_bounds)
                if near_crusher and not last and self.waypoint > 0:
                    incoming = angle_error(step.points[self.waypoint - 1], 0, target)
                    turn = abs(angle_error(target, incoming, step.points[self.waypoint + 1]))
                    turning = turn >= 30 and math.dist(position, target) < 75
                cmd, _, _ = move(target, precise=last or turning)
                if (tick - self.progress_tick >= 20 and tick - self.last_bump >= 72
                        and math.dist(position, target) >= 18 and abs(angle_error(position, angle, target)) < 14):
                    cmd[3] = 1
                    self.last_bump = tick
                return cmd, target, False
            self.phase = 'activate'

        if action.kind == 'key':
            close = math.dist(position, action.target) <= 13
            correct_floor = action.floor is None or abs(height - action.floor) <= 24
            if close and correct_floor:
                self.advance(position, tick)
            return steer(position, angle, action.target, tick), action.target, True

        if action.kind in {'use', 'shoot', 'exit'}:
            if self.phase == 'retreat':
                if math.dist(position, action.retreat) <= 12 and speed <= 1.4:
                    self.advance(position, tick)
                cmd, _, _ = move(action.retreat, precise=True)
                return cmd, action.retreat, True
            cmd = steer(position, angle, action.target, tick, exit_switch=True)
            if math.dist(position, action.target) > 60:
                if self.phase == 'activate':
                    self.phase = 'approach'
                    return move(step.points[-1], precise=True)
                cmd[3] = 0
            if action.kind != 'exit' and self.phase == 'wait':
                cmd[3] = 0
            if action.kind == 'shoot':
                cmd[3], cmd[4] = 0, cmd[3]
            if self.phase == 'activate' and (cmd[3] or cmd[4]) and action.kind != 'exit':
                self.phase, self.activated = 'wait', tick
            if self.phase == 'wait' and tick - self.activated >= 18:
                if action.retreat is None:
                    self.advance(position, tick)
                else:
                    self.phase = 'retreat'
            return cmd, action.target, True

        if action.kind == 'lift':
            if self.phase == 'activate':
                if action.walk_trigger:
                    cmd, _, _ = move(action.target)
                    triggered = math.dist(position, action.target) <= 15
                else:
                    cmd = steer(position, angle, action.target, tick, exit_switch=True)
                    triggered = cmd[3]
                if triggered:
                    self.phase = 'to_lift' if step.board_path else 'board'
                    self.activated, self.board_waypoint = tick, 0
                return cmd, action.target, True
            if self.phase == 'to_lift':
                point = step.board_path[self.board_waypoint]
                if math.dist(position, point) <= 13:
                    if self.board_waypoint < len(step.board_path) - 1:
                        self.board_waypoint += 1
                        point = step.board_path[self.board_waypoint]
                    else:
                        self.phase, self.activated = 'board', tick
                cmd, _, _ = move(point)
                return cmd, point, True
            if self.phase == 'board':
                if math.dist(position, action.board) <= 13:
                    self.phase = 'ride'
                elif tick - self.activated >= 150:
                    self.phase = 'activate'
                cmd, _, _ = move(action.board, precise=True)
                return cmd, action.board, True
            floor_pending = height > action.floor + 12 if action.descending else height < action.floor - 12
            if self.phase == 'ride' and floor_pending:
                return [0, 0, 1, 0, 0], action.board, True
            self.phase = 'leave'
            if math.dist(position, action.destination) <= 13 and speed <= 1.4:
                self.advance(position, tick)
            cmd, _, _ = move(action.destination, precise=True)
            return cmd, action.destination, True

        landing = action.destination or action.target
        if math.dist(position, landing) <= 16 and action.kind != 'walk_exit':
            self.advance(position, tick)
        return steer(position, angle, action.target, tick), action.target, True


def level_tic_limit(level, route):
    width, height = (max(axis) - min(axis) for axis in zip(*level.vertices))
    actions = len(route) if isinstance(route, tuple) else 0
    return max(TIC_LIMIT, math.ceil((width + height) / 2) + 120 * actions)


def crusher_bounds(level):
    tags = {line.tag for line in level.lines if line.action in {6, 25, 44, 72, 73, 77, 141} and line.tag}
    for sector, entry in enumerate(level.sectors):
        if entry[-1] in tags:
            points = [point for line in level.lines if sector in (line.front, line.back)
                      for point in (line.start, line.end)]
            if points:
                xs, ys = zip(*points)
                yield min(xs) - 125, min(ys) - 125, max(xs) + 125, max(ys) + 125


def run(seed, version='new', *, level_name='MAP01', monsters=True, prepared=None, report=True):
    if version != 'new':
        raise ValueError('Use compare_planner.py to run the archived fixed-route bot')
    engine_seed = int(np.random.RandomState(seed).randint(0, 2**32, dtype=np.uint32))
    if not 0 < engine_seed < 2**31 - 1:
        raise ValueError(f'Seed {seed} makes Windows truncate the engine seed')
    level, navigation, initial_route = prepared if prepared is not None else load_route(level_name)
    route = initial_route
    controller = StepController(route, crusher_bounds=tuple(crusher_bounds(level))) if isinstance(route, tuple) else None
    limit = level_tic_limit(level, route)
    folder = ROOT / 'replays'
    folder.mkdir(exist_ok=True)
    mode = 'planner' if monsters else 'planner_nomons'
    path = folder / f'{level_name.lower()}_{mode}_{seed}_{datetime.now():%Y%m%d_%H%M%S_%f}'
    game = vzd.DoomGame()
    game.set_doom_game_path(str(WAD))
    game.set_doom_map(level_name)
    game.set_doom_skill(3)
    game.set_window_visible(False)
    game.set_sound_enabled(False)
    game.set_screen_resolution(vzd.ScreenResolution.RES_320X240)
    game.set_screen_format(vzd.ScreenFormat.RGB24)
    game.set_render_hud(True)
    game.set_render_minimal_hud(False)
    game.set_labels_buffer_enabled(True)
    game.set_episode_timeout(limit)
    if not monsters:
        game.add_game_args('-nomonsters')
    game.set_available_buttons([
        vzd.Button.MOVE_FORWARD_BACKWARD_DELTA, vzd.Button.TURN_LEFT_RIGHT_DELTA,
        vzd.Button.SPEED, vzd.Button.USE, vzd.Button.ATTACK, vzd.Button.SELECT_WEAPON3,
    ])
    variables = [
        vzd.GameVariable.POSITION_X, vzd.GameVariable.POSITION_Y, vzd.GameVariable.ANGLE,
        vzd.GameVariable.HEALTH, vzd.GameVariable.ARMOR, vzd.GameVariable.SELECTED_WEAPON_AMMO,
        vzd.GameVariable.WEAPON3, vzd.GameVariable.AMMO3, vzd.GameVariable.SELECTED_WEAPON,
    ]
    if controller:
        variables.append(vzd.GameVariable.POSITION_Z)
    game.set_available_game_variables(variables)
    video = None
    try:
        game.init()
        game.set_seed(seed)
        game.new_episode(path.with_suffix('.lmp').as_posix())
        video = Video(path.with_suffix('.mp4'), 320, 240)
        with path.with_suffix('.jsonl').open('w', encoding='utf-8') as log, precise_timer():
            def record(row):
                log.write(json.dumps(row, separators=(',', ':')) + '\n')

            planned, plan_steps = describe_plan(route)
            record({'type': 'start', 'seed': seed, 'engine_seed': engine_seed, 'skill': 3,
                    'version': version, 'map': level_name, 'route': planned, 'plan_steps': plan_steps,
                    'monsters': monsters, 'limit': limit})
            waypoint = 0 if controller else min(1, len(route.points) - 1)
            elapsed = 0
            barrel_attempts = {}
            blast_until = 0
            gun_cooldown = 0
            gun_chase = 0
            progress_tick = 0
            progress_position = navigation.start
            while not game.is_episode_finished() and not game.is_player_dead():
                state = game.get_state()
                x, y, angle, health, armor, ammo, shotgun, shells, weapon, *extra = state.game_variables
                position = (x, y)
                tick = game.get_episode_time()

                if controller:
                    cmd, target, using_exit = controller.control(position, extra[0], angle, tick)
                    waypoint = controller.waypoint
                else:
                    if math.dist(position, progress_position) >= 36:
                        progress_position, progress_tick = position, tick
                    if tick - progress_tick >= 160:
                        updated = navigation.plan(position)
                        if updated is not None:
                            route = updated
                            waypoint = min(1, len(route.points) - 1)
                        progress_position, progress_tick = position, tick
                    waypoint = follow_route(navigation, route, waypoint, position)
                    target = route.points[waypoint]
                    using_exit = (route.exit_line.action in {11, 51} and waypoint == len(route.points) - 1
                                  and math.dist(position, target) <= 16)
                    if using_exit:
                        target = route.exit_point
                    cmd = steer(position, angle, target, tick, exit_switch=using_exit)

                visible = [label for label in state.labels if label.width > 0
                           and (state.labels_buffer == label.value).any()]
                enemies = [label for label in visible if label.object_name in MONSTERS]
                barrels = []
                for label in visible:
                    if label.object_name != 'ExplosiveBarrel':
                        continue
                    origin, attempts = barrel_attempts.get(label.object_id, (position, 0))
                    if math.dist(origin, position) > 96:
                        origin, attempts = position, 0
                    barrel_attempts[label.object_id] = (origin, attempts)
                    if 6 <= label.width <= 18 and attempts < 70:
                        barrels.append(label)

                if tick < gun_cooldown or using_exit:
                    gun_chase = 0
                if not using_exit and barrels and ammo > 0:
                    barrel = min(barrels, key=lambda label: abs(label_error(label)))
                    origin, attempts = barrel_attempts[barrel.object_id]
                    barrel_attempts[barrel.object_id] = (origin, attempts + 1)
                    cmd = aim_at(barrel)
                    if cmd[4]:
                        blast_until = tick + 35
                elif not using_exit and enemies and ammo > 0:
                    if controller:
                        cmd = fight_on_route(cmd, enemies, tick - controller.progress_tick >= 14)
                    else:
                        enemy = min(enemies, key=lambda label: (abs(label_error(label)) / label.width, -label.width))
                        cmd = aim_at(enemy, speed=35 if enemy.width < 18 else 0)
                elif not using_exit and monsters and not shotgun and tick >= gun_cooldown:
                    guns = [label for label in visible if label.object_name == 'Shotgun'
                            and abs(label_error(label)) < 80 and label.y + label.height > 110]
                    if guns:
                        gun = min(guns, key=lambda label: abs(label_error(label)) / label.width)
                        gun_chase += 1
                        if gun_chase < 55:
                            error = label_error(gun)
                            cmd = [60 if abs(error) < 35 else 0, max(-12, min(12, error * 0.18)), 1, 0, 0]
                        else:
                            gun_cooldown = tick + 210
                    else:
                        gun_chase = 0
                if any(label.object_name == 'DeadExplosiveBarrel' for label in visible):
                    blast_until = tick + 35
                if tick < blast_until:
                    cmd[0] = 0
                cmd.append(int(shotgun and shells > 0 and weapon != 3))
                video.write(state.screen_buffer)
                record({'type': 'tic', 'tic': tick, 'x': x, 'y': y, 'angle': angle,
                        'waypoint': waypoint, 'health': health, 'armor': armor, 'ammo': ammo,
                        'shotgun': shotgun, 'shotgun_shells': shells, 'weapon': weapon,
                        'step': controller.index + 1 if controller else None,
                        'phase': controller.phase if controller else None,
                        'z': extra[0] if extra else None,
                        'target_x': target[0], 'target_y': target[1], 'action': cmd,
                        'visible': [{'name': label.object_name, 'x': label.x, 'width': label.width}
                                    for label in enemies]})
                game.make_action(cmd, 1)
                elapsed += 1
            health = game.get_game_variable(vzd.GameVariable.HEALTH)
            dead = game.is_player_dead() or health <= 0
            outcome = 'death' if dead else 'timeout' if elapsed >= limit - 1 else 'exit'
            record({'type': 'end', 'tic': elapsed, 'outcome': outcome, 'health': health})
    finally:
        if video:
            video.close()
        game.close()

    data = path.with_suffix('.lmp').read_bytes()
    if data[:4] != b'FORM' or data[8:16] != b'ZDEMZDHD':
        raise RuntimeError('Unknown replay format')
    offset = data.index(b'\0', 24) + 1
    if int.from_bytes(data[offset:offset + 4], 'big') != engine_seed:
        raise RuntimeError("The replay's seed differs from the expected one")
    draw_run(level_name, level, path.with_suffix('.jsonl'))
    if report:
        print(seed, outcome, elapsed, path.name, flush=True)
    return {'version': version, 'seed': seed, 'engine_seed': engine_seed,
            'outcome': outcome, 'tics': elapsed, 'replay': path.name}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--map', choices=LEVELS, default='MAP01')
    parser.add_argument('--no-monsters', action='store_true', help='Navigation diagnostics only')
    parser.add_argument('seeds', nargs='+', type=int)
    args = parser.parse_args()
    for seed in args.seeds:
        run(seed, level_name=args.map, monsters=not args.no_monsters)
