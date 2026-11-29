"""Cálculos del motor de transferencias con un reloj simulado."""
import threading

import pytest

from core import transfer as tr


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_speed_eta_and_phases():
    clk = Clock()
    snaps = []
    m = tr.TransferMonitor("a.bin", "BOSGAME", "src", "dst", 10_000_000, emit=snaps.append, clock=clk, min_interval_s=0)
    clk.t += 0.3
    m.phase(tr.TRANSFERRING)
    assert m.snapshot().eta_s is None            # sin datos: "calculando…"
    assert m.snapshot().eta_text() == "calculando…"
    for i in range(1, 5):                        # 1 MB cada 0,5 s → 2 MB/s
        clk.t += 0.5
        m(i * 1_000_000, 10_000_000)
    s = m.snapshot()
    assert s.percent == 40.0
    assert s.speed_now == pytest.approx(2_000_000)
    assert s.speed_avg == pytest.approx(2_000_000)
    assert s.eta_s == pytest.approx(3.0)
    assert s.speed_text(s.speed_now) == "2.00 MB/s"
    m.phase(tr.VERIFYING)
    clk.t += 1.0
    m.phase(tr.COMPLETED)
    s = m.snapshot()
    assert s.phases[tr.CONNECTING] == pytest.approx(0.3)
    assert s.phases[tr.TRANSFERRING] == pytest.approx(2.0)
    assert s.phases[tr.VERIFYING] == pytest.approx(1.0)
    assert snaps and snaps[-1].state == tr.COMPLETED


def test_moving_window_tracks_slowdown():
    clk = Clock()
    m = tr.TransferMonitor("a", "h", "s", "d", 100_000_000, clock=clk, window_s=2.0)
    m.phase(tr.TRANSFERRING)
    done = 0
    for _ in range(10):                          # 10 MB/s durante 5 s
        clk.t += 0.5; done += 5_000_000; m(done, 100_000_000)
    for _ in range(10):                          # luego 1 MB/s
        clk.t += 0.5; done += 500_000; m(done, 100_000_000)
    s = m.snapshot()
    assert s.speed_now == pytest.approx(1_000_000, rel=0.05)
    assert s.speed_avg > s.speed_now


def test_empty_file_has_no_division_by_zero():
    clk = Clock()
    m = tr.TransferMonitor("vacio.txt", "h", "s", "d", 0, clock=clk)
    m.phase(tr.TRANSFERRING)
    m(0, 0)
    s = m.snapshot()
    assert s.percent == 0.0 and s.eta_s is None and s.speed_avg is None
    m.phase(tr.COMPLETED)
    assert m.snapshot().percent == 100.0


def test_cancel_raises_from_callback():
    cancel = threading.Event()
    m = tr.TransferMonitor("a", "h", "s", "d", 10, cancel=cancel)
    m(1, 10)
    cancel.set()
    with pytest.raises(tr.TransferCancelled):
        m(2, 10)


def test_format_seconds():
    assert tr.format_seconds(5) == "5 s"
    assert tr.format_seconds(125) == "2 min 05 s"
    assert tr.format_seconds(3725) == "1 h 02 min"
