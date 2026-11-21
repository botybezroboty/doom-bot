"""Compare the fixed-route baseline and the WAD planner on the same MAP01 seeds."""

import argparse
import csv
import json
import re
import subprocess
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path
from types import ModuleType

import numpy as np
import vizdoom

from check_all import check_artifacts, recorded_seed, verify_exit
from draw_level import LEVELS, draw_run, read_level

ROOT = Path(__file__).resolve().parent
BASELINE = '19b387b'
FIELDS = ('side', 'seed', 'engine_seed', 'outcome', 'tics', 'replay')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def fresh_pairs():
    # Include older versions of the result tables and seed lists as well.
    used = set()
    for entry in git('rev-list', '--objects', '--all').splitlines():
        oid, _, name = entry.partition(b' ')
        if name.endswith((b'.csv', b'.json')):
            used.update(map(int, re.findall(rb'\b\d{1,10}\b', git('cat-file', 'blob', oid.decode()))))
    for path in (ROOT / 'replays').glob('*.jsonl'):
        with path.open(encoding='utf-8') as stream:
            start = json.loads(stream.readline())
        used.update(start[key] for key in ('seed', 'engine_seed') if key in start)
    for folder in ('replays', 'human-runs'):
        used.update(recorded_seed(path) for path in (ROOT / folder).glob('*.lmp'))
    pairs = []
    for seed in range(900_000_000, 900_010_000):
        engine = int(np.random.RandomState(seed).randint(0, 2**32, dtype=np.uint32))
        if seed not in used and 0 < engine < 2**31 - 1 and engine not in used:
            pairs.append((seed, engine))
            used.update((seed, engine))
            if len(pairs) == 100:
                return pairs
    raise RuntimeError('Could not select 100 unused seeds')


@cache
def baseline():
    module = ModuleType('fixed_route_baseline')
    module.__file__ = str(ROOT / 'bot.py')
    source = git('show', f'{BASELINE}:bot.py')
    exec(compile(source, f'{BASELINE}:bot.py', 'exec'), module.__dict__)
    return module


@cache
def map_geometry(name):
    return read_level(Path(vizdoom.install_path) / 'freedoom2.wad', name)


def run_pair(job):
    side, seed, engine, name = job
    if side == 'baseline':
        result = baseline().run(seed)
    else:
        from bot import run
        result = run(seed, level_name=name, monsters=side != 'planner_nomons')
    replay = ROOT / 'replays' / f"{result['replay']}.lmp"
    check_artifacts(replay, engine)
    if side == 'baseline':
        draw_run(name, map_geometry(name), replay.with_suffix('.jsonl'))
    if not replay.with_suffix('.png').is_file():
        raise RuntimeError(f'Missing route image for {replay}')
    if result['outcome'] == 'exit':
        verify_exit(result)
    return {'side': side, **{name: result[name] for name in FIELDS[1:]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    select = commands.add_parser('seeds')
    select.add_argument('output', type=Path)
    run = commands.add_parser('run')
    run.add_argument('side', choices=('baseline', 'planner'))
    run.add_argument('seeds', type=Path)
    run.add_argument('output', type=Path)
    run.add_argument('--workers', type=int, default=5)
    run.add_argument('--map', choices=LEVELS, default='MAP01')
    run.add_argument('--both-modes', action='store_true', help='Also run a route-only series without monsters')
    args = parser.parse_args()
    if args.command == 'seeds':
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(fresh_pairs(), stream)
            stream.write('\n')
        return

    from hidden_desktop import run_on_hidden_desktop
    run_on_hidden_desktop()
    pairs = json.loads(args.seeds.read_text(encoding='utf-8'))
    if not pairs or any(len(set(column)) != len(pairs) for column in zip(*pairs)):
        parser.error('Expected distinct input and engine seeds')
    if args.side == 'baseline' and (args.map != 'MAP01' or args.both_modes):
        parser.error('The archived baseline only supports MAP01 with monsters')
    sides = (args.side, 'planner_nomons') if args.both_modes else (args.side,)
    jobs = [(side, seed, engine, args.map) for seed, engine in pairs for side in sides]
    with (args.output.open('x', encoding='utf-8', newline='') as stream,
          ProcessPoolExecutor(max_workers=args.workers) as pool):
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for result in pool.map(run_pair, jobs):
            writer.writerow(result)
            stream.flush()


if __name__ == '__main__':
    main()
