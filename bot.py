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
from video import Video

ROOT = Path(__file__).resolve().parent
WAD = Path(vzd.install_path) / 'freedoom2.wad'
TIC_LIMIT = 3500
MONSTERS = {
    'ZombieMan', 'ShotgunGuy', 'DoomImp', 'Demon', 'Spectre',
    'ChaingunGuy', 'MarineChainsawVzd', 'Zombieman',
}


@cache
def load_route(name):
    level = read_level(WAD, name)
    navigation = Navigation(level)
    route = navigation.plan()
    if route is None:
        raise ValueError(f'No walkable route to an exit in {name}')
    return level, navigation, route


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


def follow_route(navigation, route, waypoint, position):
    points = route.points
    while waypoint < len(points) - 1 and math.dist(position, points[waypoint]) < 16:
        waypoint += 1
    if waypoint < len(points) - 1 and math.dist(position, points[waypoint]) < 85:
        following = points[waypoint + 1]
        if math.dist(position, following) < 95 and navigation.clear_segment(position, following, margin=2):
            waypoint += 1
    return waypoint


def run(seed, version='new', *, level_name='MAP01'):
    if version != 'new':
        raise ValueError('Use compare_planner.py to run the archived fixed-route bot')
    engine_seed = int(np.random.RandomState(seed).randint(0, 2**32, dtype=np.uint32))
    if not 0 < engine_seed < 2**31 - 1:
        raise ValueError(f'Seed {seed} makes Windows truncate the engine seed')
    level, navigation, initial_route = load_route(level_name)
    route = initial_route
    folder = ROOT / 'replays'
    folder.mkdir(exist_ok=True)
    path = folder / f'{level_name.lower()}_planner_{seed}_{datetime.now():%Y%m%d_%H%M%S_%f}'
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
    game.set_episode_timeout(TIC_LIMIT)
    game.set_available_buttons([
        vzd.Button.MOVE_FORWARD_BACKWARD_DELTA, vzd.Button.TURN_LEFT_RIGHT_DELTA,
        vzd.Button.SPEED, vzd.Button.USE, vzd.Button.ATTACK, vzd.Button.SELECT_WEAPON3,
    ])
    game.set_available_game_variables([
        vzd.GameVariable.POSITION_X, vzd.GameVariable.POSITION_Y, vzd.GameVariable.ANGLE,
        vzd.GameVariable.HEALTH, vzd.GameVariable.ARMOR, vzd.GameVariable.SELECTED_WEAPON_AMMO,
        vzd.GameVariable.WEAPON3, vzd.GameVariable.AMMO3, vzd.GameVariable.SELECTED_WEAPON,
    ])
    video = None
    try:
        game.init()
        game.set_seed(seed)
        game.new_episode(path.with_suffix('.lmp').as_posix())
        video = Video(path.with_suffix('.mp4'), 320, 240)
        with path.with_suffix('.jsonl').open('w', encoding='utf-8') as log, precise_timer():
            def record(row):
                log.write(json.dumps(row, separators=(',', ':')) + '\n')

            planned = [*route.points, route.exit_point] if route.exit_line.action in {11, 51} else route.points
            record({'type': 'start', 'seed': seed, 'engine_seed': engine_seed, 'skill': 3,
                    'version': version, 'map': level_name, 'route': planned})
            waypoint = min(1, len(route.points) - 1)
            elapsed = 0
            barrel_attempts = {}
            blast_until = 0
            gun_cooldown = 0
            gun_chase = 0
            progress_tick = 0
            progress_position = route.points[0]
            while not game.is_episode_finished() and not game.is_player_dead():
                state = game.get_state()
                x, y, angle, health, armor, ammo, shotgun, shells, weapon = state.game_variables
                position = (x, y)
                tick = game.get_episode_time()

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
                    enemy = min(enemies, key=lambda label: (abs(label_error(label)) / label.width, -label.width))
                    cmd = aim_at(enemy, speed=35 if enemy.width < 18 else 0)
                elif not using_exit and not shotgun and tick >= gun_cooldown:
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
                        'target_x': target[0], 'target_y': target[1], 'action': cmd,
                        'visible': [{'name': label.object_name, 'x': label.x, 'width': label.width}
                                    for label in enemies]})
                game.make_action(cmd, 1)
                elapsed += 1
            health = game.get_game_variable(vzd.GameVariable.HEALTH)
            dead = game.is_player_dead() or health <= 0
            outcome = 'death' if dead else 'timeout' if elapsed >= TIC_LIMIT - 1 else 'exit'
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
    print(seed, outcome, elapsed, path.name, flush=True)
    return {'version': version, 'seed': seed, 'engine_seed': engine_seed,
            'outcome': outcome, 'tics': elapsed, 'replay': path.name}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--map', choices=LEVELS, default='MAP01')
    parser.add_argument('seeds', nargs='+', type=int)
    args = parser.parse_args()
    for seed in args.seeds:
        run(seed, level_name=args.map)
