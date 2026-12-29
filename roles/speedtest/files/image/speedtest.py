"""Bounded, single-stream HTTP measurements over the Pi's current network."""
from datetime import datetime, timezone
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter_ns
from uuid import uuid4


def sample(connection: HTTPSConnection, size: int, upload: bool = False) -> float:
    payload = bytes(size) if upload else None
    endpoint = "/__up" if upload else f"/__down?bytes={size}&nonce={uuid4().hex}"
    start = perf_counter_ns()
    connection.request("POST" if upload else "GET", endpoint, body=payload,
                       headers={"Cache-Control": "no-store", "Content-Type": "application/octet-stream"})
    with connection.getresponse() as response:
        if response.status != 200:
            raise RuntimeError(f"Speed endpoint returned HTTP {response.status} for {size} bytes (upload={upload})")
        count = 0
        while chunk := response.read(65536):
            count += len(chunk)
            if count > (65536 if upload else size):
                raise RuntimeError("Unexpected response length")
        if not upload and count != size:
            raise RuntimeError("Incomplete download")
    return (perf_counter_ns() - start) / 1e9


def measure() -> dict:
    connection = HTTPSConnection("speed.cloudflare.com", timeout=35)
    try:
        sample(connection, 0)
        latency = median(sample(connection, 0) for attempt in range(3))
        result = {"provider": "speed.cloudflare.com", "latency_ms": round(latency * 1000, 2)}
        for label, sizes in (("download", (1, 5, 10)), ("upload", (1, 5, 10))):
            samples = []
            for mb in sizes:
                seconds = sample(connection, mb * 1_000_000, upload=label == "upload")
                samples.append({"bytes": mb * 1_000_000, "seconds": round(seconds, 6),
                                "mbps": round(8 * mb / seconds, 2)})
            result[label + "_samples"] = samples
            result[label + "_mbps"] = max(item["mbps"] for item in samples)
        return result
    finally:
        connection.close()


def main() -> None:
    data = measure()
    now = datetime.now(timezone.utc)
    data["completed_at"] = now.isoformat()
    destination = Path("/results") / now.strftime("%Y-%m-%dT%H%M%S.%fZ.json")
    with tempfile.NamedTemporaryFile(mode="w", dir=destination.parent, delete=False) as output:
        json.dump(data, output, indent=2)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())
    os.replace(output.name, destination)
    print(json.dumps(data))


if __name__ == "__main__":
    main()
