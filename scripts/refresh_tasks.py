"""Parallel sources with a single publisher. Only validated outputs enter each commit."""

import os
import subprocess
import tempfile
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path


def execute(tasks, finished, completed=(), heartbeat=30):
    pending = dict(tasks)
    active, failed, done = {}, set(), set(completed)
    for key in done:
        pending.pop(key, None)
    if done:
        print("[resume] already published", sorted(done), flush=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        while pending or active:
            before = len(pending)
            for key, (deps, action, paths) in list(pending.items()):
                if not deps <= done:
                    continue
                del pending[key]
                optional = {
                    "league_volume": {"game_logs"},
                    "award_careers": {"league_volume"},
                }
                if (deps & failed) - optional.get(key, set()):
                    failed.add(key)
                    done.add(key)
                    finished(
                        key,
                        paths,
                        None,
                        "blocked by " + ", ".join(sorted(deps & failed)),
                        0,
                    )
                    continue
                print(f"[start] {key}", flush=True)
                active[pool.submit(action)] = (key, paths, time.monotonic())
            if not active:
                if pending and len(pending) == before:
                    raise ValueError(f"Unresolved dependencies: {pending.keys()}")
                continue
            ready, _ = wait(active, timeout=heartbeat, return_when=FIRST_COMPLETED)
            if not ready:
                print(
                    "[running]",
                    ", ".join(
                        f"{k} {time.monotonic()-start:.0f}s"
                        for k, _, start in active.values()
                    ),
                    "waiting:",
                    list(pending),
                    flush=True,
                )
            for future in ready:
                key, paths, start = active.pop(future)
                error, result = None, None
                try:
                    result = future.result()
                except (Exception, SystemExit) as exc:
                    traceback.print_exc()
                    failed.add(key)
                    error = f"{type(exc).__name__}: {exc}"
                elapsed = round(time.monotonic() - start, 1)
                print(f'[finish] {key} {elapsed}s {error or "validated"}', flush=True)
                finished(key, paths, result, error, elapsed)
                done.add(key)
    return failed


def git(*args, env=None, data=None):
    return subprocess.check_output(["git", *map(str, args)], env=env, input=data)


class Publisher:
    def __init__(self):
        self.marker = (
            Path(git("rev-parse", "--git-dir").decode().strip()) / "daily-published"
        )
        self.base = (
            self.marker.read_text()
            if self.marker.exists()
            else git("rev-parse", "HEAD").decode().strip()
        )

    def save(self, name, paths):
        paths = [str(Path(p).resolve().relative_to(Path.cwd())) for p in paths]
        git("add", "-f", "--", *paths)
        if os.getenv("PUBLISH_DAILY") != "1":
            return
        # Build a tree on the latest main without touching concurrent workers' files.
        entries = git("ls-files", "--stage", "-z", "--", *paths)
        for delay in (0, 2, 5, 15):
            time.sleep(delay)
            try:
                git("fetch", "--quiet", "origin", "main")
                parent = git("rev-parse", "FETCH_HEAD").decode().strip()
                if git("diff", "--name-only", self.base, parent, "--", *paths):
                    raise RuntimeError(
                        f"Concurrent change to {name} outputs, refusing overwrite"
                    )
                with tempfile.TemporaryDirectory() as tmp:
                    env = dict(os.environ, GIT_INDEX_FILE=tmp + "/index")
                    git("read-tree", parent, env=env)
                    git("update-index", "-z", "--index-info", env=env, data=entries)
                    tree = git("write-tree", env=env).decode().strip()
                sha = (
                    git(
                        "commit-tree",
                        tree,
                        "-p",
                        parent,
                        "-m",
                        f"Daily refresh: {name} [skip ci]",
                    )
                    .decode()
                    .strip()
                )
                git("push", "origin", sha + ":refs/heads/main")
                self.base = sha
                self.marker.write_text(sha)
                print(f"[published] {name} {sha}", flush=True)
                return
            except subprocess.CalledProcessError:
                if delay == 15:
                    raise
                print(f"[retry publication] {name}", flush=True)
