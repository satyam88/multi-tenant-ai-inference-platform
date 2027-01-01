# load_client.py - many users ask the tenant's own app at the same time; report how fast the answers start
# Usage: python load_client.py <users> <seconds>      e.g. python load_client.py 2 12
import json, sys, time, urllib.error, urllib.request, uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

users, seconds = int(sys.argv[1]), int(sys.argv[2])
stop_at = time.time() + seconds
codes, waits = Counter(), []

def user(_):
    while time.time() < stop_at:
        try:
            with urllib.request.urlopen(f"http://localhost:8000/ask?load=1&q=Ticket+{uuid.uuid4().hex}", timeout=120) as r:
                waits.append(json.load(r)["first_token_s"])
                codes[200] += 1
        except urllib.error.HTTPError as e:          # 429 = over the tenant's limit
            codes[e.code] += 1
            time.sleep(0.5)

with ThreadPoolExecutor(users) as pool:
    list(pool.map(user, range(users)))
t = sorted(w for w in waits if w)
print("answered (200):", codes[200], "| blocked (429):", codes[429], "| other:", sum(codes.values()) - codes[200] - codes[429])
if t:
    print(f"time to first token: typical {t[len(t) // 2]:.2f} s, worst {t[-1]:.2f} s")
