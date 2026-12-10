#!/usr/bin/env python3
"""Live memory monitor for the docker-compose stack.

Samples each container's cgroup memory ~10x per second (fast enough to catch
the short spike of a single generation, which `docker stats` can miss), shows
it live, and prints per-container peaks when you press Ctrl+C.

    python3 backend/scripts/memwatch.py                # default NST containers
    python3 backend/scripts/memwatch.py --csv mem.csv  # also save a timeline
    python3 backend/scripts/memwatch.py nst_worker     # specific containers

"used" = process memory (cgroup anon): what actually needs RAM.
"total" also includes the reclaimable file cache (model file, images),
which the kernel can drop under pressure.

Standard library only; runs on the host. Needs Linux containers with cgroup v2
(Docker Desktop and modern Linux hosts).
"""
import argparse
import subprocess
import sys
import threading
import time

DEFAULT_CONTAINERS = ["nst_web", "nst_worker", "nst_redis", "nst_db"]
SAMPLER = (
    'while :; do '
    'echo "$(cat /sys/fs/cgroup/memory.current) $(grep "^anon " /sys/fs/cgroup/memory.stat | cut -d" " -f2)"; '
    'sleep 0.1; done'
)
MB = 1024 * 1024


class Watcher:
    def __init__(self, name):
        self.name = name
        self.used = self.total = 0
        self.peak_used = self.peak_total = 0
        self.baseline_used = None
        self.alive = True
        self.proc = subprocess.Popen(
            ["docker", "exec", name, "sh", "-c", SAMPLER],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            try:
                total, used = (int(x) for x in line.split())
            except ValueError:
                continue
            self.total, self.used = total, used
            if self.baseline_used is None:
                self.baseline_used = used
            self.peak_used = max(self.peak_used, used)
            self.peak_total = max(self.peak_total, total)
        self.alive = False

    def stop(self):
        self.proc.terminate()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("containers", nargs="*", default=DEFAULT_CONTAINERS)
    parser.add_argument("--csv", help="write a timeline (seconds, per-container used MB) to this file")
    parser.add_argument("--interval", type=float, default=0.25, help="display/CSV interval in seconds")
    args = parser.parse_args()

    watchers = [Watcher(c) for c in args.containers]
    time.sleep(1)
    dead = [w.name for w in watchers if not w.alive or w.baseline_used is None]
    if dead:
        sys.exit(f"Could not read memory from: {', '.join(dead)} (is the stack running? `docker compose ps`)")

    csv = open(args.csv, "w") if args.csv else None
    if csv:
        csv.write("seconds," + ",".join(f"{w.name}_used_mb" for w in watchers) + ",sum_used_mb\n")

    print("Watching memory. Generate some images, then press Ctrl+C for the summary.\n")
    start = time.time()
    peak_sum = 0
    try:
        while True:
            used_sum = sum(w.used for w in watchers)
            peak_sum = max(peak_sum, used_sum)
            line = "  ".join(f"{w.name.replace('nst_', '')} {w.used / MB:5.0f}" for w in watchers)
            sys.stdout.write(f"\r{line}  | sum {used_sum / MB:5.0f} MB (peak {peak_sum / MB:5.0f}) ")
            sys.stdout.flush()
            if csv:
                csv.write(f"{time.time() - start:.2f}," + ",".join(f"{w.used / MB:.1f}" for w in watchers) + f",{used_sum / MB:.1f}\n")
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        for w in watchers:
            w.stop()
        if csv:
            csv.close()

    print(f"\n\n{'container':<12}{'at start':>10}{'peak used':>11}{'spike':>8}{'peak incl. cache':>18}")
    for w in watchers:
        print(f"{w.name:<12}{w.baseline_used / MB:>8.0f}MB{w.peak_used / MB:>9.0f}MB"
              f"{(w.peak_used - w.baseline_used) / MB:>+6.0f}MB{w.peak_total / MB:>16.0f}MB")
    print(f"\nPeak of the whole stack at one moment (used): {peak_sum / MB:.0f} MB"
          f"   (watched {time.time() - start:.0f}s)")
    if args.csv:
        print(f"Timeline saved to {args.csv}")


if __name__ == "__main__":
    main()
