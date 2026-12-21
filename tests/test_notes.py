import io
import os
import time
import zipfile

from app.config import get_settings

URL = "/api/notes"
PDF = b"%PDF-1.4 fake pdf body"


def docx_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<w:document/>")
    return buffer.getvalue()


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
    assert client.get(URL, headers=student.headers).json()["items"] == []
    assert [n["id"] for n in client.get(f"{URL}/mine", headers=student.headers).json()["items"]] == [note["id"]]
    assert client.get(f"{URL}/{note['id']}", headers=other_student.headers).status_code == 404


def test_admin_upload_is_approved_immediately(client, admin, student):
    note = upload(client, admin).json()
    assert note["status"] == "approved"
    assert [n["id"] for n in client.get(URL, headers=student.headers).json()["items"]] == [note["id"]]


def test_moderation_flow(client, student, other_student, admin):
    note_id = upload(client, student).json()["id"]

    assert client.get(f"{URL}/admin/queue", headers=student.headers).status_code == 403
    queue = client.get(f"{URL}/admin/queue", headers=admin.headers).json()["items"]
    assert [n["id"] for n in queue] == [note_id]

    assert client.post(f"{URL}/{note_id}/approve", headers=student.headers).status_code == 403
    approved = client.post(f"{URL}/{note_id}/approve", headers=admin.headers).json()
    assert approved["status"] == "approved"
    assert approved["reviewed_at"].endswith("Z")
    assert client.get(f"{URL}/admin/queue", headers=admin.headers).json()["items"] == []
    assert client.get(f"{URL}/{note_id}", headers=other_student.headers).status_code == 200

    rejected = client.post(f"{URL}/{note_id}/reject", json={"reason": "Copyrighted"}, headers=admin.headers).json()
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "Copyrighted"
    assert client.get(f"{URL}/{note_id}", headers=other_student.headers).status_code == 404


def test_search(client, admin, student):
    upload(client, admin, title="Organic chemistry summary", course="chem301")
    upload(client, admin, title="Data structures", course="cs201")

    def titles(**params):
        return [n["title"] for n in client.get(URL, params=params, headers=student.headers).json()["items"]]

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
    note_id = upload(client, admin, name="essay.docx", content=docx_bytes()).json()["id"]
    link = client.post(f"{URL}/{note_id}/download-link", headers=admin.headers).json()["url"]
    assert client.get(link).headers["content-disposition"].startswith("attachment;")


def test_valid_upload_signatures(client, admin):
    samples = [
        ("notes.pdf", PDF),
        ("photo.png", b"\x89PNG\r\n\x1a\nfake png"),
        ("photo.jpg", b"\xff\xd8\xff\xe0fake jpg"),
        ("legacy.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1fake ole"),
        ("modern.docx", docx_bytes()),
        ("plain.txt", b"hello text"),
        ("readme.md", b"# Heading\n\nText"),
    ]
    for name, content in samples:
        res = upload(client, admin, name=name, content=content)
        assert res.status_code == 201, (name, res.text)


def test_rejects_bad_files(client, student):
    assert upload(client, student, name="virus.exe").status_code == 415
    assert upload(client, student, name="page.html").status_code == 415
    assert upload(client, student, name="no-extension").status_code == 415
    # Renaming a different file format doesn't pass the magic-byte checks.
    assert upload(client, student, name="fake.pdf", content=b"<html>not a pdf</html>").status_code == 415
    assert upload(client, student, name="fake.png", content=b"not a png").status_code == 415
    assert upload(client, student, name="fake.jpg", content=b"not a jpg").status_code == 415
    assert upload(client, student, name="fake.doc", content=b"not an ole document").status_code == 415
    assert upload(client, student, name="fake.docx", content=b"PK\x03\x04not actually a zip").status_code == 415
    assert upload(client, student, name="binary.txt", content=b"hello\x00world").status_code == 415
    assert upload(client, student, content=b"").status_code == 422
    too_big = b"x" * (get_settings().max_upload_mb * 1024 * 1024 + 1)
    assert upload(client, student, content=too_big).status_code == 413
    assert upload(client, student, title="   ").status_code == 422
    # Nothing half-written is left behind.
    assert stored_files() == []


def test_pagination(client, admin, student):
    ids = [
        upload(client, admin, title=f"Note {i}", course=f"CS10{i}").json()["id"]
        for i in range(5)
    ]

    first = client.get(URL, params={"page": 1, "page_size": 2}, headers=student.headers).json()
    assert first["total"] == 5
    assert first["page"] == 1
    assert first["page_size"] == 2
    assert first["pages"] == 3
    assert len(first["items"]) == 2
    assert [n["id"] for n in first["items"]] == [ids[-1], ids[-2]]

    last = client.get(URL, params={"page": 3, "page_size": 2}, headers=student.headers).json()
    assert [n["id"] for n in last["items"]] == [ids[0]]

    filtered = client.get(URL, params={"q": "Note 1", "page_size": 2}, headers=student.headers).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["id"] == ids[1]

    mine = client.get(f"{URL}/mine", params={"page_size": 2}, headers=admin.headers).json()
    assert mine["total"] == 5 and len(mine["items"]) == 2

    queue = client.get(
        f"{URL}/admin/queue",
        params={"status": "approved", "page": 2, "page_size": 2},
        headers=admin.headers,
    ).json()
    assert queue["total"] == 5 and queue["pages"] == 3 and len(queue["items"]) == 2

    assert client.get(URL, params={"page": 0}, headers=student.headers).status_code == 422
    assert client.get(URL, params={"page_size": 101}, headers=student.headers).status_code == 422
    assert client.get(URL, params={"page_size": 0}, headers=student.headers).status_code == 422


