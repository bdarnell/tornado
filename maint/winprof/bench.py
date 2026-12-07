# wall-clock microbenchmarks of tornado hot paths.
# Usage: PYTHONPATH=. python maint/winprof/bench.py [--selector] [--profile NAME]
import argparse
import asyncio
import cProfile
import pstats
import time

from tornado.httpclient import AsyncHTTPClient
from tornado.httpserver import HTTPServer
from tornado.ioloop import IOLoop
from tornado.netutil import bind_sockets
from tornado.tcpclient import TCPClient
from tornado.tcpserver import TCPServer
from tornado.web import Application, RequestHandler


class Hello(RequestHandler):
    def get(self):
        self.write("hello")


async def http_requests(n):
    sock = bind_sockets(0, "127.0.0.1")
    port = sock[0].getsockname()[1]
    server = HTTPServer(Application([("/", Hello)]))
    server.add_sockets(sock)
    client = AsyncHTTPClient(force_instance=True)
    url = f"http://127.0.0.1:{port}/"
    await client.fetch(url)
    start = time.perf_counter()
    for _ in range(n):
        await client.fetch(url)
    elapsed = time.perf_counter() - start
    client.close()
    server.stop()
    await server.close_all_connections()
    return elapsed


class Echo(TCPServer):
    async def handle_stream(self, stream, address):
        try:
            while True:
                data = await stream.read_bytes(64, partial=True)
                await stream.write(data)
        except Exception:
            pass


async def stream_pingpong(n):
    sock = bind_sockets(0, "127.0.0.1")
    port = sock[0].getsockname()[1]
    server = Echo()
    server.add_sockets(sock)
    stream = await TCPClient().connect("127.0.0.1", port)
    stream.set_nodelay(True)
    start = time.perf_counter()
    for _ in range(n):
        await stream.write(b"x" * 10)
        await stream.read_bytes(10)
    elapsed = time.perf_counter() - start
    stream.close()
    server.stop()
    return elapsed


async def stream_bulk(n):
    # Transfer n MB one way in 64KB writes.
    sock = bind_sockets(0, "127.0.0.1")
    port = sock[0].getsockname()[1]
    total = n * 1024 * 1024
    done = asyncio.get_running_loop().create_future()

    class Sink(TCPServer):
        async def handle_stream(self, stream, address):
            got = 0
            while got < total:
                got += len(await stream.read_bytes(1 << 20, partial=True))
            done.set_result(None)

    server = Sink()
    server.add_sockets(sock)
    stream = await TCPClient().connect("127.0.0.1", port)
    chunk = b"x" * 65536
    start = time.perf_counter()
    for _ in range(total // len(chunk)):
        await stream.write(chunk)
    await done
    elapsed = time.perf_counter() - start
    stream.close()
    server.stop()
    return elapsed


async def callbacks(n):
    loop = IOLoop.current()
    fut = asyncio.get_running_loop().create_future()
    count = 0

    def cb():
        nonlocal count
        count += 1
        if count == n:
            fut.set_result(None)
        else:
            loop.add_callback(cb)

    start = time.perf_counter()
    loop.add_callback(cb)
    await fut
    return time.perf_counter() - start


async def connects(n):
    sock = bind_sockets(0, "127.0.0.1")
    port = sock[0].getsockname()[1]

    class Nop(TCPServer):
        async def handle_stream(self, stream, address):
            stream.close()

    server = Nop()
    server.add_sockets(sock)
    client = TCPClient()
    start = time.perf_counter()
    for _ in range(n):
        s = await client.connect("127.0.0.1", port)
        s.close()
    elapsed = time.perf_counter() - start
    server.stop()
    return elapsed


async def sleeps(n):
    start = time.perf_counter()
    for _ in range(n):
        await asyncio.sleep(0.001)
    return time.perf_counter() - start


BENCHES = {
    "http_requests": (http_requests, 300, "req"),
    "stream_pingpong": (stream_pingpong, 2000, "rtt"),
    "stream_bulk_mb": (stream_bulk, 50, "MB"),
    "callbacks": (callbacks, 50000, "cb"),
    "connects": (connects, 300, "conn"),
    "sleep_1ms": (sleeps, 100, "sleep"),
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--selector", action="store_true")
    p.add_argument("--profile", default=None)
    p.add_argument("--thread", action="store_true", help="force SelectorThread")
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--only", action="append")
    args = p.parse_args()
    if args.selector:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    if args.thread:
        from tornado.platform import asyncio as tasyncio

        orig = tasyncio.BaseAsyncIOLoop.initialize

        def initialize(self, asyncio_loop, **kwargs):
            orig(self, asyncio_loop, **kwargs)
            self.selector_loop = tasyncio.AddThreadSelectorEventLoop(asyncio_loop)

        tasyncio.BaseAsyncIOLoop.initialize = initialize
    names = args.only or list(BENCHES)
    for name in names:
        func, n, unit = BENCHES[name]
        best = float("inf")
        prof = None
        for i in range(args.reps):
            if args.profile and i == 0:
                prof = cProfile.Profile()
                prof.enable()
            t = asyncio.run(func(n))
            if prof:
                prof.disable()
                if i == 0:
                    pass
            best = min(best, t)
        print(f"{name:20s} {best / n * 1e6:10.1f} us/{unit}", flush=True)
        if prof:
            print(f"--- profile {name} (first rep) ---")
            st = pstats.Stats(prof)
            st.sort_stats("tottime").print_stats(25)
            prof = None


if __name__ == "__main__":
    main()
