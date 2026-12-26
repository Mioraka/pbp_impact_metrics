"""Small per-pass counters shared by the daily process and its subprocesses."""
from collections import Counter
import os
from pathlib import Path
from time import monotonic


def count(event):
    path = os.getenv('DAILY_EVENT_LOG')
    if path:
        with open(path, 'a') as stream:
            stream.write(event + '\n')


def summary(path, durations, states, started):
    counts = Counter(path.read_text().splitlines())
    lines = [f'### Daily refresh pass ({monotonic()-started:.1f}s wall time)',
             '', '| Step | Status | Seconds |', '|---|---|---:|']
    for name, seconds in sorted(durations.items()):
        lines.append(f"| {name} | {states[name]['status']} | {seconds:.1f} |")
    lines.extend(['', 'Concurrent times overlap. Reused and blocked steps are omitted.', ''])
    for event in sorted(counts):
        lines.append(f'- {event} = {counts[event]}')
    report = '\n'.join(lines) + '\n'
    print(report, flush=True)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with Path(os.environ['GITHUB_STEP_SUMMARY']).open('a') as stream:
            stream.write(report)
