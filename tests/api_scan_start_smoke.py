"""Verify /scan publishes a fresh running state before returning."""

import time
import api


def fake_scan():
    time.sleep(1.5)


def main():
    api.run_scanner = fake_scan

    response = api.start_scan()
    if response.get("status") != "running":
        raise RuntimeError(f"Unexpected /scan response: {response}")

    current = api.read_json(api.STATUS_FILE, {})
    if current.get("status") != "running":
        raise RuntimeError(f"Fresh scan state was not published: {current}")

    # A previous successful shortlist must not leak through while a new
    # full-market scan is running.
    during_scan = api.get_results()
    if during_scan.get("status") != "running" or during_scan.get("results") != []:
        raise RuntimeError(f"Stale results leaked during scan: {during_scan}")

    time.sleep(2)
    final = api.read_json(api.STATUS_FILE, {})
    if final.get("status") != "success":
        raise RuntimeError(f"Background scan did not complete cleanly: {final}")

    # A failed latest run must also hide any older shortlist.
    api.write_status({"status": "failed", "message": "intentional test failure"})
    after_failure = api.get_results()
    if after_failure.get("success") is not False or after_failure.get("results") != []:
        raise RuntimeError(f"Stale results leaked after failed scan: {after_failure}")

    print("Fresh scan state, stale-result isolation and background-thread completion passed")


if __name__ == "__main__":
    main()
