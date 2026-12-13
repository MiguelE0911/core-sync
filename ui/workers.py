"""Ejecución en segundo plano: ninguna consulta remota bloquea el hilo de la UI.

Los resultados vuelven al hilo de la interfaz a través de `_Relay`, un QObject
creado en ese hilo. Así, los callbacks (incluidas las lambdas) se ejecutan
siempre en el hilo principal mediante una conexión en cola.
"""
from __future__ import annotations

import inspect
import time
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot


class BusyTracker(QObject):
    """Cuenta las tareas en segundo plano para la barra de carga global (solo se usa desde el hilo de la UI)."""

    changed = Signal()

    def __init__(self):
        super().__init__()
        self._jobs: dict[int, tuple[str, float]] = {}
        self._next = 0

    def start(self, label: str) -> int:
        self._next += 1
        self._jobs[self._next] = (label or "Trabajando…", time.monotonic())
        self.changed.emit()
        return self._next

    def finish(self, job: int | None) -> None:
        if job is not None and self._jobs.pop(job, None) is not None:
            self.changed.emit()

    @property
    def count(self) -> int:
        return len(self._jobs)

    def current(self) -> tuple[str, float] | None:
        """Etiqueta y segundos de la tarea más antigua en curso."""
        if not self._jobs:
            return None
        label, t0 = self._jobs[min(self._jobs)]
        return label, time.monotonic() - t0


busy = BusyTracker()


class WorkerSignals(QObject):
    done = Signal(object)
    failed = Signal(object)    # Exception
    progress = Signal(object)


class Worker(QRunnable):
    def __init__(self, fn: Callable[..., Any], *args, **kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = WorkerSignals()
        try:
            accepts_progress = "progress" in inspect.signature(fn).parameters
        except (TypeError, ValueError):
            accepts_progress = False
        if accepts_progress and "progress" not in kwargs:
            self.kwargs["progress"] = self.signals.progress.emit

    @Slot()
    def run(self) -> None:
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception as e:  # se informa a la UI, nunca se pierde en silencio
            e.__coresync_tb__ = traceback.format_exc()  # type: ignore[attr-defined]
            self.signals.failed.emit(e)
        else:
            self.signals.done.emit(result)


class _Relay(QObject):
    """Vive en el hilo de la UI; recibe las señales del worker en cola."""

    def __init__(self, worker: Worker, on_done, on_fail, on_progress, job: int | None = None):
        super().__init__()
        self.worker, self.on_done, self.on_fail, self.on_progress = worker, on_done, on_fail, on_progress
        self.job = job

    @Slot(object)
    def done(self, result: Any) -> None:
        _alive.discard(self)
        busy.finish(self.job)
        if self.on_done:
            self.on_done(result)

    @Slot(object)
    def failed(self, exc: Exception) -> None:
        _alive.discard(self)
        busy.finish(self.job)
        if self.on_fail:
            self.on_fail(exc)

    @Slot(object)
    def progress(self, value: Any) -> None:
        if self.on_progress:
            self.on_progress(value)


_alive: set[_Relay] = set()


def run_async(fn: Callable[..., Any], *args,
              on_done: Callable[[Any], None] | None = None,
              on_fail: Callable[[Exception], None] | None = None,
              on_progress: Callable[[Any], None] | None = None,
              label: str | None = None, track: bool = True,
              **kwargs) -> Worker:
    """Ejecuta fn en el pool. Si fn acepta `progress`, recibe un emisor de avance.

    `label` es el texto de la barra de carga global; con track=False la tarea no la muestra
    (p. ej. la medición automática de CPU)."""
    w = Worker(fn, *args, **kwargs)
    relay = _Relay(w, on_done, on_fail, on_progress, busy.start(label or "Trabajando…") if track else None)
    _alive.add(relay)
    w.signals.done.connect(relay.done)
    w.signals.failed.connect(relay.failed)
    w.signals.progress.connect(relay.progress)
    w.setAutoDelete(False)
    QThreadPool.globalInstance().start(w)
    return w
