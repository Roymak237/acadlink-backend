ANN = "/api/announcements"
REP = "/api/reports"

ANNOUNCEMENT = {"title": "Exam schedule out", "content": "Check the portal.", "priority": "high"}


def test_student_announcement_needs_approval(client, student, other_student, admin):
    created = client.post(ANN, json=ANNOUNCEMENT, headers=student.headers).json()
    assert created["status"] == "pending"
    assert created["course"] == "All Courses"
    assert created["author_name"] == "student"

    assert client.get(ANN, headers=other_student.headers).json()["items"] == []
    assert client.get(f"{ANN}/{created['id']}", headers=other_student.headers).status_code == 404
    assert [a["id"] for a in client.get(f"{ANN}/mine", headers=student.headers).json()["items"]] == [created["id"]]

    assert client.get(f"{ANN}/admin/queue", headers=student.headers).status_code == 403
    assert [a["id"] for a in client.get(f"{ANN}/admin/queue", headers=admin.headers).json()["items"]] == [created["id"]]

    client.post(f"{ANN}/{created['id']}/approve", headers=admin.headers)
    assert [a["id"] for a in client.get(ANN, headers=other_student.headers).json()["items"]] == [created["id"]]


def test_admin_announcement_is_published_immediately(client, admin, student):
    created = client.post(ANN, json=ANNOUNCEMENT, headers=admin.headers).json()
    assert created["status"] == "approved"
    assert len(client.get(ANN, headers=student.headers).json()["items"]) == 1


def test_announcement_filters_and_reject(client, admin, student):
    client.post(ANN, json=ANNOUNCEMENT, headers=admin.headers)
    low = client.post(ANN, json={**ANNOUNCEMENT, "priority": "low", "course": "CS101"}, headers=admin.headers).json()

    assert [a["id"] for a in client.get(ANN, params={"priority": "low"}, headers=student.headers).json()["items"]] == [low["id"]]
    assert [a["id"] for a in client.get(ANN, params={"course": "CS101"}, headers=student.headers).json()["items"]] == [low["id"]]

    rejected = client.post(f"{ANN}/{low['id']}/reject", json={"reason": "Duplicate"}, headers=admin.headers).json()
    assert rejected["status"] == "rejected"
    assert len(client.get(ANN, headers=student.headers).json()["items"]) == 1


def test_announcement_validation_and_delete(client, student, other_student, admin):
    assert client.post(ANN, json={**ANNOUNCEMENT, "content": " "}, headers=student.headers).status_code == 422
    assert client.post(ANN, json={**ANNOUNCEMENT, "priority": "urgent"}, headers=student.headers).status_code == 422

    published = client.post(ANN, json=ANNOUNCEMENT, headers=admin.headers).json()["id"]
    assert client.delete(f"{ANN}/{published}", headers=student.headers).status_code == 403
    assert client.delete(f"{ANN}/{published}", headers=admin.headers).status_code == 204


def test_author_can_edit_pending_announcement(client, student, other_student, admin):
    created = client.post(ANN, json=ANNOUNCEMENT, headers=student.headers).json()
    res = client.patch(
        f"{ANN}/{created['id']}",
        json={"title": "Updated title", "course": "CS202", "content": "Updated body", "priority": "low"},
        headers=student.headers,
    )
    assert res.status_code == 200
    edited = res.json()
    assert edited["title"] == "Updated title"
    assert edited["course"] == "CS202"
    assert edited["content"] == "Updated body"
    assert edited["priority"] == "low"
    assert edited["status"] == "pending"
    assert edited["author_name"] == "student"

    partial = client.patch(f"{ANN}/{created['id']}", json={"title": "Only title"}, headers=student.headers).json()
    assert partial["title"] == "Only title"
    assert partial["course"] == "CS202" and partial["content"] == "Updated body" and partial["priority"] == "low"

    # Pending posts stay hidden from others; even admins can't rewrite them.
    assert client.patch(f"{ANN}/{created['id']}", json={"title": "Hack"}, headers=other_student.headers).status_code == 404
    assert client.patch(f"{ANN}/{created['id']}", json={"title": "Hack"}, headers=admin.headers).status_code == 403
    for bad in ({"title": None}, {"course": None}, {"content": " "}, {"priority": None}, {"priority": "urgent"}):
        assert client.patch(f"{ANN}/{created['id']}", json=bad, headers=student.headers).status_code == 422

    # Once moderated, the announcement is no longer editable.
    client.post(f"{ANN}/{created['id']}/approve", headers=admin.headers)
    assert client.patch(f"{ANN}/{created['id']}", json={"title": "Late"}, headers=student.headers).status_code == 409
    rejected = client.post(ANN, json=ANNOUNCEMENT, headers=student.headers).json()
    client.post(f"{ANN}/{rejected['id']}/reject", json={"reason": "No"}, headers=admin.headers)
    assert client.patch(f"{ANN}/{rejected['id']}", json={"title": "Late"}, headers=student.headers).status_code == 409
    published = client.post(ANN, json=ANNOUNCEMENT, headers=admin.headers).json()
    assert client.patch(f"{ANN}/{published['id']}", json={"title": "Edit"}, headers=admin.headers).status_code == 409


