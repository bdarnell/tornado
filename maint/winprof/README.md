# winprof

Ad-hoc profiling tools written to track down slow tests and connection
latencies on Windows. They are not run by CI.

- `bench.py`: wall-clock microbenchmarks of hot paths (HTTP requests,
  IOStream, TCPClient). `--selector` uses the selector event loop instead of
  the default; `--profile NAME` runs one benchmark under cProfile.
- `time_tests.py`: runs the test suite and reports the slowest tests.
  `--selector` and `--profile` as above; other arguments go to
  `tornado.test`.
- `close_timing.py`: wraps selected socket/IOStream functions with timers,
  runs some tests, and prints where the time went. `--tbp` calls
  `timeBeginPeriod(1)` first (Windows only).
- `probe.py`: probes Windows-specific latencies such as connecting to a
  refused port.
- `winprof.yml`: a GitHub Actions workflow that runs the above on Windows and
  Linux. To use it, copy it to `.github/workflows/` on a scratch branch named
  `winprof` (or change the branch filter) and push to a fork.

Run from the repository root with `PYTHONPATH=.`, for example
`PYTHONPATH=. python maint/winprof/bench.py`.
