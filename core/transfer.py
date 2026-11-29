"""Motor de medición de transferencias (acciones 18, 19 y 25).

`TransferMonitor` se pasa como callback de progreso a SFTP (paramiko llama
callback(bytes_transferidos, bytes_totales)). Calcula con mediciones reales:
porcentaje, velocidad actual (ventana móvil de ~2 s), velocidad media,
tiempo transcurrido y ETA. Mide por separado las fases de conexión,
transferencia y verificación. La cancelación es una bandera que el callback
revisa: si está activa lanza TransferCancelled, que interrumpe la copia.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

CONNECTING = "conectando"
TRANSFERRING = "transfiriendo"
VERIFYING = "verificando"
COMPLETED = "completado"
CANCELLED = "cancelado"
ERROR = "error"

MB = 1_000_000  # las velocidades se expresan en MB/s decimales (1 MB = 10^6 bytes)


class TransferCancelled(Exception):
    """El usuario canceló la transferencia."""


@dataclass
class TransferSnapshot:
    name: str
    host: str
    source: str
    destination: str
    total: int
    done: int
    state: str
    percent: float
    speed_now: float | None      # bytes/s en la ventana móvil
    speed_avg: float | None      # bytes/s desde el inicio de la fase de transferencia
    elapsed_s: float             # desde el inicio de la operación
    eta_s: float | None          # None → "calculando…"
    phases: dict[str, float] = field(default_factory=dict)  # duración de cada fase (s)

    def speed_text(self, value: float | None) -> str:
        return "calculando…" if value is None else f"{value / MB:.2f} MB/s"

    def eta_text(self) -> str:
        if self.state == COMPLETED:
            return "0 s"
        return "calculando…" if self.eta_s is None else format_seconds(self.eta_s)


class TransferMonitor:
    def __init__(self, name: str, host: str, source: str, destination: str, total: int,
                 emit: Callable[[TransferSnapshot], None] | None = None,
                 cancel: threading.Event | None = None, window_s: float = 2.0,
                 min_interval_s: float = 0.1, clock: Callable[[], float] = time.monotonic):
        self.name, self.host, self.source, self.destination = name, host, source, destination
        self.total = max(0, int(total))
        self.done = 0
        self.emit = emit
        self.cancel = cancel or threading.Event()
        self.window_s = window_s
        self.min_interval_s = min_interval_s
        self.clock = clock
        self.state = CONNECTING
        self._start = clock()
        self._phase_start = self._start
        self.phases: dict[str, float] = {}
        self._transfer_start: float | None = None
        self._samples: deque[tuple[float, int]] = deque()
        self._last_emit = 0.0

    # -- fases ---------------------------------------------------------------
    def phase(self, state: str) -> None:
        now = self.clock()
        if self.state in (CONNECTING, TRANSFERRING, VERIFYING):
            self.phases[self.state] = self.phases.get(self.state, 0.0) + (now - self._phase_start)
        self.state = state
        self._phase_start = now
        if state == TRANSFERRING:
            self._transfer_start = now
            self._samples.clear()
            self._samples.append((now, self.done))
        self._emit(force=True)

    # -- callback de progreso -----------------------------------------------------
    def __call__(self, done: int, total: int | None = None) -> None:
        if self.cancel.is_set():
            raise TransferCancelled("Transferencia cancelada por el usuario.")
        if total:
            self.total = int(total)
        self.done = int(done)
        now = self.clock()
        self._samples.append((now, self.done))
        while len(self._samples) > 2 and now - self._samples[0][0] > self.window_s:
            self._samples.popleft()
        self._emit()

    def check_cancel(self) -> None:
        if self.cancel.is_set():
            raise TransferCancelled("Transferencia cancelada por el usuario.")

    # -- cálculos ---------------------------------------------------------------
    def snapshot(self) -> TransferSnapshot:
        now = self.clock()
        percent = 100.0 if self.total == 0 and self.state in (VERIFYING, COMPLETED) else (
            0.0 if self.total == 0 else min(100.0, self.done * 100 / self.total))
        speed_now = speed_avg = eta = None
        if self._transfer_start is not None:
            t = now - self._transfer_start if self.state == TRANSFERRING else self.phases.get(TRANSFERRING, 0.0)
            if t > 0 and self.done > 0:
                speed_avg = self.done / t
            if len(self._samples) >= 2:
                (t0, b0), (t1, b1) = self._samples[0], self._samples[-1]
                if t1 > t0:
                    speed_now = (b1 - b0) / (t1 - t0)
            # ETA solo con una estimación válida: medio segundo de datos y velocidad > 0
            if self.state == TRANSFERRING and t >= 0.5 and speed_now and speed_now > 0:
                eta = max(0.0, (self.total - self.done) / speed_now)
        phases = dict(self.phases)
        if self.state in (CONNECTING, TRANSFERRING, VERIFYING):
            phases[self.state] = phases.get(self.state, 0.0) + (now - self._phase_start)
        return TransferSnapshot(self.name, self.host, self.source, self.destination, self.total, self.done,
                                self.state, round(percent, 1), speed_now, speed_avg, now - self._start, eta, phases)

    def _emit(self, force: bool = False) -> None:
        if not self.emit:
            return
        now = self.clock()
        if force or now - self._last_emit >= self.min_interval_s or self.done == self.total:
            self._last_emit = now
            self.emit(self.snapshot())


def format_seconds(s: float) -> str:
    s = int(round(s))
    if s < 60:
        return f"{s} s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m} min {s:02d} s"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min"
