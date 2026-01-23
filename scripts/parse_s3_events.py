#!/usr/bin/env python3
import json
import subprocess
from collections import defaultdict


def main() -> int:
    try:
        output = subprocess.check_output(["docker", "compose", "logs", "worker"], text=True)
    except subprocess.CalledProcessError as exc:
        print(f"Failed to read worker logs: {exc}")
        return 1

    counts = defaultdict(lambda: {"GET": 0, "PUT": 0, "HEAD": 0, "SOURCE_GET": 0})

    for line in output.splitlines():
        if "S3_EVENT" not in line:
            continue
        try:
            payload_str = line.split("S3_EVENT", 1)[1].strip()
            payload = json.loads(payload_str)
        except Exception:
            continue

        doc_id = payload.get("doc_id") or "unknown"
        event = payload.get("event") or ""
        key = payload.get("key") or ""

        if event == "GET_OBJECT":
            counts[doc_id]["GET"] += 1
            if key.startswith("originals/"):
                counts[doc_id]["SOURCE_GET"] += 1
        elif event == "PUT_OBJECT":
            counts[doc_id]["PUT"] += 1
        elif event == "HEAD_OBJECT":
            counts[doc_id]["HEAD"] += 1

    if not counts:
        print("No S3_EVENT logs found.")
        return 1

    for doc_id, data in counts.items():
        source_gets = data["SOURCE_GET"]
        flag = "" if source_gets <= 1 else " <-- SOURCE GET > 1"
        print(f"doc_id={doc_id} GET={data['GET']} PUT={data['PUT']} HEAD={data['HEAD']} SOURCE_GET={source_gets}{flag}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
