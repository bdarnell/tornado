# wrap selected functions with wall-clock accumulators, run some
# tests, and print where the time went.
import collections
import functools
import socket
import sys
import threading
import time

TOTALS = collections.defaultdict(float)
COUNTS = collections.Counter()
MAXES = collections.defaultdict(float)


def wrap(owner, name, label=None):
    label = label or f"{getattr(owner, '__name__', owner)}.{name}"
    orig = getattr(owner, name)

    @functools.wraps(orig)
    def wrapper(*args, **kwargs):
        if threading.current_thread() is not threading.main_thread():
            return orig(*args, **kwargs)
        start = time.perf_counter()
        try:
            return orig(*args, **kwargs)
        finally:
            d = time.perf_counter() - start
            TOTALS[label] += d
            COUNTS[label] += 1
            MAXES[label] = max(MAXES[label], d)

    setattr(owner, name, wrapper)


def install():
    from tornado.platform import asyncio as ta
    from tornado import ioloop

    wrap(ta.BaseAsyncIOLoop, "close")
    wrap(ta.BaseAsyncIOLoop, "remove_handler")
    wrap(ioloop.IOLoop, "close_fd")
    wrap(ta.AddThreadSelectorEventLoop, "close")
    wrap(ta.SelectorThread, "close")
    wrap(ta.SelectorThread, "_wake_selector")
    wrap(ta.SelectorThread, "__init__", "SelectorThread.__init__")
    wrap(ta.BaseAsyncIOLoop, "initialize")
    wrap(threading.Thread, "join")
    wrap(threading.Thread, "start")
    wrap(socket.socket, "close")
    wrap(socket.socket, "send")
    wrap(socket, "socketpair")
    if sys.platform == "win32":
        from asyncio import windows_events, proactor_events

        wrap(proactor_events.BaseProactorEventLoop, "close", "ProactorLoop.close")
        wrap(proactor_events.BaseProactorEventLoop, "_close_self_pipe")
        wrap(windows_events.IocpProactor, "close", "IocpProactor.close")
        wrap(windows_events.IocpProactor, "_poll", "IocpProactor._poll")
        wrap(windows_events.ProactorEventLoop, "run_forever", "Proactor.run_forever")
    import asyncio.base_events as be

    wrap(be.BaseEventLoop, "shutdown_default_executor")
    wrap(be.BaseEventLoop, "shutdown_asyncgens")


def report():
    print(f"{'label':45s} {'total':>9s} {'count':>7s} {'avg ms':>8s} {'max ms':>8s}")
    for label, total in sorted(TOTALS.items(), key=lambda x: -x[1]):
        n = COUNTS[label]
        print(
            f"{label:45s} {total:9.3f} {n:7d} {total / n * 1000:8.3f} {MAXES[label] * 1000:8.2f}"
        )


if __name__ == "__main__":
    install()
    if "--tbp" in sys.argv:
        sys.argv.remove("--tbp")
        import ctypes

        ctypes.windll.winmm.timeBeginPeriod(1)
    from tornado.test import runtests

    argv = sys.argv[1:] or ["tornado.test.runtests.all"]
    sys.argv = [sys.argv[0]] + argv
    start = time.perf_counter()
    try:
        runtests.main()
    except SystemExit:
        pass
    print(f"wall {time.perf_counter() - start:.2f}")
    report()
