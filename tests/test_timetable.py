URL = "/api/timetable/events"

EVENT = {
    "title": "  Calculus lecture ",
    "start_time": "2026-09-07T09:00:00+01:00",
    "end_time": "2026-09-07T10:30:00+01:00",
    "recurrence_rule": "FREQ=WEEKLY;BYDAY=WE,MO",
    "color": "#22c55e",
    "location": "Room 101",
    "notes": "",
}


def test_create_list_get(client, student):
    created = client.post(URL, json=EVENT, headers=student.headers)
    assert created.status_code == 201
    body = created.json()
    assert body["title"] == "Calculus lecture"
    # Stored and returned in UTC.
    assert body["start_time"] == "2026-09-07T08:00:00Z"
    assert body["end_time"] == "2026-09-07T09:30:00Z"
    # Days are normalised into Monday-first order.
    assert body["recurrence_rule"] == "FREQ=WEEKLY;BYDAY=MO,WE"
    assert body["notes"] is None

    listed = client.get(URL, headers=student.headers).json()
    assert [e["id"] for e in listed] == [body["id"]]
    assert client.get(f"{URL}/{body['id']}", headers=student.headers).status_code == 200


def test_events_are_private(client, student, other_student):
    event_id = client.post(URL, json=EVENT, headers=student.headers).json()["id"]

    assert client.get(URL, headers=other_student.headers).json() == []
    assert client.get(f"{URL}/{event_id}", headers=other_student.headers).status_code == 404
    assert client.patch(f"{URL}/{event_id}", json={"title": "x"}, headers=other_student.headers).status_code == 404
    assert client.delete(f"{URL}/{event_id}", headers=other_student.headers).status_code == 404
    assert client.get(f"{URL}/{event_id}", headers=student.headers).status_code == 200


def test_create_validation(client, student):
    def post(**changes):
        return client.post(URL, json={**EVENT, **changes}, headers=student.headers)

    assert post(end_time=EVENT["start_time"]).status_code == 422
    assert post(title="   ").status_code == 422
    assert post(color="blue").status_code == 422
    assert post(recurrence_rule="FREQ=DAILY").status_code == 422
    assert post(recurrence_rule="FREQ=WEEKLY;BYDAY=MO,MO").status_code == 422
    assert post(recurrence_rule="FREQ=WEEKLY;BYDAY=XX").status_code == 422
    assert post(recurrence_rule="").json()["recurrence_rule"] is None


def test_partial_update(client, student):
    event_id = client.post(URL, json=EVENT, headers=student.headers).json()["id"]

    res = client.patch(f"{URL}/{event_id}", json={"title": "Moved", "location": None}, headers=student.headers)
    assert res.status_code == 200
    body = res.json()
    assert body["title"] == "Moved"
    assert body["location"] is None
    assert body["color"] == "#22c55e"  # untouched fields stay as they were


def test_update_validation(client, student):
    event_id = client.post(URL, json=EVENT, headers=student.headers).json()["id"]

    # end before the existing start
    res = client.patch(f"{URL}/{event_id}", json={"end_time": "2026-09-07T07:00:00Z"}, headers=student.headers)
    assert res.status_code == 422
    # required fields can't be cleared
    res = client.patch(f"{URL}/{event_id}", json={"title": None}, headers=student.headers)
    assert res.status_code == 422


def test_delete(client, student):
    event_id = client.post(URL, json=EVENT, headers=student.headers).json()["id"]
    assert client.delete(f"{URL}/{event_id}", headers=student.headers).status_code == 204
    assert client.get(f"{URL}/{event_id}", headers=student.headers).status_code == 404
