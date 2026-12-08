"""Write a separate local JSON report for each unsuccessful CLI invocation."""

from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4


def error_message(error, argv, stage, details=None):
    now = datetime.now(timezone.utc)
    path = Path("logs") / f"{now:%Y%m%dT%H%M%SZ}-{uuid4().hex}.json"
    report = dict(format="band2score.error.v1", timestamp=now.isoformat(), argv=list(argv),
                  stage=stage, error_type=type(error).__name__, message=str(error))
    report.update(details or {})
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    except OSError as log_error:
        return f"{error}\nCould not write error report: {log_error}"
    return f"{error}\nError report: {path}"