def test_orphan_upload_cleanup(client, admin):
    from app.database import SessionLocal
    from app.uploads import cleanup_orphan_uploads

    upload_dir = get_settings().upload_path
    upload(client, admin)
    kept = next(upload_dir.iterdir())
    fresh = upload_dir / "fresh.pdf"
    fresh.write_bytes(PDF)
    orphan = upload_dir / "orphan.pdf"
    orphan.write_bytes(PDF)
    old_time = time.time() - 7200
    os.utime(orphan, (old_time, old_time))

    with SessionLocal() as db:
        # Old orphan is removed, but a file inside the grace period is kept.
        assert cleanup_orphan_uploads(db, upload_dir, min_age_seconds=3600) == [orphan]
    assert not orphan.exists() and fresh.exists() and kept.exists()

    with SessionLocal() as db:
        assert cleanup_orphan_uploads(db, upload_dir, min_age_seconds=0) == [fresh]
    assert not fresh.exists()
    assert kept.exists()


def test_path_tricks_in_filename_are_neutralised(client, admin):
    note = upload(client, admin, name="..\\..\\evil/../../notes.pdf").json()
    assert note["file_name"] == "notes.pdf"
    stored = stored_files()
    assert len(stored) == 1
    assert stored[0] != "notes.pdf" and stored[0].endswith(".pdf")


def test_owner_can_edit_pending_note(client, student, other_student, admin):
    note = upload(client, student, title="Draft title", course="cs101").json()
    res = client.patch(
        f"{URL}/{note['id']}",
        json={"title": "  Final title  ", "course": " cs202 ", "description": "  Updated notes  "},
        headers=student.headers,
    )
    assert res.status_code == 200
    edited = res.json()
    assert edited["title"] == "Final title"
    assert edited["course"] == "CS202"
    assert edited["description"] == "Updated notes"
    assert edited["status"] == "pending"
    assert edited["file_name"] == "notes.pdf"
    assert edited["file_size"] == len(PDF)

    # Partial updates keep other fields; an explicit null clears description.
    partial = client.patch(f"{URL}/{note['id']}", json={"title": "Renamed"}, headers=student.headers).json()
    assert partial["title"] == "Renamed"
    assert partial["course"] == "CS202" and partial["description"] == "Updated notes"
    cleared = client.patch(f"{URL}/{note['id']}", json={"description": None}, headers=student.headers).json()
    assert cleared["description"] is None

    # Other users (even admins) can't edit it; pending notes stay hidden.
    assert client.patch(f"{URL}/{note['id']}", json={"title": "Hack"}, headers=other_student.headers).status_code == 404
    assert client.patch(f"{URL}/{note['id']}", json={"title": "Hack"}, headers=admin.headers).status_code == 403

    # Required fields can't be null or blank.
    assert client.patch(f"{URL}/{note['id']}", json={"title": None}, headers=student.headers).status_code == 422
    assert client.patch(f"{URL}/{note['id']}", json={"course": "  "}, headers=student.headers).status_code == 422
    assert client.patch(f"{URL}/{note['id']}", json={"course": None}, headers=student.headers).status_code == 422

    # Approved, rejected and admin-auto-approved notes are not editable.
    approved = upload(client, student, title="Approved draft").json()
    client.post(f"{URL}/{approved['id']}/approve", headers=admin.headers)
    assert client.patch(f"{URL}/{approved['id']}", json={"title": "Late edit"}, headers=student.headers).status_code == 409
    rejected = upload(client, student, title="Rejected draft").json()
    client.post(f"{URL}/{rejected['id']}/reject", json={"reason": "Off-topic"}, headers=admin.headers)
    assert client.patch(f"{URL}/{rejected['id']}", json={"title": "Late edit"}, headers=student.headers).status_code == 409
    published = upload(client, admin).json()
    assert client.patch(f"{URL}/{published['id']}", json={"title": "Edit"}, headers=admin.headers).status_code == 409


def test_delete(client, student, other_student, admin):
    own = upload(client, student).json()["id"]
    approved = upload(client, admin).json()["id"]

    assert client.delete(f"{URL}/{approved}", headers=student.headers).status_code == 403
    assert client.delete(f"{URL}/{own}", headers=other_student.headers).status_code == 404
    assert client.delete(f"{URL}/{own}", headers=student.headers).status_code == 204
    assert client.delete(f"{URL}/{approved}", headers=admin.headers).status_code == 204
    assert stored_files() == []
