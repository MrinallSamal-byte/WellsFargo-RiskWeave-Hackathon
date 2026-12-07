"""Lock-protected simulation runner handling step, run_until, play/pause, reset (PLAN.md §19)."""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from riskweave.db.repositories import ReferenceRepo, SimStateRepo
from riskweave.db.schema import clear_run_tables
from riskweave.db.session import transaction
from riskweave.errors import ConflictError
from riskweave.ingest.loader import ArrivalQueue, load_reference
from riskweave.models.common import ensure_utc
from riskweave.models.sim import SimState, TickSummary
from riskweave.sim.clock import SimClock

logger = logging.getLogger(__name__)


class SimRunner:
    """Coordinates simulation clock, lock, DB transactions, and async play loop."""

    def __init__(
        self,
        *,
        pipeline: Any,
        clock: SimClock,
        engine: Any,
        audit: Any,
        dataset_dir: str | Path,
        config_dir: str | Path,
        on_reset: Callable[[], None] | None = None,
        lock: threading.RLock | None = None,
    ) -> None:
        self.pipeline = pipeline
        self.clock = clock
        self.engine = engine
        self.audit = audit
        self.dataset_dir = Path(dataset_dir)
        self.config_dir = Path(config_dir)
        self.on_reset = on_reset
        self.lock = lock or threading.RLock()
        self.sim_repo = SimStateRepo(engine)
        self.ref_repo = ReferenceRepo(engine)
        self.seed = 42
        self.dataset_name = self.dataset_dir.name or "synthetic"
        self.tick_count = 0
        self.status = "IDLE"
        self._play_task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None

    def _save_state(self) -> None:
        assert self.clock.now is not None
        self.sim_repo.save(
            start=self.clock.start,
            end=self.clock.end,
            step=self.clock.step,
            now=self.clock.now,
            dataset=self.dataset_name,
            seed=self.seed,
            status=self.status,
        )

    def reset(self, *, seed: int = 42, dataset_dir: str | Path | None = None) -> SimState:
        """Stop playback if running, clear run tables, reload reference data, and reset clock."""
        if self._stop_event is not None:
            self._stop_event.set()
        if self._play_task is not None and not self._play_task.done():
            self._play_task.cancel()
        with self.lock:
            self.seed = seed
            if dataset_dir is not None:
                self.dataset_dir = Path(dataset_dir)
                self.dataset_name = self.dataset_dir.name or "synthetic"

            clear_run_tables(self.engine)
            entities = load_reference(self.dataset_dir)
            self.ref_repo.replace_all(entities, source_file=str(self.dataset_dir / "reference"))
            self.pipeline.queue = ArrivalQueue(self.dataset_dir, self.config_dir)
            self.clock.reset()
            self.tick_count = 0
            self.status = "IDLE"
            if self.on_reset is not None:
                self.on_reset()
            self._save_state()
            self.audit.append(
                "SIM_RESET",
                object_type="sim",
                object_id="sim",
                payload={"dataset": self.dataset_name, "seed": seed, "start": self.clock.start.isoformat()},
                sim_time=self.clock.now,
            )
            return self.state()

    def exclusively(self, write: Callable[[], Any]) -> Any:
        """Run a live write between ticks, under the replay lock and in one transaction (PLAN.md §19)."""
        with self.lock:
            with transaction(self.engine):
                return write()

    def step(self, n: int = 1) -> list[TickSummary]:
        """Advance n simulation ticks synchronously inside single-tick transactions."""
        if n < 1:
            return []
        summaries: list[TickSummary] = []
        with self.lock:
            for _ in range(n):
                nxt = self.clock.next_tick()
                if nxt is None:
                    raise ConflictError(
                        "Simulation has reached the end of timeline",
                        code="END_OF_TIMELINE",
                        details={"sim_end": self.clock.end.isoformat()},
                    )
                with transaction(self.engine):
                    summary = self.pipeline.run_tick(nxt)
                    self.clock.now = nxt
                    self.tick_count += 1
                    self._save_state()
                summaries.append(summary)
        return summaries

    def run_until(self, target: datetime) -> list[TickSummary]:
        """Step forward until clock.now >= target (or SIM_END reached)."""
        utc_target = ensure_utc(target)
        summaries: list[TickSummary] = []
        with self.lock:
            while True:
                assert self.clock.now is not None
                if self.clock.now >= utc_target or self.clock.now >= self.clock.end:
                    break
                nxt = self.clock.next_tick()
                if nxt is None:
                    break
                with transaction(self.engine):
                    summary = self.pipeline.run_tick(nxt)
                    self.clock.now = nxt
                    self.tick_count += 1
                    self._save_state()
                summaries.append(summary)
        return summaries

    async def play(self, seconds_per_tick: float = 1.0) -> SimState:
        """Start background playback stepping every seconds_per_tick until end or paused."""
        if self._play_task is not None and not self._play_task.done():
            return self.state()
        self._stop_event = asyncio.Event()
        self.status = "PLAYING"
        self._save_state()

        async def _loop() -> None:
            assert self._stop_event is not None
            try:
                while not self._stop_event.is_set():
                    try:
                        await asyncio.to_thread(self.step, 1)
                    except ConflictError:
                        break
                    try:
                        await asyncio.wait_for(self._stop_event.wait(), timeout=max(0.1, seconds_per_tick))
                    except asyncio.TimeoutError:
                        continue
            finally:
                self.status = "IDLE"
                self._save_state()

        self._play_task = asyncio.create_task(_loop())
        return self.state()

    async def pause(self) -> SimState:
        """Pause background playback cleanly."""
        if self._stop_event is not None:
            self._stop_event.set()
        if self._play_task is not None and not self._play_task.done():
            try:
                await asyncio.wait_for(self._play_task, timeout=2.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                self._play_task.cancel()
        self.status = "IDLE"
        self._save_state()
        return self.state()

    def state(self, *, warming_up: bool = False) -> SimState:
        assert self.clock.now is not None
        return SimState(
            start=self.clock.start,
            end=self.clock.end,
            step=self.clock.step,
            now=self.clock.now,
            dataset=self.dataset_name,
            seed=self.seed,
            status="WARMING_UP" if warming_up else self.status,
            warming_up=warming_up,
            tick_count=self.tick_count,
        )
