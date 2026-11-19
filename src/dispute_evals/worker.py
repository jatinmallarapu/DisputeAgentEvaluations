"""Recover abandoned stream deliveries and acknowledge only after a result is persisted."""

import json
import socket
import time
import uuid

import redis
from opentelemetry.propagate import extract

from .agent import Agent
from .queue import GROUP, STREAM, TTL, Job, connection
from .store import initialize
from .telemetry import tracer


def main() -> None:
    initialize()
    agent = Agent()
    db = connection()
    consumer = socket.gethostname() + "-" + uuid.uuid4().hex[:8]
    try:
        db.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
    except redis.ResponseError as error:
        if "BUSYGROUP" not in str(error):
            raise
    last_recovery = 0.0
    while True:
        try:
            messages = []
            if time.monotonic() - last_recovery > 5:
                messages = db.xautoclaim(
                    STREAM, GROUP, consumer, min_idle_time=120000, start_id="0-0", count=1
                )[1]
                last_recovery = time.monotonic()
            if not messages:
                streams = db.xreadgroup(GROUP, consumer, {STREAM: ">"}, count=1, block=2000)
                messages = streams[0][1] if streams else []
            for message_id, fields in messages:
                payload = json.loads(fields["payload"])
                ident = payload["job_id"]
                result_key = f"dispute:result:{ident}"
                if db.exists(result_key):
                    db.xack(STREAM, GROUP, message_id)
                    db.xdel(STREAM, message_id)
                    continue
                lock = f"dispute:lock:{ident}"
                if not db.set(lock, consumer, nx=True, ex=90):
                    continue
                try:
                    job = Job.model_validate(payload["job"])
                    with tracer().start_as_current_span(
                        "worker.triage",
                        context=extract(payload.get("trace", {})),
                        record_exception=False,
                        set_status_on_exception=False,
                    ):
                        prediction = agent.run(job.input, job.variant, job.provider, job.fault)
                    output = {
                        "status": "completed",
                        "job_id": ident,
                        "result": prediction.model_dump(),
                    }
                except Exception:  # noqa: BLE001 -- isolate a failed job from the long-lived consumer
                    # No raw request or exception is logged; failure stays explicit to replay graders.
                    output = {
                        "status": "failed",
                        "job_id": ident,
                        "error": "Worker could not complete the synthetic case",
                    }
                db.set(result_key, json.dumps(output), nx=True, ex=TTL)
                db.xack(STREAM, GROUP, message_id)
                db.xdel(STREAM, message_id)
                db.delete(lock)
        except redis.RedisError:
            time.sleep(1)


if __name__ == "__main__":
    main()