def test_reports_flow(client, student, admin):
    report = client.post(
        REP,
        json={"type": "Spam", "reported_user": "spammer", "content": "Ads everywhere", "priority": "high"},
        headers=student.headers,
    )
    assert report.status_code == 201
    report_id = report.json()["id"]
    assert report.json()["status"] == "under_review"

    assert client.get(REP, headers=student.headers).status_code == 403
    assert [r["id"] for r in client.get(f"{REP}/mine", headers=student.headers).json()] == [report_id]
    assert [r["id"] for r in client.get(REP, params={"status": "under_review"}, headers=admin.headers).json()] == [report_id]

    escalated = client.post(f"{REP}/{report_id}/escalate", json={"note": "Needs dean"}, headers=admin.headers).json()
    assert escalated["status"] == "escalated"
    assert escalated["resolution_note"] == "Needs dean"

    assert client.post(f"{REP}/{report_id}/resolve", json={}, headers=student.headers).status_code == 403
    resolved = client.post(f"{REP}/{report_id}/resolve", json={}, headers=admin.headers).json()
    assert resolved["status"] == "resolved"
    assert resolved["handled_at"].endswith("Z")
    assert client.post(f"{REP}/{report_id}/escalate", json={}, headers=admin.headers).status_code == 409


def test_admin_stats(client, student, admin):
    client.post("/api/notes", data={"title": "N", "course": "C"}, files={"file": ("a.pdf", b"%PDF-1.4")}, headers=student.headers)
    client.post(ANN, json=ANNOUNCEMENT, headers=student.headers)
    client.post(REP, json={"type": "Spam", "content": "x"}, headers=student.headers)

    assert client.get("/api/admin/stats", headers=student.headers).status_code == 403
    stats = client.get("/api/admin/stats", headers=admin.headers).json()
    assert stats["pending_notes"] == 1
    assert stats["pending_announcements"] == 1
    assert stats["total_users"] == 2
    assert stats["active_reports"] == 1
    assert {a["kind"] for a in stats["recent_activity"]} == {"note", "announcement", "report"}


def test_admin_user_management(client, student, admin):
    users = client.get("/api/admin/users", params={"q": "stud"}, headers=admin.headers).json()["items"]
    assert [u["id"] for u in users] == [student.id]

    promoted = client.patch(f"/api/admin/users/{student.id}/role", json={"role": "admin"}, headers=admin.headers)
    assert promoted.json()["role"] == "admin"

    demote_self = client.patch(f"/api/admin/users/{admin.id}/role", json={"role": "student"}, headers=admin.headers)
    assert demote_self.status_code == 409
    assert client.patch("/api/admin/users/9999/role", json={"role": "admin"}, headers=admin.headers).status_code == 404


