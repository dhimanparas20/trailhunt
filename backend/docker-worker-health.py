"""Container healthcheck of the background worker.

Healthy while jobs really run: the five-minute job stores a heartbeat in
Valkey (core/uptime.py), and a stuck worker stops storing it. A container
younger than the allowed gap only has to reach Valkey, so a fresh one is
healthy at once even when the worker before it had been down for a while.
"""

import os
import sys
import time

import redis

LATE_S = 15 * 60

store = redis.from_url(os.environ["REDIS_URL"], socket_timeout=3, socket_connect_timeout=3)
beat = store.get("uptime:worker-beat")

with open("/proc/1/stat") as stat, open("/proc/uptime") as uptime:
    started = int(stat.read().rsplit(")", 1)[1].split()[19]) / os.sysconf("SC_CLK_TCK")
    age = float(uptime.read().split()[0]) - started

if age > LATE_S and (beat is None or time.time() - int(beat) > LATE_S):
    sys.exit("no heartbeat from the worker")
