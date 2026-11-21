"""Play paired Freedoom benchmark games and render a summary PNG per level."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
from datetime import datetime
import json
import sys
from time import perf_counter

from bot import GEOMETRY_LIMIT, ROOT, WAD, RouteUnavailable, find_route, level_tic_limit, run
from check_all import check_artifacts, verify_exit
from draw_level import HOLDOUT_LEVELS, LEVELS, read_level
from hidden_desktop import run_on_hidden_desktop
from navigation import Navigation
from progression import PlanningBudgetExceeded
from suite_map import draw_suite_map

GAMES = 20
MODES = ('monsters', 'route_only')
FIELDS = ('map', 'mode', 'seed', 'engine_seed', 'planning_seconds', 'limit', 'outcome', 'tics', 'replay', 'detail')
COUNTED_OUTCOMES = ('exit', 'death', 'timeout')

_worker_level = None
_worker_plan = None


def init_worker(name, prepared):
    global _worker_level, _worker_plan
    _worker_level, _worker_plan = name, prepared


def play(job):
    mode, seed, engine = job
    row = dict(map=_worker_level, mode=mode, seed=seed, engine_seed=engine,
               limit=level_tic_limit(_worker_plan[0], _worker_plan[2]))
    try:
        result = run(seed, level_name=_worker_level, monsters=mode == 'monsters',
                     prepared=_worker_plan, report=False)
        row.update({key: result[key] for key in ('outcome', 'tics', 'replay')})
        replay = ROOT / 'replays' / f"{row['replay']}.lmp"
        check_artifacts(replay, engine)
        if not replay.with_suffix('.png').is_file():
            raise RuntimeError(f'Missing route image for {replay.name}')
        if row['outcome'] == 'exit':
            verify_exit(result, level=_worker_plan[0])
    except Exception as error:
        row.update(outcome='error', detail=f'{type(error).__name__}: {error}')
    return row


def read_trace(replay_name):
    log_path = ROOT / 'replays' / f'{replay_name}.jsonl'
    with log_path.open(encoding='utf-8') as file:
        entries = [json.loads(line) for line in file]
    if len(entries) < 2 or entries[0].get('type') != 'start' or entries[-1].get('type') != 'end':
        raise ValueError(f'Incomplete game log: {log_path.name}')
    return entries[1:-1], entries[-1]


def run_level(name, pairs, workers, output, writer):
    started = perf_counter()
    level = read_level(WAD, name, holdout=name in HOLDOUT_LEVELS)
    navigation = Navigation(level)
    searched = set()
    status = ''
    outcome = ''
    diagnostic = ''
    try:
        route = find_route(name, level, navigation, GEOMETRY_LIMIT, searched)
    except RouteUnavailable as error:
        status, outcome, diagnostic = 'No exit plan', 'no_plan', str(error)
    except PlanningBudgetExceeded as error:
        status, outcome, diagnostic = 'Planning limit reached', 'planning_limit', str(error)
    except Exception as error:
        if name not in HOLDOUT_LEVELS:
            raise
        status, outcome, diagnostic = 'Planning error', 'planning_error', f'{type(error).__name__}: {error}'
    planning_seconds = round(perf_counter() - started, 3)

    modes = {mode: [] for mode in MODES}
    counts = {mode: Counter() for mode in MODES}
    jobs = [(mode, seed, engine) for seed, engine in pairs for mode in MODES]
    if status:
        rows = [dict(map=name, mode=mode, seed=seed, engine_seed=engine,
                     outcome=outcome, detail=diagnostic, planning_seconds=planning_seconds)
                for mode, seed, engine in jobs]
        writer.writerows(rows)
        for row in rows:
            counts[row['mode']][outcome] += 1
    else:
        with ProcessPoolExecutor(max_workers=workers, initializer=init_worker,
                                 initargs=(name, (level, navigation, route))) as pool:
            for row in pool.map(play, jobs):
                row['planning_seconds'] = planning_seconds
                if row.get('replay'):
                    try:
                        modes[row['mode']].append(read_trace(row['replay']))
                    except (OSError, ValueError) as error:
                        row.update(outcome='error', detail=f'{type(error).__name__}: {error}')
                writer.writerow(row)
                counts[row['mode']][row['outcome']] += 1

    draw_suite_map(name, level, navigation, output / f'{name.lower()}.png', modes, status, searched)
    limit = '' if status else level_tic_limit(level, route)
    return name, limit, counts, diagnostic, planning_seconds


def print_table(summaries):
    print('| Poziom | Planowanie (s) | Limit tików | Wyjścia | Zgony | Limity | Bez potworów: wyjścia | Zgony | Limity | Brak startu w obu trybach |')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|---|')
    for name, limit, counts, detail, seconds in summaries:
        values = [str(counts[mode][outcome]) for mode in MODES for outcome in COUNTED_OUTCOMES]
        missing = '/'.join(str(sum(counts[mode][outcome] for outcome in
                                   ('no_plan', 'planning_limit', 'planning_error'))) for mode in MODES)
        if detail:
            if counts[MODES[0]]['planning_error']:
                reason = 'błąd planowania'
            else:
                reason = 'limit planowania' if counts[MODES[0]]['planning_limit'] else 'brak planu'
            missing += f' ({reason})'
        print('| ' + ' | '.join([name, f'{seconds:.3f}', str(limit or '—'), *values, missing]) + ' |')
    for name, _, counts, _, _ in summaries:
        for mode in MODES:
            if counts[mode]['error']:
                print(f'{name}, {mode}: błędy {counts[mode]["error"]}. Szczegóły w CSV.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=5)
    parser.add_argument('--holdout', action='store_true', help='Run the one-time MAP06-MAP15 evaluation')
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('--workers must be positive')
    pairs = json.loads((ROOT / 'seeds_planner.json').read_text(encoding='utf-8'))[:GAMES]
    if len(pairs) != GAMES or any(len(set(column)) != GAMES for column in zip(*pairs)):
        raise ValueError(f'Expected {GAMES} distinct input and engine seeds')

    run_on_hidden_desktop()
    sys.stdout.reconfigure(encoding='utf-8')
    output = ROOT / 'replays' / f'suite_{datetime.now():%Y%m%d_%H%M%S_%f}'
    output.mkdir(parents=True)
    (output / 'seeds.json').write_text(json.dumps(pairs) + '\n', encoding='utf-8')
    print(output, flush=True)
    summaries = []
    with (output / 'results.csv').open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        for name in HOLDOUT_LEVELS if args.holdout else LEVELS:
            print(f'{name} ...', flush=True)
            summaries.append(run_level(name, pairs, args.workers, output, writer))
            file.flush()
    print_table(summaries)
    return int(any(counts[mode]['error'] for _, _, counts, _, _ in summaries for mode in MODES))


if __name__ == '__main__':
    raise SystemExit(main())
