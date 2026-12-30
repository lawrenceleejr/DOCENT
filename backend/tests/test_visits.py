import time

import pytest

from tests.conftest import VISIT, create_venue, create_visit, register


def test_create_and_get_visit(client):
    register(client)
    venue = create_venue(client)
    visit = create_visit(
        client,
        venue["id"],
        contact_name="Ms. Rivera",
        contact_email="rivera@school.example",
        rating=5,
        reflection="Great questions from the kids.",
    )
    assert visit["venue"]["name"] == "Lincoln Elementary"
    assert visit["author"]["name"] == "Test User"
    assert visit["rating"] == 5

    fetched = client.get(f"/api/visits/{visit['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["contact_name"] == "Ms. Rivera"


def test_venue_dedupe_conflict(client):
    register(client)
    create_venue(client)
    response = client.post(
        "/api/venues",
        json={"name": "Lincoln Elementary", "venue_type": "elementary_school", "city": "Knoxville"},
    )
    assert response.status_code == 409


def test_visit_requires_auth(client):
    response = client.get("/api/visits")
    assert response.status_code == 401


def test_filters_and_pagination(client):
    register(client)
    school = create_venue(client)
    college = create_venue(
        client, name="Pellissippi State", venue_type="community_college"
    )
    for day in ("2026-01-10", "2026-02-10", "2026-03-10"):
        create_visit(client, school["id"], visit_date=day)
    create_visit(
        client,
        college["id"],
        visit_date="2026-03-20",
        audience_level="community_college",
        people_reached=80,
    )

    all_visits = client.get("/api/visits").json()
    assert all_visits["total"] == 4

    march = client.get(
        "/api/visits", params={"date_from": "2026-03-01", "date_to": "2026-03-31"}
    ).json()
    assert march["total"] == 2

    by_type = client.get("/api/visits", params={"venue_type": "community_college"}).json()
    assert by_type["total"] == 1
    assert by_type["items"][0]["venue"]["name"] == "Pellissippi State"

    paged = client.get("/api/visits", params={"page": 2, "page_size": 3}).json()
    assert paged["total"] == 4
    assert len(paged["items"]) == 1

    sorted_asc = client.get("/api/visits", params={"sort": "visit_date"}).json()
    dates = [item["visit_date"] for item in sorted_asc["items"]]
    assert dates == sorted(dates)


def test_only_author_or_admin_can_modify(client, make_client):
    register(client, email="admin@example.com")  # first user = admin
    author = make_client()
    register(author, email="author@example.com")
    stranger = make_client()
    register(stranger, email="stranger@example.com")

    venue = create_venue(author)
    visit = create_visit(author, venue["id"])

    denied = stranger.patch(f"/api/visits/{visit['id']}", json={"title": "Hijacked"})
    assert denied.status_code == 403
    assert stranger.delete(f"/api/visits/{visit['id']}").status_code == 403

    by_author = author.patch(f"/api/visits/{visit['id']}", json={"people_reached": 42})
    assert by_author.status_code == 200
    assert by_author.json()["people_reached"] == 42

    by_admin = client.patch(f"/api/visits/{visit['id']}", json={"title": "Fixed title"})
    assert by_admin.status_code == 200

    assert author.delete(f"/api/visits/{visit['id']}").status_code == 204
    assert client.get(f"/api/visits/{visit['id']}").status_code == 404


def test_csv_export(client):
    register(client)
    venue = create_venue(client)
    create_visit(client, venue["id"], visit_date="2026-01-05")
    create_visit(client, venue["id"], visit_date="2026-02-05", people_reached=55)

    response = client.get("/api/visits/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    lines = response.text.strip().splitlines()
    assert len(lines) == 3  # header + 2 rows
    assert lines[0].startswith("date,start_time,status,title,event_type")

    filtered = client.get("/api/visits/export.csv", params={"date_from": "2026-02-01"})
    assert len(filtered.text.strip().splitlines()) == 2


def test_venue_detail_counts(client):
    register(client)
    venue = create_venue(client)
    create_visit(client, venue["id"], visit_date="2026-01-05")
    create_visit(client, venue["id"], visit_date="2026-04-05")

    detail = client.get(f"/api/venues/{venue['id']}").json()
    assert detail["visit_count"] == 2
    assert detail["last_visit_date"] == "2026-04-05"


def test_host_fields_roundtrip(client):
    register(client)
    venue = create_venue(client)
    visit = create_visit(
        client,
        venue["id"],
        contact_name="Dr. Patel",
        host_role="STEM coordinator",
        host_relationship="former_student",
        host_relationship_detail="did her PhD in our group",
        contact_email="patel@school.example",
        host_notes="Met at the 2024 outreach fair; keen on annual visits.",
    )
    assert visit["host_role"] == "STEM coordinator"
    assert visit["host_relationship"] == "former_student"
    assert visit["host_relationship_detail"] == "did her PhD in our group"
    assert visit["host_notes"].startswith("Met at the 2024")

    fetched = client.get(f"/api/visits/{visit['id']}").json()
    assert fetched["contact_name"] == "Dr. Patel"
    assert fetched["host_relationship"] == "former_student"

    # Invalid relationship value is rejected.
    bad = client.post(
        "/api/visits",
        json={
            "venue_id": venue["id"], "visit_date": "2026-03-14",
            "event_type": "classroom_visit", "title": "Bad host",
            "people_reached": 10, "audience_level": "elementary",
            "host_relationship": "buddy",
        },
    )
    assert bad.status_code == 422


def test_host_relationship_breakdown(client):
    register(client)
    venue = create_venue(client)
    create_visit(client, venue["id"], host_relationship="teacher_faculty")
    create_visit(client, venue["id"], host_relationship="teacher_faculty")
    create_visit(client, venue["id"], host_relationship="alumnus")
    create_visit(client, venue["id"])  # no relationship -> excluded

    rows = {
        r["key"]: r["visits"]
        for r in client.get(
            "/api/stats/breakdown", params={"by": "host_relationship"}
        ).json()
    }
    assert rows == {"teacher_faculty": 2, "alumnus": 1}


def test_visit_keyword_search(client):
    register(client)
    venue = create_venue(client)
    create_visit(client, venue["id"], title="Liquid nitrogen demos")
    create_visit(
        client, venue["id"], title="Coding workshop",
        description="Taught Python basics",
    )
    create_visit(
        client, venue["id"], title="Career day",
        reflection="Great turnout, want to bring a telescope next time",
    )

    assert client.get("/api/visits", params={"q": "nitrogen"}).json()["total"] == 1
    assert client.get("/api/visits", params={"q": "python"}).json()["total"] == 1
    assert client.get("/api/visits", params={"q": "telescope"}).json()["total"] == 1
    assert client.get("/api/visits", params={"q": "nonexistent"}).json()["total"] == 0


def test_people_reached_cap(client):
    register(client)
    venue = create_venue(client)
    # Large-scale media reach (up to 500M) is allowed now (#41).
    ok = client.post(
        "/api/visits",
        json={
            "venue_id": venue["id"], "visit_date": "2026-03-14",
            "event_type": "classroom_visit", "title": "Viral video",
            "people_reached": 500_000_000, "audience_level": "general_public",
        },
    )
    assert ok.status_code == 201
    too_many = client.post(
        "/api/visits",
        json={
            "venue_id": venue["id"], "visit_date": "2026-03-14",
            "event_type": "classroom_visit", "title": "Typo event",
            "people_reached": 500_000_001, "audience_level": "elementary",
        },
    )
    assert too_many.status_code == 422


def test_venue_delete(client, make_client):
    register(client, email="admin@example.com")  # admin
    creator = make_client()
    register(creator, email="creator@example.com")
    stranger = make_client()
    register(stranger, email="stranger@example.com")

    venue = create_venue(creator, name="Deletable Hall", city="Nowhere")

    # A stranger cannot delete someone else's venue.
    assert stranger.delete(f"/api/venues/{venue['id']}").status_code == 403

    # A venue with events attached CAN now be deleted — the events go with it.
    visit = create_visit(creator, venue["id"])
    assert creator.delete(f"/api/venues/{venue['id']}").status_code == 204
    assert creator.get(f"/api/venues/{venue['id']}").status_code == 404
    # The attached event was deleted too (no dangling FK).
    assert creator.get(f"/api/visits/{visit['id']}").status_code == 404

    # An empty venue can still be deleted by its creator.
    empty = create_venue(creator, name="Empty Hall", city="Nowhere")
    assert creator.delete(f"/api/venues/{empty['id']}").status_code == 204
    assert creator.get(f"/api/venues/{empty['id']}").status_code == 404


def test_delete_venue_removes_other_users_events(client, make_client):
    """Deleting a venue cascades to events other communicators logged there —
    the admin/creator/visitor doing the delete takes everything with it."""
    register(client, email="admin@example.com")  # admin (first user)
    other = make_client()
    register(other, email="other@example.com")

    venue = create_venue(client, name="Shared Auditorium", city="Townsville")
    mine = create_visit(client, venue["id"], title="Mine")
    theirs = create_visit(other, venue["id"], title="Theirs")

    # Admin deletes the venue; both events are removed.
    assert client.delete(f"/api/venues/{venue['id']}").status_code == 204
    assert client.get(f"/api/visits/{mine['id']}").status_code == 404
    assert client.get(f"/api/visits/{theirs['id']}").status_code == 404


def test_venue_edit_by_visitor(client, make_client):
    register(client, email="admin@example.com")  # admin
    creator = make_client()
    register(creator, email="creator@example.com")
    visitor = make_client()
    register(visitor, email="visitor@example.com")
    stranger = make_client()
    register(stranger, email="stranger@example.com")

    venue = create_venue(creator, name="Shared Venue", city="Town")

    # Someone with no connection to the venue still can't edit it.
    assert (
        stranger.patch(f"/api/venues/{venue['id']}", json={"name": "Nope"}).status_code == 403
    )

    # Logging a visit there grants stewardship of the venue (#19).
    create_visit(visitor, venue["id"])
    edited = visitor.patch(f"/api/venues/{venue['id']}", json={"name": "Renamed by Visitor"})
    assert edited.status_code == 200
    assert edited.json()["name"] == "Renamed by Visitor"


def test_venue_edit_by_future_scheduler(client, make_client):
    register(client, email="admin@example.com")
    creator = make_client()
    register(creator, email="creator@example.com")
    scheduler = make_client()
    register(scheduler, email="scheduler@example.com")

    venue = create_venue(creator, name="Planned Venue", city="Town")
    # A future *planned* visit counts too, not just completed ones (#19).
    create_visit(scheduler, venue["id"], status="planned", visit_date="2027-05-01")
    edited = scheduler.patch(f"/api/venues/{venue['id']}", json={"name": "By Scheduler"})
    assert edited.status_code == 200


def test_venue_visitor_passes_delete_permission(client, make_client):
    register(client, email="admin@example.com")
    creator = make_client()
    register(creator, email="creator@example.com")
    visitor = make_client()
    register(visitor, email="visitor@example.com")

    venue = create_venue(creator, name="Visitor Delete", city="Town")
    create_visit(visitor, venue["id"])

    # Logging a visit there grants stewardship, and a venue with events can now
    # be deleted (the events go with it), so the visitor's delete succeeds.
    assert visitor.delete(f"/api/venues/{venue['id']}").status_code == 204
    assert visitor.get(f"/api/venues/{venue['id']}").status_code == 404


def test_venue_list_includes_visit_count(client):
    register(client)
    venue = create_venue(client)
    create_visit(client, venue["id"])
    create_visit(client, venue["id"])
    empty = create_venue(client, name="Quiet Library", venue_type="library", city="Elsewhere")

    by_id = {v["id"]: v for v in client.get("/api/venues").json()["items"]}
    assert by_id[venue["id"]]["visit_count"] == 2
    assert by_id[empty["id"]]["visit_count"] == 0


def test_admin_reset_password(client, make_client):
    register(client, email="admin@example.com")  # admin
    target = make_client()
    user_id = register(target, email="forgetful@example.com", password="password123").json()["id"]

    result = client.post(f"/api/admin/users/{user_id}/reset-password")
    assert result.status_code == 200
    temp = result.json()["temporary_password"]
    assert temp

    # Old password no longer works; the temporary one does.
    assert target.post(
        "/api/auth/login",
        json={"email": "forgetful@example.com", "password": "password123"},
    ).status_code == 401
    assert target.post(
        "/api/auth/login",
        json={"email": "forgetful@example.com", "password": temp},
    ).status_code == 200


def test_non_admin_cannot_reset_password(client, make_client):
    register(client, email="admin@example.com")
    other = make_client()
    uid = register(other, email="other@example.com").json()["id"]
    assert other.post(f"/api/admin/users/{uid}/reset-password").status_code == 403


def test_venue_search(client):
    register(client)
    create_venue(client)
    create_venue(client, name="Museum of Science", venue_type="museum", city="Oak Ridge")

    hits = client.get("/api/venues", params={"q": "museum"}).json()
    assert hits["total"] == 1
    hits = client.get("/api/venues", params={"q": "knox"}).json()
    assert hits["total"] == 1
    assert hits["items"][0]["name"] == "Lincoln Elementary"


def test_visit_language(client):
    register(client)
    venue = create_venue(client)

    visit = create_visit(client, venue["id"], language="Spanish")
    assert visit["language"] == "Spanish"
    fetched = client.get(f"/api/visits/{visit['id']}").json()
    assert fetched["language"] == "Spanish"

    # Not in the central list -> rejected.
    bad = client.post(
        "/api/visits",
        json={
            "venue_id": venue["id"], "visit_date": "2026-03-14",
            "event_type": "classroom_visit", "title": "Bad language",
            "people_reached": 10, "audience_level": "elementary",
            "language": "Klingon",
        },
    )
    assert bad.status_code == 422

    # Blank clears it rather than raising.
    no_lang = create_visit(client, venue["id"], language="")
    assert no_lang["language"] is None

    # Filtering by language.
    create_visit(client, venue["id"], language="French")
    matches = client.get("/api/visits", params={"language": "Spanish"}).json()
    assert matches["total"] == 1
    assert matches["items"][0]["id"] == visit["id"]

    # PATCH can update and clear it.
    updated = client.patch(
        f"/api/visits/{visit['id']}", json={"language": "French"}
    ).json()
    assert updated["language"] == "French"
    cleared = client.patch(f"/api/visits/{visit['id']}", json={"language": None}).json()
    assert cleared["language"] is None


def test_visit_language_in_csv_export(client):
    register(client)
    venue = create_venue(client)
    create_visit(client, venue["id"], language="Vietnamese")

    csv_text = client.get("/api/visits/export.csv").text
    header, row = csv_text.splitlines()[0], csv_text.splitlines()[1]
    assert "language" in header.split(",")
    assert "Vietnamese" in row


def test_visit_co_presenters_resolve_with_orcid(client, make_client):
    register(client, email="ada@example.com", name="Ada")
    ben = make_client()
    ben_id = register(ben, email="ben@example.com", name="Ben").json()["id"]
    ben.patch("/api/users/me", json={"orcid": "0000-0001-5109-3700"})

    venue = create_venue(client)
    v = create_visit(client, venue["id"], co_presenter_user_ids=[ben_id])
    detail = client.get(f"/api/visits/{v['id']}").json()
    assert [c["name"] for c in detail["co_presenters"]] == ["Ben"]
    assert detail["co_presenters"][0]["orcid"] == "0000-0001-5109-3700"


def test_user_search_for_co_presenters(client, make_client):
    register(client, email="ada@example.com", name="Ada Alvarez")
    other = make_client()
    register(other, email="ben@example.com", name="Ben Okafor")

    assert client.get("/api/users/search").json() == []  # blank query -> nothing
    res = client.get("/api/users/search", params={"q": "okafor"}).json()
    assert [u["name"] for u in res] == ["Ben Okafor"]
    # Excludes the searcher themselves.
    assert client.get("/api/users/search", params={"q": "alvarez"}).json() == []


def test_visit_search_matches_people(client):
    """The visits search box also matches the people involved — the communicator
    (author), the host, and free-text additional presenters — not just the
    title/notes (#13)."""
    register(client, name="Dana Communicator")
    venue = create_venue(client)
    create_visit(
        client, venue["id"], title="Plain title",
        contact_name="Hank Host", additional_presenters="Iris Presenter",
    )
    assert client.get("/api/visits", params={"q": "dana"}).json()["total"] == 1
    assert client.get("/api/visits", params={"q": "Hank"}).json()["total"] == 1
    assert client.get("/api/visits", params={"q": "Iris"}).json()["total"] == 1
    assert client.get("/api/visits", params={"q": "nobody-here"}).json()["total"] == 0


def test_venue_url_and_online_type(client):
    register(client)
    # An online venue: a YouTube channel identified by its URL, no coordinates.
    venue = create_venue(
        client,
        name="Fermilab Outreach",
        venue_type="youtube_channel",
        city=None,
        url="https://youtube.com/@fermilab",
    )
    assert venue["venue_type"] == "youtube_channel"
    assert venue["url"] == "https://youtube.com/@fermilab"

    fetched = client.get(f"/api/venues/{venue['id']}").json()
    assert fetched["url"] == "https://youtube.com/@fermilab"

    # URL is editable and clearable.
    updated = client.patch(
        f"/api/venues/{venue['id']}", json={"url": "https://youtube.com/@fermilabnew"}
    ).json()
    assert updated["url"] == "https://youtube.com/@fermilabnew"
    cleared = client.patch(f"/api/venues/{venue['id']}", json={"url": None}).json()
    assert cleared["url"] is None


def test_all_online_venue_types_accepted(client):
    register(client)
    for i, vt in enumerate(("youtube_channel", "podcast", "social_media", "blog")):
        v = create_venue(client, name=f"Online {vt}", venue_type=vt, city=f"c{i}")
        assert v["venue_type"] == vt


def test_venue_url_length_capped(client):
    register(client)
    r = client.post(
        "/api/venues",
        json={"name": "Too Long", "venue_type": "blog", "url": "https://x/" + "a" * 500},
    )
    assert r.status_code == 422


def test_reached_out_host_relationship(client):
    """The new 'reached_out' host relationship roundtrips (#40)."""
    register(client)
    venue = create_venue(client)
    v = create_visit(
        client,
        venue["id"],
        contact_name="Dr. Vance",
        host_relationship="reached_out",
        host_relationship_detail="emailed the department seminar organizer",
    )
    assert v["host_relationship"] == "reached_out"
    got = client.get(f"/api/visits/{v['id']}").json()
    assert got["host_relationship"] == "reached_out"


def test_audience_multi_select(client):
    """Audience is a multi-select: the scalar primary mirrors the first level,
    duplicates are dropped, and filtering matches any level (#42)."""
    register(client)
    venue = create_venue(client)
    v = create_visit(
        client,
        venue["id"],
        audience_level=None,
        audience_levels=["elementary", "middle_school", "elementary"],
    )
    assert v["audience_levels"] == ["elementary", "middle_school"]  # deduped, ordered
    assert v["audience_level"] == "elementary"  # primary == first

    got = client.get(f"/api/visits/{v['id']}").json()
    assert got["audience_levels"] == ["elementary", "middle_school"]

    # Filtering by a *secondary* level still surfaces the event.
    listed = client.get("/api/visits", params={"audience_level": "middle_school"}).json()
    assert any(it["id"] == v["id"] for it in listed["items"])
    # A level it doesn't target excludes it.
    other = client.get("/api/visits", params={"audience_level": "graduate"}).json()
    assert all(it["id"] != v["id"] for it in other["items"])

    # Updating the list re-syncs the primary.
    upd = client.patch(
        f"/api/visits/{v['id']}", json={"audience_levels": ["graduate", "educators"]}
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["audience_levels"] == ["graduate", "educators"]
    assert upd.json()["audience_level"] == "graduate"


def test_audience_at_least_one_required(client):
    """An empty audience multi-select is rejected (#42)."""
    register(client)
    venue = create_venue(client)
    resp = client.post(
        "/api/visits",
        json={
            "venue_id": venue["id"],
            "visit_date": "2026-03-14",
            "event_type": "classroom_visit",
            "title": "No audience",
            "people_reached": 10,
            "audience_levels": [],
        },
    )
    assert resp.status_code == 422, resp.text


def test_new_venue_types(client):
    """Restaurant/Bar and Concert Venue venue types are accepted (#53)."""
    register(client)
    for i, vt in enumerate(("restaurant_bar", "concert_venue")):
        v = create_venue(client, name=f"New Type Venue {i}", venue_type=vt)
        assert v["venue_type"] == vt
        got = client.get(f"/api/venues/{v['id']}").json()
        assert got["venue_type"] == vt


def test_laboratory_venue_type(client):
    """Laboratory (#60) can be saved, filtered by, broken down and mapped."""
    register(client)
    lab = create_venue(
        client, name="National Lab", venue_type="laboratory", latitude=35.93, longitude=-84.31
    )
    school = create_venue(client, name="A School", latitude=35.96, longitude=-83.92)
    create_visit(client, lab["id"], title="At the lab")
    create_visit(client, school["id"], title="At school")

    visits = client.get("/api/visits", params={"venue_type": "laboratory"}).json()
    assert [v["title"] for v in visits["items"]] == ["At the lab"]
    report = client.get("/api/reports/activities", params={"scope": "all", "format": "json"}).json()
    assert "Laboratory" in {row["label"] for row in report["analysis"]["by_venue_type"]}
    # The map has no institution type for labs; they sit under "other".
    points = client.get("/api/map/venues", params={"types": "other"}).json()
    assert [p["name"] for p in points] == ["National Lab"]


def test_link_categories_website_slides(client):
    """website/agenda and slides/materials link categories roundtrip, and links
    can be attached to a *planned* event (agenda exists before it happens)."""
    register(client)
    venue = create_venue(client)
    v = create_visit(
        client,
        venue["id"],
        status="planned",
        links=[
            {"url": "https://conf.example/agenda", "category": "website", "label": "Agenda"},
            {"url": "https://slides.example/deck", "category": "slides", "label": None},
        ],
    )
    cats = [lk["category"] for lk in v["links"]]
    assert cats == ["website", "slides"]  # not folded to "other"


def test_password_change_revokes_other_sessions(client):
    """Changing the password kills tokens issued before it; the changing
    session gets a fresh cookie and stays signed in."""
    register(client)
    old_token = client.cookies.get("docent_token")
    assert client.get("/api/auth/me").status_code == 200

    # Revocation compares whole seconds (JWT iat granularity): a change in the
    # same second as issuance is deliberately forgiven, so step past it.
    time.sleep(1.1)
    r = client.patch(
        "/api/users/me",
        json={"current_password": "password123", "new_password": "a-new-password-456"},
    )
    assert r.status_code == 200, r.text
    new_token = client.cookies.get("docent_token")
    assert new_token and new_token != old_token  # fresh cookie issued

    # The fresh session works…
    assert client.get("/api/auth/me").status_code == 200
    # …but the pre-change token is dead everywhere.
    client.cookies.set("docent_token", old_token)
    assert client.get("/api/auth/me").status_code == 401


def test_admin_password_reset_revokes_sessions(client):
    """An admin reset logs the target account out of existing sessions."""
    register(client)  # first user = admin
    admin_token = client.cookies.get("docent_token")
    register(client, email="target@example.com", name="Target")
    target_token = client.cookies.get("docent_token")

    # Target is signed in.
    assert client.get("/api/auth/me").status_code == 200

    # Same-second changes are forgiven by design (whole-second iat) — step past.
    time.sleep(1.1)
    # Admin resets the target's password.
    client.cookies.set("docent_token", admin_token)
    payload = client.get("/api/admin/users").json()
    items = payload["items"] if isinstance(payload, dict) and "items" in payload else payload
    target_id = next(u["id"] for u in items if u["email"] == "target@example.com")
    assert client.post(f"/api/admin/users/{target_id}/reset-password").status_code == 200

    # The target's old session is revoked; the admin's own is untouched.
    client.cookies.set("docent_token", target_token)
    assert client.get("/api/auth/me").status_code == 401
    client.cookies.set("docent_token", admin_token)
    assert client.get("/api/auth/me").status_code == 200


def test_admin_tag_rename_and_merge(client, make_client):
    """Renaming a tag rewrites every event; renaming onto an existing tag
    merges (deduped). Admin-only."""
    register(client)  # admin
    venue = create_venue(client)
    create_visit(client, venue["id"], tags=["nsf-career", "outreach"])
    create_visit(client, venue["id"], tags=["nsf career"])

    r = client.post(
        "/api/admin/tags/rename", json={"from_tag": "nsf career", "to_tag": "nsf-career"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["events_updated"] == 1

    counts = {row["tag"]: row["count"] for row in client.get("/api/admin/tags").json()}
    assert counts["nsf-career"] == 2 and "nsf career" not in counts

    # Merge within one array dedupes: ["nsf-career","outreach"] -> rename
    # outreach->nsf-career leaves a single "nsf-career".
    client.post("/api/admin/tags/rename", json={"from_tag": "outreach", "to_tag": "nsf-career"})
    counts = {row["tag"]: row["count"] for row in client.get("/api/admin/tags").json()}
    assert counts == {"nsf-career": 2}

    # Same-tag rename is rejected; non-admins are locked out.
    assert client.post(
        "/api/admin/tags/rename", json={"from_tag": "x", "to_tag": "X "}
    ).status_code == 400
    other = make_client()
    register(other, email="plain@example.com")
    assert other.get("/api/admin/tags").status_code == 403


def test_calendar_feed_token(client, make_client):
    """The signed feed URL serves the user's calendar without a cookie; a
    tampered token is rejected."""
    register(client)
    venue = create_venue(client)
    create_visit(client, venue["id"], status="planned", visit_date="2030-01-15")

    path = client.get("/api/users/me/calendar-feed").json()["path"]
    anon = make_client()  # no cookies
    r = anon.get(path)
    assert r.status_code == 200
    assert "BEGIN:VCALENDAR" in r.text and "Why the sky is blue" in r.text

    assert anon.get(path[:-4] + "beef").status_code == 401  # tampered signature
    assert anon.get("/api/visits/calendar.ics").status_code == 401  # no auth at all


def test_admin_setup_status(client):
    """The first-run checklist reflects instance state."""
    register(client)
    s = client.get("/api/admin/setup").json()
    assert s["first_event_logged"] is False and s["institutions_imported"] is False
    assert s["access_code_set"] is True  # tests run with an invite code configured
    assert s["time_zone_set"] is False
    client.patch("/api/admin/settings", json={"time_zone": "Europe/Stockholm"})
    assert client.get("/api/admin/setup").json()["time_zone_set"] is True

    venue = create_venue(client)
    create_visit(client, venue["id"])
    s = client.get("/api/admin/setup").json()
    assert s["first_event_logged"] is True


# --- Attributing an event to another communicator (admin-only) -------------
#
# An admin logs or CSV-imports a colleague's back-catalogue for them; the event
# has to end up owned by the colleague, not by the admin who typed it in.


def test_admin_creates_visit_for_another_communicator(client, make_client):
    register(client)  # first user bootstraps as admin
    colleague_client = make_client()
    colleague = register(
        colleague_client, email="colleague@example.com", name="Colleague"
    ).json()

    venue = create_venue(client)
    visit = create_visit(client, venue["id"], author_id=colleague["id"])

    # It belongs to the colleague — not the admin who imported it.
    assert visit["author"]["id"] == colleague["id"]
    assert visit["author"]["name"] == "Colleague"

    # And it really is theirs: it lists under their author filter, and they can
    # edit it as the author (no admin rights needed).
    mine = colleague_client.get("/api/visits", params={"author_id": colleague["id"]})
    assert [v["id"] for v in mine.json()["items"]] == [visit["id"]]
    assert colleague_client.patch(
        f"/api/visits/{visit['id']}", json={"people_reached": 99}
    ).status_code == 200


def test_non_admin_cannot_attribute_visit_to_someone_else(client, make_client):
    register(client)  # admin
    other = make_client()
    register(other, email="other@example.com", name="Other")
    third = make_client()
    third_user = register(third, email="third@example.com", name="Third").json()

    venue = create_venue(client)
    response = other.post(
        "/api/visits",
        json={**VISIT, "venue_id": venue["id"], "author_id": third_user["id"]},
    )
    assert response.status_code == 403


def test_naming_yourself_as_author_is_always_allowed(client, make_client):
    register(client)  # admin
    other = make_client()
    me = register(other, email="other@example.com", name="Other").json()

    venue = create_venue(client)
    visit = create_visit(other, venue["id"], author_id=me["id"])
    assert visit["author"]["id"] == me["id"]


def test_admin_cannot_attribute_to_unknown_or_deactivated_account(client, make_client):
    register(client)  # admin
    gone = make_client()
    gone_user = register(gone, email="gone@example.com", name="Gone").json()
    venue = create_venue(client)

    missing = client.post(
        "/api/visits", json={**VISIT, "venue_id": venue["id"], "author_id": 999_999}
    )
    assert missing.status_code == 404

    client.patch(f"/api/admin/users/{gone_user['id']}", json={"is_active": False})
    deactivated = client.post(
        "/api/visits",
        json={**VISIT, "venue_id": venue["id"], "author_id": gone_user["id"]},
    )
    assert deactivated.status_code == 404


def test_attributed_visit_counts_toward_the_colleagues_profile(client, make_client):
    """The point of the feature: an imported back-catalogue shows up in the
    colleague's own numbers, not the importing admin's."""
    register(client)  # admin
    colleague_client = make_client()
    colleague = register(
        colleague_client, email="colleague@example.com", name="Colleague"
    ).json()
    admin = client.get("/api/auth/me").json()
    venue = create_venue(client)
    create_visit(client, venue["id"], author_id=colleague["id"], people_reached=42)

    theirs = client.get(f"/api/users/{colleague['id']}/profile").json()
    assert theirs["total_visits"] == 1 and theirs["total_people_reached"] == 42

    mine = client.get(f"/api/users/{admin['id']}/profile").json()
    assert mine["total_visits"] == 0


@pytest.mark.parametrize("merged", [False, True])  # the SQL and the federated path sort alike
def test_same_day_events_sort_by_start_time(client, merged):
    register(client)
    venue = create_venue(client)
    for title, start in [("late", "15:00"), ("untimed", None), ("early", "09:00")]:
        create_visit(client, venue["id"], title=title, start_time=start)

    def titles(sort):
        params = {"sort": sort, "include_federated": merged}
        return [i["title"] for i in client.get("/api/visits", params=params).json()["items"]]

    assert titles("visit_date") == ["early", "late", "untimed"]
    assert titles("-visit_date") == ["late", "early", "untimed"]
