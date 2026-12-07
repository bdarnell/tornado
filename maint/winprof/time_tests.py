# run the tornado test suite recording per-test wall time,
# optionally under cProfile. Usage:
#   python maint/winprof/time_tests.py [--selector] [--profile] [tornado.test args...]
import asyncio
import cProfile
import os
import pstats
import sys
import time
import unittest

durations = []
_orig_start = unittest.TextTestResult.startTest
_orig_stop = unittest.TextTestResult.stopTest


def startTest(self, test):
    test._winprof_start = time.perf_counter()
    _orig_start(self, test)


def stopTest(self, test):
    _orig_stop(self, test)
    durations.append((time.perf_counter() - test._winprof_start, test.id()))


unittest.TextTestResult.startTest = startTest
unittest.TextTestResult.stopTest = stopTest


def report():
    durations.sort(reverse=True)
    total = sum(d for d, _ in durations)
    print(f"\n=== {len(durations)} tests, {total:.2f}s in tests ===", flush=True)
    by_module = {}
    for d, name in durations:
        mod = name.rsplit(".", 2)[0]
        by_module[mod] = by_module.get(mod, 0) + d
    print("--- by class ---")
    for mod, d in sorted(by_module.items(), key=lambda x: -x[1])[:40]:
        print(f"{d:8.3f} {mod}")
    print("--- slowest tests ---")
    for d, name in durations[:80]:
        print(f"{d:8.3f} {name}")
    out = os.environ.get("WINPROF_OUT")
    if out:
        with open(out, "w") as f:
            for d, name in durations:
                f.write(f"{d:.4f} {name}\n")


def main():
    argv = sys.argv[1:]
    profile = "--profile" in argv
    if profile:
        argv.remove("--profile")
    if "--selector" in argv:
        argv.remove("--selector")
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    if not any(not a.startswith("-") for a in argv):
        argv.append("tornado.test.runtests.all")
    if "--thread" in argv:
        argv.remove("--thread")
        from tornado.platform import asyncio as tasyncio

        orig = tasyncio.BaseAsyncIOLoop.initialize

        def initialize(self, asyncio_loop, **kwargs):
            orig(self, asyncio_loop, **kwargs)
            self.selector_loop = tasyncio.AddThreadSelectorEventLoop(asyncio_loop)

        tasyncio.BaseAsyncIOLoop.initialize = initialize
    sys.argv = [sys.argv[0]] + argv
    from tornado.test import runtests

    prof = cProfile.Profile() if profile else None
    start = time.perf_counter()
    code = 0
    try:
        if prof:
            prof.enable()
        runtests.main()
    except SystemExit as e:
        code = e.code
    finally:
        if prof:
            prof.disable()
        print(f"\nwall {time.perf_counter() - start:.2f}s exit {code}", flush=True)
        report()
        if prof:
            st = pstats.Stats(prof, stream=sys.stdout)
            st.dump_stats(os.environ.get("WINPROF_PROF", "tests.prof"))
            print("--- tottime ---")
            st.sort_stats("tottime").print_stats(50)
            print("--- cumulative ---")
            st.sort_stats("cumulative").print_stats(60)
    sys.exit(code)


if __name__ == "__main__":
    main()
