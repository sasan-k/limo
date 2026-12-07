import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from limo.projects.repo import ProjectRepo
from limo.runner.service import RunnerService

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LoopConfig:
    tick_s: float
    host_poll_s: float
    on_start: bool = False  # the switch's state when the engine starts


class RunnerLoop:
    """Runner switch (REQ-46): while on, steps the board of every project each tick. Starts as configured
    (LIMO_RUNNER_ON_START, on by default);
    turning off stops new steps and lets the active run finish. While off, each tick still applies
    finished resolver runs (never starts one)."""

    def __init__(self, runner: RunnerService, projects: ProjectRepo, config: LoopConfig) -> None:
        self._runner = runner
        self._projects = projects
        self._config = config
        self._enabled = config.on_start
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._last_poll: dict[str, float] = {}
        self._thread: threading.Thread | None = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> bool:
        self._enabled = enabled
        if enabled:
            self._wake.set()
        return self._enabled

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="limo-runner", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _loop(self) -> None:
        while not self._stopping.is_set():
            self._wake.wait(self._config.tick_s)
            self._wake.clear()
            if self._stopping.is_set():
                return
            if self._enabled:
                self._tick()
            else:
                self._settle()

    def _tick(self) -> None:
        for project in self._projects.list_all():
            if not self._enabled or self._stopping.is_set():
                return
            self._advance(project.name)

    def _settle(self) -> None:
        for name in [p.name for p in self._projects.list_all()]:
            _guarded(partial(self._runner.settle, name), f"settle {name}")

    def _advance(self, project: str) -> None:
        if self._poll_due(project):
            _guarded(lambda: self._runner.poll(project), f"poll {project}")
        _guarded(lambda: self._runner.step(project), f"step {project}")

    def _poll_due(self, name: str) -> bool:
        now = time.monotonic()
        last = self._last_poll.get(name)
        if last is not None and now - last < self._config.host_poll_s:
            return False
        self._last_poll[name] = now
        return True


def _guarded(action: Callable[[], object], what: str) -> None:
    """Runner top-level guard: one project's failure must not stop the loop."""
    try:
        action()
    except Exception:
        log.exception("runner %s failed", what)
