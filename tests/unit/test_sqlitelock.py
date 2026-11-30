from __future__ import annotations

import collections.abc
import multiprocessing
import os
import pathlib
import queue
import threading
import time

import pytest

os.environ["TUM_ESM_UTILS_EXPLICIT_IMPORTS"] = "1"
import tum_esm_utils.files
import tum_esm_utils.sqlitelock

lock_multiplier = 4
res_queue_th: queue.Queue[int] = queue.Queue()
lockfile_path = tum_esm_utils.files.rel_to_abs_path("./pytest_sqlitelock_test.lock")


def count_queue_items(q: queue.Queue[int]) -> int:
    c = 0
    while True:
        try:
            q.get_nowait()
            c += 1
        except queue.Empty:
            return c


def f(delay: int = 0, q: queue.Queue[int] | None = None) -> int:
    """this funtion will sleep for the amount passed as `delay`, put
    1 into the passed queue (optional) and return 1. It will raise a
    timeout exception when the filelock-aquiring takes longer than
    one second."""

    lock = tum_esm_utils.sqlitelock.SQLiteLock(
        filepath=lockfile_path, timeout=1.5 * lock_multiplier
    )

    try:
        with lock:
            time.sleep(delay)
            if q is not None:
                q.put(1)
        return 1
    except TimeoutError:
        return 0


@pytest.mark.order(4)
@pytest.mark.quick
def test_sqlitelock_without_concurrency() -> None:
    assert f() == 1
    # calling again to make sure that lock opens again
    assert f() == 1


@pytest.mark.order(4)
@pytest.mark.multithreaded
def test_sqlitelock_with_threading() -> None:
    lock = tum_esm_utils.sqlitelock.SQLiteLock(filepath=lockfile_path, timeout=1)
    assert not lock.is_locked(), "Lock should not be locked"

    t1 = threading.Thread(target=f, kwargs={"delay": 1 * lock_multiplier, "q": res_queue_th})
    t2 = threading.Thread(target=f, kwargs={"delay": 1 * lock_multiplier, "q": res_queue_th})
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert count_queue_items(res_queue_th) == 2

    assert not lock.is_locked(), "Lock should not be locked"

    t3 = threading.Thread(target=f, kwargs={"delay": 2 * lock_multiplier, "q": res_queue_th})
    t4 = threading.Thread(target=f, kwargs={"delay": 2 * lock_multiplier, "q": res_queue_th})
    t3.start()
    t4.start()
    t3.join()
    t4.join()
    assert count_queue_items(res_queue_th) == 1

    assert not lock.is_locked(), "Lock should not be locked"


def _assert_lock_times_out(filepath: str) -> None:
    lock = tum_esm_utils.sqlitelock.SQLiteLock(filepath=filepath, timeout=0.2)
    with pytest.raises(TimeoutError):
        lock.acquire()


def _assert_lock_can_be_acquired(filepath: str) -> None:
    lock = tum_esm_utils.sqlitelock.SQLiteLock(filepath=filepath, timeout=0.2)
    with lock:
        assert lock.is_locked()


def _run_in_child(check: collections.abc.Callable[[str], None], filepath: str) -> None:
    worker = multiprocessing.get_context("spawn").Process(target=check, args=(filepath,))
    worker.start()
    worker.join(timeout=30)
    if worker.is_alive():
        worker.kill()
        worker.join()
        pytest.fail(f"{check.__name__} did not finish within 30 seconds")
    assert worker.exitcode == 0, f"{check.__name__} exited with code {worker.exitcode}"


@pytest.mark.order(4)
@pytest.mark.multithreaded
def test_filelock_with_multiprocessing(tmp_path: pathlib.Path) -> None:
    filepath = str(tmp_path / "sqlitelock.lock")
    lock = tum_esm_utils.sqlitelock.SQLiteLock(filepath=filepath)

    with lock:
        _run_in_child(_assert_lock_times_out, filepath)

    _run_in_child(_assert_lock_can_be_acquired, filepath)
    assert not lock.is_locked(), "Lock should not be locked"
