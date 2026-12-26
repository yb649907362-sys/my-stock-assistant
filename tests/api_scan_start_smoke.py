"""Verify /scan publishes a fresh running state before returning."""

import time
import api


def fake_scan():
    time.sleep(1.5)


def main():
    api.API_KEY = "ci-test-secret"
    api.run_scanner = fake_scan

    response = api.start_scan("ci-test-secret")
    if response.get("status") != "running":
        raise RuntimeError(f"Unexpected /scan response: {response}")

    current = api.read_json(api.STATUS_FILE, {})
    if current.get("status") != "running":
        raise RuntimeError(f"Fresh scan state was not published: {current}")

    time.sleep(2)
    final = api.read_json(api.STATUS_FILE, {})
    if final.get("status") != "success":
        raise RuntimeError(f"Background scan did not complete cleanly: {final}")

    print("Fresh scan state and background-thread completion passed")


if __name__ == "__main__":
    main()
