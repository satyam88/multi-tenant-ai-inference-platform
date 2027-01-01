# app.py - a small web app: GET /ask?q=... sends the question to the AI gateway with the tenant's key
# It also counts its own requests, tokens and waiting time on port 9000 for the tenant's Prometheus,
# and sends one trace span per question to the OpenTelemetry Collector
import json, os, queue, threading, time, urllib.error, urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TENANT = os.environ["TENANT"]
HEADERS = {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["API_KEY"]}
BUCKETS = [0.25, 0.5, 1, 2, 4, 8, 16]                # seconds
requests, waits, totals, lock = Counter(), Counter(), Counter(), threading.Lock()
spans = queue.Queue(1000)

def send_spans():                                    # a real app uses the OpenTelemetry SDK; this is the same data, by hand
    while True:
        batch = [spans.get()]
        while not spans.empty() and len(batch) < 100:
            batch.append(spans.get())
        body = {"resourceSpans": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": TENANT + "-app"}}]},
                                   "scopeSpans": [{"spans": batch}]}]}
        try:
            urllib.request.urlopen(urllib.request.Request("http://otel-collector:4318/v1/traces", json.dumps(body).encode(),
                                                          {"Content-Type": "application/json"}), timeout=5).close()
        except OSError:
            pass                                     # tracing must never break the app

def ask(question, load_test, traceparent):
    parts = (traceparent or "").split("-")           # the gateway's trace: version-trace_id-span_id-flags
    trace_id, parent = (parts[1], parts[2]) if len(parts) == 4 else (os.urandom(16).hex(), "")
    span_id, began = os.urandom(8).hex(), time.time_ns()
    body = {"model": "qwen", "stream": True, "stream_options": {"include_usage": True}, "max_tokens": 60,
            "ignore_eos": load_test, "messages": [{"role": "user", "content": question}]}
    req = urllib.request.Request("http://ai-gateway:4000/v1/chat/completions", json.dumps(body).encode(),
                                 {**HEADERS, "traceparent": f"00-{trace_id}-{span_id}-01"})   # LiteLLM continues the same trace
    start, first, text, tokens = time.perf_counter(), None, "", 0
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            for line in r:                           # the answer arrives token by token
                if not line.startswith(b"data: {"):
                    continue
                chunk = json.loads(line[6:])
                if chunk.get("usage"):
                    tokens = chunk["usage"]["total_tokens"]
                if chunk.get("choices") and chunk["choices"][0]["delta"].get("content"):
                    first = first or time.perf_counter() - start      # time to first token
                    text += chunk["choices"][0]["delta"]["content"]
        code = 200
    except urllib.error.HTTPError as e:              # e.g. 429 = over the tenant's limit
        code, text = e.code, "the AI gateway refused the request"
    except OSError:                                  # no connection, or no answer in time
        code, text = 503, "the AI gateway did not answer"
    span = {"traceId": trace_id, "spanId": span_id, "parentSpanId": parent, "name": "ask the model", "kind": 3,
            "startTimeUnixNano": str(began), "endTimeUnixNano": str(time.time_ns()), "status": {"code": 1 if code == 200 else 2},
            "attributes": [{"key": "http.response.status_code", "value": {"intValue": str(code)}},
                           {"key": "first_token_s", "value": {"doubleValue": first or 0}}]}
    if not spans.full():
        spans.put(span)
    with lock:
        requests[code] += 1
        if first:
            totals["tokens"] += tokens; totals["wait"] += first; totals["count"] += 1
            for b in BUCKETS:
                waits[b] += first <= b
    return code, {"tenant": TENANT, "answer": text, "first_token_s": round(first, 2) if first else None, "trace_id": trace_id}

def metrics():                                       # the text format that Prometheus reads
    t = f'tenant="{TENANT}"'
    with lock:
        lines = ["# TYPE chat_requests_total counter"] + [f'chat_requests_total{{{t},code="{c}"}} {n}' for c, n in requests.items()]
        lines += ["# TYPE chat_tokens_total counter", f"chat_tokens_total{{{t}}} {totals['tokens']}", "# TYPE chat_first_token_seconds histogram"]
        lines += [f'chat_first_token_seconds_bucket{{{t},le="{b}"}} {waits[b]}' for b in BUCKETS]
        lines += [f'chat_first_token_seconds_bucket{{{t},le="+Inf"}} {totals["count"]}',
                  f"chat_first_token_seconds_sum{{{t}}} {totals['wait']}", f"chat_first_token_seconds_count{{{t}}} {totals['count']}"]
    return "\n".join(lines) + "\n"

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.server.server_port == 9000:
            code, kind, body = 200, "text/plain", metrics()
        else:
            q = parse_qs(urlparse(self.path).query)
            code, answer = ask(q["q"][0], "load" in q, self.headers.get("traceparent")) if "q" in q else (200, {"tenant": TENANT, "help": "use /ask?q=your question"})
            kind, body = "application/json", json.dumps(answer) + "\n"
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body.encode())
    def log_message(self, *args):
        pass

ThreadingHTTPServer.request_queue_size = 128
threading.Thread(target=send_spans, daemon=True).start()
threading.Thread(target=ThreadingHTTPServer(("", 9000), Handler).serve_forever, daemon=True).start()
ThreadingHTTPServer(("", 8000), Handler).serve_forever()
