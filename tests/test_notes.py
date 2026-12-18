import os

from app.config import get_settings

URL = "/api/notes"
PDF = b"%PDF-1.4 fake pdf body"


def upload(client, account, name="notes.pdf", content=PDF, title="Calc II", course="math202"):
    return client.post(
        URL,
        data={"title": title, "course": course, "description": "Week 1-4"},
        files={"file": (name, content, "application/octet-stream")},
        headers=account.headers,
    )


def stored_files() -> list[str]:
    return os.listdir(get_settings().upload_path)


def test_student_upload_waits_for_approval(client, student, other_student):
    res = upload(client, student)
    assert res.status_code == 201
    note = res.json()
    assert note["status"] == "pending"
    assert note["course"] == "MATH202"
    assert note["content_type"] == "application/pdf"
    assert note["file_size"] == len(PDF)
    assert note["uploader_name"] == "student"

    # Pending notes are hidden from everyone except the uploader and admins.
    assert client.get(URL, headers=student.headers).json() == []
    assert [n["id"] for n in client.get(f"{URL}/mine", headers=student.headers).json()] == [note["id"]]
    assert client.get(f"{URL}/{note['id']}", headers=other_student.headers).status_code == 404


def test_admin_upload_is_approved_immediately(client, admin, student):
    note = upload(client, admin).json()
    assert note["status"] == "approved"
    assert [n["id"] for n in client.get(URL, headers=student.headers).json()] == [note["id"]]


def test_moderation_flow(client, student, other_student, admin):
    note_id = upload(client, student).json()["id"]

    assert client.get(f"{URL}/admin/queue", headers=student.headers).status_code == 403
    queue = client.get(f"{URL}/admin/queue", headers=admin.headers).json()
    assert [n["id"] for n in queue] == [note_id]

    assert client.post(f"{URL}/{note_id}/approve", headers=student.headers).status_code == 403
    approved = client.post(f"{URL}/{note_id}/approve", headers=admin.headers).json()
    assert approved["status"] == "approved"
    assert approved["reviewed_at"].endswith("Z")
    assert client.get(f"{URL}/admin/queue", headers=admin.headers).json() == []
    assert client.get(f"{URL}/{note_id}", headers=other_student.headers).status_code == 200

    rejected = client.post(f"{URL}/{note_id}/reject", json={"reason": "Copyrighted"}, headers=admin.headers).json()
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "Copyrighted"
    assert client.get(f"{URL}/{note_id}", headers=other_student.headers).status_code == 404


def test_search(client, admin, student):
    upload(client, admin, title="Organic chemistry summary", course="chem301")
    upload(client, admin, title="Data structures", course="cs201")

    def titles(**params):
        return [n["title"] for n in client.get(URL, params=params, headers=student.headers).json()]

    assert titles(q="CHEM") == ["Organic chemistry summary"]
    assert titles(course="cs201") == ["Data structures"]
    assert len(titles()) == 2


def test_download_link(client, student, other_student, admin):
    note_id = upload(client, student).json()["id"]

    # Others can't get a link while the note is pending.
    assert client.post(f"{URL}/{note_id}/download-link", headers=other_student.headers).status_code == 404

    link = client.post(f"{URL}/{note_id}/download-link", headers=student.headers).json()
    assert link["expires_in_seconds"] == 300
    res = client.get(link["url"])
    assert res.status_code == 200
    assert res.content == PDF
    assert res.headers["content-type"] == "application/pdf"
    assert res.headers["content-disposition"].startswith("inline;")
    assert res.headers["x-content-type-options"] == "nosniff"

    # A link for one note can't be reused for another.
    other_id = upload(client, admin, name="other.pdf").json()["id"]
    token = link["url"].split("token=")[1]
    assert client.get(f"{URL}/{other_id}/file", params={"token": token}).status_code == 401
    assert client.get(f"{URL}/{note_id}/file", params={"token": "garbage"}).status_code == 401
    # Access tokens don't work as download tokens.
    access = student.headers["Authorization"].split()[1]
    assert client.get(f"{URL}/{note_id}/file", params={"token": access}).status_code == 401


def test_link_stops_working_after_rejection(client, student, admin):
    note_id = upload(client, admin).json()["id"]
    link = client.post(f"{URL}/{note_id}/download-link", headers=student.headers).json()["url"]
    assert client.get(link).status_code == 200

    client.post(f"{URL}/{note_id}/reject", json={}, headers=admin.headers)
    assert client.get(link).status_code == 404


def test_word_files_download_as_attachments(client, admin):
    note_id = upload(client, admin, name="essay.docx", content=b"PK\x03\x04docx").json()["id"]
    link = client.post(f"{URL}/{note_id}/download-link", headers=admin.headers).json()["url"]
    assert client.get(link).headers["content-disposition"].startswith("attachment;")


def test_rejects_bad_files(client, student):
    assert upload(client, student, name="virus.exe").status_code == 415
    assert upload(client, student, name="page.html").status_code == 415
    assert upload(client, student, name="no-extension").status_code == 415
    assert upload(client, student, content=b"").status_code == 422
    too_big = b"x" * (get_settings().max_upload_mb * 1024 * 1024 + 1)
    assert upload(client, student, content=too_big).status_code == 413
    assert upload(client, student, title="   ").status_code == 422
    # Nothing half-written is left behind.
    assert stored_files() == []


def test_path_tricks_in_filename_are_neutralised(client, admin):
    note = upload(client, admin, name="..\\..\\evil/../../notes.pdf").json()
    assert note["file_name"] == "notes.pdf"
    stored = stored_files()
    assert len(stored) == 1
    assert stored[0] != "notes.pdf" and stored[0].endswith(".pdf")


def test_delete(client, student, other_student, admin):
    own = upload(client, student).json()["id"]
    approved = upload(client, admin).json()["id"]

    assert client.delete(f"{URL}/{approved}", headers=student.headers).status_code == 403
    assert client.delete(f"{URL}/{own}", headers=other_student.headers).status_code == 404
    assert client.delete(f"{URL}/{own}", headers=student.headers).status_code == 204
    assert client.delete(f"{URL}/{approved}", headers=admin.headers).status_code == 204
    assert stored_files() == []