def test_admin_suspend_and_delete_user_removes_content_and_files(client, student, other_student, admin):
    from sqlalchemy import select

    from app.config import get_settings
    from app.database import SessionLocal
    from app.models import Note

    note = client.post(
        "/api/notes",
        data={"title": "User note", "course": "CS101"},
        files={"file": ("a.pdf", b"%PDF-1.4")},
        headers=student.headers,
    ).json()
    with SessionLocal() as db:
        stored_name = db.scalar(select(Note.stored_name).where(Note.id == note["id"]))
    path = get_settings().upload_path / stored_name
    assert path.is_file()
    client.post(ANN, json=ANNOUNCEMENT, headers=student.headers)
    client.post(REP, json={"type": "Spam", "content": "x"}, headers=student.headers)
    client.post(
        "/api/timetable/events",
        json={
            "title": "Lecture",
            "start_time": "2026-09-07T09:00:00Z",
            "end_time": "2026-09-07T10:00:00Z",
            "color": "#3B82F6",
        },
        headers=student.headers,
    )
    link = client.post(f"/api/notes/{note['id']}/download-link", headers=student.headers).json()["url"]

    # Only admins can manage other users.
    assert client.patch(
        f"/api/admin/users/{student.id}/status", json={"is_active": False}, headers=other_student.headers
    ).status_code == 403
    assert client.delete(f"/api/admin/users/{student.id}", headers=other_student.headers).status_code == 403
    # Self suspension/deletion is blocked; missing users are 404.
    assert client.patch(
        f"/api/admin/users/{admin.id}/status", json={"is_active": False}, headers=admin.headers
    ).status_code == 409
    assert client.delete(f"/api/admin/users/{admin.id}", headers=admin.headers).status_code == 409
    assert client.patch(
        "/api/admin/users/9999/status", json={"is_active": False}, headers=admin.headers
    ).status_code == 404
    assert client.delete("/api/admin/users/9999", headers=admin.headers).status_code == 404

    # Suspension signs the user out everywhere, including signed download links.
    suspended = client.patch(f"/api/admin/users/{student.id}/status", json={"is_active": False}, headers=admin.headers)
    assert suspended.status_code == 200 and suspended.json()["is_active"] is False
    assert client.get(link).status_code == 401
    assert client.get(ANN, headers=student.headers).status_code == 401

    # Reactivation restores access; suspend again, then delete.
    active = client.patch(f"/api/admin/users/{student.id}/status", json={"is_active": True}, headers=admin.headers)
    assert active.json()["is_active"] is True
    assert client.get(link).status_code == 200
    client.patch(f"/api/admin/users/{student.id}/status", json={"is_active": False}, headers=admin.headers)
    assert client.delete(f"/api/admin/users/{student.id}", headers=admin.headers).status_code == 204
    assert client.delete(f"/api/admin/users/{student.id}", headers=admin.headers).status_code == 404

    # Owned rows and stored files are gone; other users' queues stay clean.
    assert not path.exists()
    assert client.get(link).status_code == 401
    assert [u["id"] for u in client.get("/api/admin/users", headers=admin.headers).json()["items"]] == [
        admin.id,
        other_student.id,
    ]
    assert client.get(f"/api/notes/{note['id']}", headers=admin.headers).status_code == 404
    assert client.get("/api/notes/admin/queue", headers=admin.headers).json()["items"] == []
    assert client.get("/api/announcements/admin/queue", headers=admin.headers).json()["items"] == []
    assert client.get("/api/reports", headers=admin.headers).json() == []


def test_deleting_moderator_keeps_content_but_clears_reviewer(client, student, other_student, admin):
    from app.database import SessionLocal
    from app.models import Note

    promoted = client.patch(f"/api/admin/users/{other_student.id}/role", json={"role": "admin"}, headers=admin.headers)
    assert promoted.status_code == 200

    note = client.post(
        "/api/notes",
        data={"title": "Keep me", "course": "CS101"},
        files={"file": ("a.pdf", b"%PDF-1.4")},
        headers=student.headers,
    ).json()
    approved = client.post(f"/api/notes/{note['id']}/approve", headers=other_student.headers).json()
    assert approved["status"] == "approved"

    assert client.delete(f"/api/admin/users/{other_student.id}", headers=admin.headers).status_code == 204
    with SessionLocal() as db:
        kept = db.get(Note, note["id"])
        assert kept is not None and kept.status == "approved" and kept.reviewed_by_id is None
    assert client.get(f"/api/notes/{note['id']}", headers=admin.headers).json()["title"] == "Keep me"


def test_announcement_and_user_pagination(client, student, admin):
    ids = [
        client.post(ANN, json={**ANNOUNCEMENT, "title": f"Post {i}"}, headers=admin.headers).json()["id"]
        for i in range(5)
    ]
    page = client.get(ANN, params={"page": 2, "page_size": 2}, headers=student.headers).json()
    assert page["total"] == 5 and page["pages"] == 3
    assert [a["id"] for a in page["items"]] == [ids[-3], ids[-4]]

    mine = client.get(f"{ANN}/mine", params={"page_size": 2}, headers=admin.headers).json()
    assert mine["total"] == 5 and len(mine["items"]) == 2

    queue = client.get(
        f"{ANN}/admin/queue",
        params={"status": "approved", "page": 3, "page_size": 2},
        headers=admin.headers,
    ).json()
    assert queue["total"] == 5 and len(queue["items"]) == 1

    first_users = client.get("/api/admin/users", params={"page_size": 1, "page": 1}, headers=admin.headers).json()
    second_users = client.get("/api/admin/users", params={"page_size": 1, "page": 2}, headers=admin.headers).json()
    assert first_users["total"] == 2 and first_users["pages"] == 2
    assert len(first_users["items"]) == len(second_users["items"]) == 1
    assert first_users["items"][0]["id"] != second_users["items"][0]["id"]

    assert client.get(ANN, params={"page": 0}, headers=student.headers).status_code == 422
    assert client.get("/api/admin/users", params={"page_size": 101}, headers=admin.headers).status_code == 422


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/health").json() == {"status": "ok"}
