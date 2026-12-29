"""Read-only AWS evidence adapters: CloudWatch alarms and Logs, X-Ray traces.

Used only when INCIDENT_EVIDENCE_SOURCE=aws. Not exercised by unit tests. The policy document below is the
copilot's role: every action in it is a read.
"""

from __future__ import annotations

from typing import Any

from app.config import Settings
from app.tools import READ_ONLY_ACTIONS


def copilot_role_policy() -> dict[str, Any]:
    return {"Version": "2012-10-17",
            "Statement": [{"Sid": "ReadOnlyEvidence", "Effect": "Allow", "Action": list(READ_ONLY_ACTIONS), "Resource": "*"}]}


class AwsEvidenceReader:
    def __init__(self, settings: Settings) -> None:
        import boto3
        from botocore.config import Config

        cfg = Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 3, "mode": "standard"})
        self._cw = boto3.client("cloudwatch", region_name=settings.aws_region, config=cfg)
        self._logs = boto3.client("logs", region_name=settings.aws_region, config=cfg)
        self._xray = boto3.client("xray", region_name=settings.aws_region, config=cfg)

    def alarms(self, prefix: str) -> list[str]:
        resp = self._cw.describe_alarms(AlarmNamePrefix=prefix)
        return [a["AlarmName"] for a in resp.get("MetricAlarms", [])]

    def log_lines(self, log_group: str, start_ms: int, end_ms: int) -> list[str]:
        resp = self._logs.filter_log_events(logGroupName=log_group, startTime=start_ms, endTime=end_ms, limit=500)
        return [e["message"] for e in resp.get("events", [])]
