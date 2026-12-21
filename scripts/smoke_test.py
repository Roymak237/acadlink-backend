"""End-to-end smoke test against a running API (default http://127.0.0.1:8000).

Usage:  python scripts/smoke_test.py --email admin@acadlink.local --password ...

Creates a throwaway student, exercises every feature, then deletes what it made
(the throwaway student account is left in place and named smoke-<random>@example.com).
"""

import argparse
import secrets
import sys

import httpx


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--email", required=True, help="admin email")
    parser.add_argument("--password", required=True, help="admin password")
    args = parser.parse_args()

    api = httpx.Client(base_url=f"{args.base}/api", timeout=30)

    def check(response: httpx.Response, expected: int, label: str) -> dict | list | None:
        if response.status_code != expected:
            print(f"FAIL {label}: {response.status_code} {response.text}")
            raise SystemExit(1)
        print(f"ok   {label}")
        return response.json() if response.content else None

    check(api.get("/health"), 200, "health")

    admin = check(api.post("/auth/login", json={"email": args.email, "password": args.password}), 200, "admin login")
    admin_h = {"Authorization": f"Bearer {admin['access_token']}"}
    check(api.post("/auth/login", json={"email": args.email, "password": "wrong-password"}), 401, "bad password rejected")

    email = f"smoke-{secrets.token_hex(4)}@example.com"
    student = check(
        api.post("/auth/register", json={"email": email, "name": "Smoke Student", "password": "smoke-pass-123"}),
        201,
        "student register",
    )
    student_h = {"Authorization": f"Bearer {student['access_token']}"}
    check(api.get("/admin/stats", headers=student_h), 403, "student blocked from admin")

    event = check(
        api.post(
            "/timetable/events",
            headers=student_h,
            json={
                "title": "Smoke lecture",
                "start_time": "2026-09-07T08:00:00Z",
                "end_time": "2026-09-07T09:30:00Z",
                "recurrence_rule": "FREQ=WEEKLY;BYDAY=WE,MO",
                "color": "#3B82F6",
            },
        ),
        201,
        "create event",
    )
    assert event["recurrence_rule"] == "FREQ=WEEKLY;BYDAY=MO,WE", event
    assert event["start_time"] == "2026-09-07T08:00:00Z", event
    check(api.patch(f"/timetable/events/{event['id']}", headers=student_h, json={"location": "Hall A"}), 200, "update event")
    check(api.get(f"/timetable/events/{event['id']}", headers=admin_h), 404, "events are private")

    note = check(
        api.post(
            "/notes",
            headers=student_h,
            data={"title": "Smoke notes", "course": "cs101"},
            files={"file": ("smoke.txt", b"hello from the smoke test", "text/plain")},
        ),
        201,
        "upload note",
    )
    assert note["status"] == "pending" and note["course"] == "CS101", note
    edited = check(
        api.patch(f"/notes/{note['id']}", headers=student_h, json={"title": "Smoke notes (edited)"}),
        200,
        "edit pending note",
    )
    assert edited["title"] == "Smoke notes (edited)" and edited["status"] == "pending", edited
    queue = check(api.get("/notes/admin/queue", headers=admin_h), 200, "note queue")["items"]
    assert any(n["id"] == note["id"] for n in queue)
    check(api.post(f"/notes/{note['id']}/approve", headers=admin_h), 200, "approve note")
    link = check(api.post(f"/notes/{note['id']}/download-link", headers=student_h), 200, "download link")
    file = httpx.get(link["url"], timeout=30)
    assert file.status_code == 200 and file.content == b"hello from the smoke test", file.status_code
    print("ok   download file")

    ann = check(
        api.post(
            "/announcements",
            headers=student_h,
            json={"title": "Smoke", "content": "Hello", "priority": "high"},
        ),
        201,
        "create announcement",
    )
    edited_ann = check(
        api.patch(f"/announcements/{ann['id']}", headers=student_h, json={"content": "Hello (edited)"}),
        200,
        "edit pending announcement",
    )
    assert edited_ann["content"] == "Hello (edited)" and edited_ann["status"] == "pending", edited_ann
    check(api.post(f"/announcements/{ann['id']}/reject", headers=admin_h, json={"reason": "test"}), 200, "reject announcement")

    report = check(
        api.post("/reports", headers=student_h, json={"type": "Spam", "content": "smoke test report"}),
        201,
        "create report",
    )
    check(api.post(f"/reports/{report['id']}/resolve", headers=admin_h, json={"note": "done"}), 200, "resolve report")

    stats = check(api.get("/admin/stats", headers=admin_h), 200, "admin stats")
    print(f"     users={stats['total_users']} pending_notes={stats['pending_notes']}")

    # Clean up what the smoke test created.
    check(api.delete(f"/notes/{note['id']}", headers=student_h), 204, "delete note")
    check(api.delete(f"/announcements/{ann['id']}", headers=student_h), 204, "delete announcement")
    check(api.delete(f"/timetable/events/{event['id']}", headers=student_h), 204, "delete event")

    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
