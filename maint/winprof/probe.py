# probe windows-specific latencies.
import asyncio
import ctypes
import socket
import struct
import sys
import time


def refusing_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def try_connect(setup, label):
    port = refusing_port()
    s = socket.socket()
    try:
        setup(s)
    except Exception as e:
        print(f"{label:40s} setup failed: {e!r}")
        s.close()
        return
    start = time.perf_counter()
    try:
        s.connect(("127.0.0.1", port))
        r = "connected?!"
    except OSError as e:
        r = repr(e)
    print(f"{label:40s} {time.perf_counter() - start:8.4f}s {r}")
    s.close()


def nothing(s):
    pass


def maxrtms(ms):
    def f(s):
        s.setsockopt(socket.IPPROTO_TCP, 8, ms)  # TCP_MAXRTMS

    return f


def maxrt(sec):
    def f(s):
        s.setsockopt(socket.IPPROTO_TCP, 5, sec)  # TCP_MAXRT

    return f


SIO_TCP_INITIAL_RTO = 0x98000011


def initial_rto(rto, maxsyn):
    def f(s):
        ws2 = ctypes.windll.ws2_32
        # TCP_INITIAL_RTO_PARAMETERS { USHORT Rtt; UCHAR MaxSynRetransmissions; }
        buf = ctypes.create_string_buffer(struct.pack("<HB", rto, maxsyn), 4)
        ret = ctypes.c_ulong(0)
        rc = ws2.WSAIoctl(
            ctypes.c_size_t(s.fileno()),
            ctypes.c_ulong(SIO_TCP_INITIAL_RTO),
            buf,
            ctypes.c_ulong(4),
            None,
            ctypes.c_ulong(0),
            ctypes.byref(ret),
            None,
            None,
        )
        if rc != 0:
            raise OSError(ws2.WSAGetLastError(), "WSAIoctl")

    return f


def probe_connect():
    try_connect(nothing, "default")
    try_connect(nothing, "default (again)")
    if sys.platform == "win32":
        try_connect(maxrtms(1), "TCP_MAXRTMS=1")
        try_connect(maxrtms(100), "TCP_MAXRTMS=100")
        try_connect(maxrt(0), "TCP_MAXRT=0")
        try_connect(maxrt(1), "TCP_MAXRT=1")
        # TCP_INITIAL_RTO_UNSPECIFIED_RTT = 0xffff,
        # TCP_INITIAL_RTO_NO_SYN_RETRANSMISSIONS = 0xfe
        try_connect(initial_rto(0xFFFF, 0xFE), "INITIAL_RTO no syn retrans")
        try_connect(initial_rto(0xFFFF, 0), "INITIAL_RTO maxsyn=0")
    # nonblocking connect with select, as tornado does
    port = refusing_port()
    s = socket.socket()
    s.setblocking(False)
    start = time.perf_counter()
    try:
        s.connect(("127.0.0.1", port))
    except BlockingIOError:
        pass
    import select

    select.select([], [s], [s], 10)
    print(
        f"{'nonblocking default':40s} {time.perf_counter() - start:8.4f}s "
        f"err={s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)}"
    )
    s.close()


async def sleeps(d, n=50):
    start = time.perf_counter()
    for _ in range(n):
        await asyncio.sleep(d)
    return (time.perf_counter() - start) / n


def probe_timers():
    for name, factory in [
        ("default", asyncio.new_event_loop),
        ("selector", asyncio.SelectorEventLoop),
    ]:
        for d in (0.0005, 0.001, 0.005, 0.01, 0.02):
            loop = factory()
            r = loop.run_until_complete(sleeps(d))
            loop.close()
            print(f"timer {name:9s} sleep({d}) -> {r * 1000:7.2f}ms")
    print("time.get_clock_info(monotonic):", time.get_clock_info("monotonic"))
    start = time.perf_counter()
    for _ in range(20):
        time.sleep(0.001)
    print(f"time.sleep(0.001) -> {(time.perf_counter() - start) / 20 * 1000:.2f}ms")
    import select

    a, b = socket.socketpair()
    start = time.perf_counter()
    for _ in range(20):
        select.select([a], [], [], 0.001)
    print(f"select(0.001) -> {(time.perf_counter() - start) / 20 * 1000:.2f}ms")
    if sys.platform == "win32":
        ctypes.windll.winmm.timeBeginPeriod(1)
        for name, factory in [
            ("default+tbp", asyncio.new_event_loop),
            ("selector+tbp", asyncio.SelectorEventLoop),
        ]:
            for d in (0.001, 0.01):
                loop = factory()
                r = loop.run_until_complete(sleeps(d))
                loop.close()
                print(f"timer {name:13s} sleep({d}) -> {r * 1000:7.2f}ms")
        ctypes.windll.winmm.timeEndPeriod(1)


def probe_socketpair():
    start = time.perf_counter()
    for _ in range(100):
        a, b = socket.socketpair()
        a.close()
        b.close()
    print(f"socketpair: {(time.perf_counter() - start) * 10:.3f}ms")
    start = time.perf_counter()
    for _ in range(100):
        loop = asyncio.new_event_loop()
        loop.close()
    print(f"new_event_loop+close: {(time.perf_counter() - start) * 10:.3f}ms")
    from tornado.ioloop import IOLoop

    start = time.perf_counter()
    for _ in range(100):
        io = IOLoop(make_current=False)
        io.run_sync(lambda: asyncio.sleep(0))
        io.close()
    print(f"IOLoop create+run_sync+close: {(time.perf_counter() - start) * 10:.3f}ms")


probe_connect()
probe_timers()
probe_socketpair()
