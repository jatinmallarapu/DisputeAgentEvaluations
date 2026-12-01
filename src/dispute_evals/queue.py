"""Redis Streams provide bounded local jobs with at-least-once delivery and expiring results."""

import json
import os
import uuid
from typing import Literal

import redis
from opentelemetry.propagate import inject
from pydantic import BaseModel

from .models import Input

STREAM = "dispute:jobs"
GROUP = "triage-workers"
TTL = 86400


class Job(BaseModel):
    input: Input
    variant: Literal["v1", "v2", "v3", "v4"] = "v3"
    provider: Literal["reference", "llm"] = "reference"
    fault: Literal["none", "lookup_once", "risk_always"] = "none"


def connection():
    return redis.Redis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        decode_responses=True,
        socket_timeout=5,
        socket_connect_timeout=3,
    )


def enqueue(db, job: Job) -> str:
    ident = uuid.uuid4().hex
    carrier: dict[str, str] = {}
    inject(carrier)
    # Reject a full stream atomically instead of trimming an unprocessed request.
    payload = {"job_id": ident, "job": job.model_dump(), "trace": carrier}
    db.set(f"dispute:status:{ident}", "queued", ex=TTL)
    db.eval(
        """if redis.call('XLEN',KEYS[1]) >= 10000 then
                   return redis.error_reply('Queue capacity reached') end
               return redis.call('XADD',KEYS[1],'*','payload',ARGV[1])""",
        1,
        STREAM,
        json.dumps(payload),
    )
    return ident
