"""Demo data: a cause catalogue and 15 replayed synthetic incidents with known true causes.

The true cause is stored with each incident only for the replay score. It is never shown to the analyser.
"""

from __future__ import annotations

from typing import Any

from app.store import Store

CAUSES: dict[str, dict[str, Any]] = {
    "db_pool": {"title": "Database connection pool exhausted", "alarm": "DbPoolSaturation",
                "patterns": ["connection pool exhausted", "waiting for connection"],
                "action": "Raise the pool size and recycle stuck connections (operator to apply)"},
    "bad_deploy": {"title": "Regression from the latest deploy", "alarm": "DeployErrorSpike",
                   "patterns": ["error rate rose after deploy", "rollback candidate"],
                   "action": "Roll back the latest deploy (operator to apply)"},
    "payment_timeout": {"title": "Payment provider timeouts", "alarm": "UpstreamPaymentsLatency",
                        "patterns": ["timeout calling payments", "payments upstream 504"],
                        "action": "Open the payment circuit breaker (operator to apply)"},
    "cache_storm": {"title": "Cache eviction storm", "alarm": "CacheMissRatio",
                    "patterns": ["cache miss storm", "evicted hot keys"],
                    "action": "Warm the cache and raise key TTLs (operator to apply)"},
    "cert_expired": {"title": "TLS certificate expired", "alarm": "TlsHandshakeFailures",
                     "patterns": ["certificate has expired", "tls handshake failed"],
                     "action": "Renew and deploy the certificate (operator to apply)"},
    "disk_full": {"title": "Log volume out of space", "alarm": "VolumeFreeSpaceLow",
                  "patterns": ["no space left on device"],
                  "action": "Rotate logs and free space on the volume (operator to apply)"},
}
CAUSE_IDS = list(CAUSES)
NOISE = ["request completed in 120ms", "health check ok", "cache hit for product page"]
SERVICES = ["checkout", "payments-gateway", "orders", "catalogue"]


def _incident(n: int) -> dict[str, Any]:
    true_cause = CAUSE_IDS[n % len(CAUSE_IDS)]
    decoy = CAUSE_IDS[(n + 2) % len(CAUSE_IDS)]
    spec = CAUSES[true_cause]
    service = SERVICES[n % len(SERVICES)]
    logs = [{"offset_min": -(25 - i * 3), "line": f"{spec['patterns'][i % len(spec['patterns'])]} on {service} (pod {i})"}
            for i in range(3)]
    logs += [{"offset_min": -(10 + i), "line": NOISE[i % len(NOISE)]} for i in range(2)]
    if n % 3 == 0:  # decoy: one line from another cause, inside the window
        logs.append({"offset_min": -4, "line": CAUSES[decoy]["patterns"][0]})
    if n == 14:  # outside the 30-minute window: must not count
        logs.append({"offset_min": -45, "line": CAUSES[decoy]["patterns"][0]})
    alarms = [f"HighLatency-{service}", f"{spec['alarm']}-{service}"]
    traces = [{"trace_id": f"tr-{n:02d}-{i}", "service": service, "duration_ms": 900 + 100 * i,
               "note": spec["patterns"][0]} for i in range(2)]
    return {
        "id": f"INC-{n:03d}", "service": service, "title": f"Errors and latency on {service}",
        "detected_at": f"2026-12-{10 + n % 15:02d}T10:00:00+00:00", "alarms": alarms, "logs": logs, "traces": traces,
        "events": [{"at": "10:00", "text": "Alarm fired"}], "true_cause": true_cause,
    }


INCIDENTS = [_incident(n) for n in range(15)]


def seed(store: Store) -> None:
    if store.list("incident"):
        return
    for incident in INCIDENTS:
        store.put("incident", incident)
