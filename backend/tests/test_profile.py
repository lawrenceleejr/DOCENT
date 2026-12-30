from tests.conftest import create_venue, create_visit, register


def test_add_school_creates_connection(client):
    register(client, email="admin@example.com", name="Ada Lovelace")
    venue = create_venue(client, name="Lincoln Elementary", city="Knoxville")

    r = client.post("/api/users/me/schools", json={"venue_id": venue["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["venue"]["id"] == venue["id"]

    listed = client.get("/api/users/me/schools").json()
    assert len(listed) == 1
    assert listed[0]["venue"]["name"] == "Lincoln Elementary"

    connections = client.get("/api/connections", params={"venue_id": venue["id"]}).json()
    assert len(connections) == 1
    assert connections[0]["name"] == "Ada Lovelace"
    assert connections[0]["relationship_type"] == "alumnus"


def test_add_school_reuses_existing_connection(client):
    register(client, email="admin@example.com", name="Ada Lovelace")
    venue = create_venue(client)
    # Someone already logged this exact person as a host contact.
    existing = client.post(
        "/api/connections",
        json={"venue_id": venue["id"], "name": "Ada Lovelace", "role": "PTA president"},
    ).json()

    r = client.post("/api/users/me/schools", json={"venue_id": venue["id"]})
    assert r.status_code == 201, r.text

    connections = client.get("/api/connections", params={"venue_id": venue["id"]}).json()
    assert len(connections) == 1
    assert connections[0]["id"] == existing["id"]
    assert connections[0]["role"] == "PTA president"  # untouched


def test_add_school_duplicate_conflicts(client):
    register(client, email="admin@example.com")
    venue = create_venue(client)
    client.post("/api/users/me/schools", json={"venue_id": venue["id"]})
    r = client.post("/api/users/me/schools", json={"venue_id": venue["id"]})
    assert r.status_code == 409


def test_add_school_unknown_venue_404(client):
    register(client, email="admin@example.com")
    r = client.post("/api/users/me/schools", json={"venue_id": 999999})
    assert r.status_code == 404


def test_remove_school_keeps_connection(client):
    register(client, email="admin@example.com", name="Ada Lovelace")
    venue = create_venue(client)
    school = client.post("/api/users/me/schools", json={"venue_id": venue["id"]}).json()

    r = client.delete(f"/api/users/me/schools/{school['id']}")
    assert r.status_code == 204
    assert client.get("/api/users/me/schools").json() == []

    connections = client.get("/api/connections", params={"venue_id": venue["id"]}).json()
    assert len(connections) == 1  # the standing connection survives


def test_cannot_remove_another_users_school(client, make_client):
    register(client, email="admin@example.com")
    other = make_client()
    register(other, email="other@example.com")
    venue = create_venue(client)
    school = other.post("/api/users/me/schools", json={"venue_id": venue["id"]}).json()

    assert client.delete(f"/api/users/me/schools/{school['id']}").status_code == 404


def test_languages_spoken_validation(client):
    register(client, email="admin@example.com")
    ok = client.patch("/api/users/me", json={"languages_spoken": ["Spanish", "French"]})
    assert ok.status_code == 200, ok.text
    assert sorted(ok.json()["languages_spoken"]) == ["French", "Spanish"]

    bad = client.patch("/api/users/me", json={"languages_spoken": ["Klingon"]})
    assert bad.status_code == 422


def test_directory_disabled_by_default(client, make_client):
    register(client, email="admin@example.com")  # admin can always see it
    assert client.get("/api/users/directory").status_code == 200

    other = make_client()
    register(other, email="member@example.com")
    assert other.get("/api/users/directory").status_code == 403


def test_directory_enabled_for_everyone(client, make_client):
    register(client, email="admin@example.com")
    client.patch("/api/admin/settings", json={"user_directory_visible": True})
    assert client.get("/api/auth/config").json()["user_directory_visible"] is True

    other = make_client()
    register(other, email="member@example.com")
    assert other.get("/api/users/directory").status_code == 200


def test_directory_filters(client, make_client):
    register(client, email="admin@example.com", name="Ada Lovelace")
    client.patch("/api/users/me", json={"languages_spoken": ["Spanish"]})
    venue = create_venue(client, name="Lincoln Elementary", city="Knoxville")
    client.post("/api/users/me/schools", json={"venue_id": venue["id"]})

    other = make_client()
    register(other, email="grace@example.com", name="Grace Hopper")
    other.patch("/api/users/me", json={"languages_spoken": ["French"]})

    by_language = client.get("/api/users/directory", params={"language": "Spanish"}).json()
    assert [u["name"] for u in by_language["items"]] == ["Ada Lovelace"]

    by_venue = client.get("/api/users/directory", params={"venue_id": venue["id"]}).json()
    assert [u["name"] for u in by_venue["items"]] == ["Ada Lovelace"]
    assert by_venue["items"][0]["schools"][0]["name"] == "Lincoln Elementary"

    by_q = client.get("/api/users/directory", params={"q": "grace"}).json()
    assert [u["name"] for u in by_q["items"]] == ["Grace Hopper"]

    # The directory never leaks email or account flags.
    assert "email" not in by_q["items"][0]


def test_directory_search_all_fields(client, make_client):
    """The free-text search spans every directory column, not just the name."""
    register(client, email="admin@example.com", name="Ada Lovelace")
    client.patch("/api/users/me", json={
        "affiliation": "University of Tennessee", "position": "Professor",
        "orcid": "0000-0002-1825-0097", "languages_spoken": ["Spanish"],
    })
    venue = create_venue(client, name="Lincoln Elementary", city="Knoxville")
    client.post("/api/users/me/schools", json={"venue_id": venue["id"]})

    other = make_client()
    register(other, email="grace@example.com", name="Grace Hopper")

    def names(**params):
        r = client.get("/api/users/directory", params=params)
        return [u["name"] for u in r.json()["items"]]

    assert names(q="tennessee") == ["Ada Lovelace"]       # affiliation
    assert names(q="professor") == ["Ada Lovelace"]       # position
    assert names(q="1825-0097") == ["Ada Lovelace"]       # orcid
    assert names(q="lincoln") == ["Ada Lovelace"]         # school name
    assert names(q="spanish") == ["Ada Lovelace"]         # language
    assert names(q="hopper") == ["Grace Hopper"]          # name still works


def test_directory_position_institution_filters_and_facets(client, make_client):
    register(client, email="admin@example.com", name="Ada Lovelace")
    client.patch("/api/users/me", json={
        "affiliation": "University of Tennessee", "position": "Professor",
    })
    other = make_client()
    register(other, email="grace@example.com", name="Grace Hopper")
    other.patch("/api/users/me", json={
        "affiliation": "Vanderbilt", "position": "PhD Student",
    })

    listing = client.get("/api/users/directory").json()
    # Facets carry every distinct value in the directory, for the multiselects.
    assert listing["positions"] == ["PhD Student", "Professor"]
    assert listing["institutions"] == ["University of Tennessee", "Vanderbilt"]

    by_position = client.get(
        "/api/users/directory", params={"position": ["Professor"]}
    ).json()
    assert [u["name"] for u in by_position["items"]] == ["Ada Lovelace"]

    # Multiselect: repeated params match any of the selected values.
    both = client.get(
        "/api/users/directory", params={"position": ["Professor", "PhD Student"]}
    ).json()
    assert {u["name"] for u in both["items"]} == {"Ada Lovelace", "Grace Hopper"}

    by_institution = client.get(
        "/api/users/directory", params={"institution": ["Vanderbilt"]}
    ).json()
    assert [u["name"] for u in by_institution["items"]] == ["Grace Hopper"]

    # Facets don't shrink when a filter is applied — the options stay complete.
    assert by_institution["positions"] == ["PhD Student", "Professor"]


def test_directory_sorting(client, make_client):
    register(client, email="admin@example.com", name="Ada Lovelace")
    client.patch("/api/users/me", json={"position": "Professor"})
    other = make_client()
    register(other, email="grace@example.com", name="Grace Hopper")
    other.patch("/api/users/me", json={"position": "Admiral"})
    third = make_client()
    register(third, email="brian@example.com", name="Brian Kernighan")  # no position

    def names(**params):
        return [u["name"] for u in client.get("/api/users/directory", params=params).json()["items"]]

    assert names() == ["Ada Lovelace", "Brian Kernighan", "Grace Hopper"]
    assert names(sort="-name") == ["Grace Hopper", "Brian Kernighan", "Ada Lovelace"]
    # Position sort keeps members without one last, in either direction.
    assert names(sort="position") == ["Grace Hopper", "Ada Lovelace", "Brian Kernighan"]
    assert names(sort="-position") == ["Ada Lovelace", "Grace Hopper", "Brian Kernighan"]
    # An unknown sort key falls back to the name order rather than erroring.
    assert names(sort="nonsense") == ["Ada Lovelace", "Brian Kernighan", "Grace Hopper"]


def test_admin_users_filters_and_schools(client, make_client):
    register(client, email="admin@example.com", name="Ada Lovelace")
    venue = create_venue(client, name="Lincoln Elementary", city="Knoxville")
    client.post("/api/users/me/schools", json={"venue_id": venue["id"]})
    client.patch("/api/users/me", json={"languages_spoken": ["Spanish"]})

    other = make_client()
    register(other, email="grace@example.com", name="Grace Hopper")

    admin_row = next(
        u for u in client.get("/api/admin/users").json()["items"] if u["email"] == "admin@example.com"
    )
    assert admin_row["languages_spoken"] == ["Spanish"]
    assert admin_row["schools"][0]["name"] == "Lincoln Elementary"

    by_venue = client.get("/api/admin/users", params={"venue_id": venue["id"]}).json()
    assert [u["email"] for u in by_venue["items"]] == ["admin@example.com"]

    by_language = client.get("/api/admin/users", params={"language": "Spanish"}).json()
    assert [u["email"] for u in by_language["items"]] == ["admin@example.com"]


def test_venue_merge_reassigns_schools_dedupes_collision(client, make_client):
    register(client, email="admin@example.com", name="Ada Lovelace")
    keep = create_venue(client, name="Lincoln Elementary", city="Knoxville")
    dup = create_venue(client, name="Lincoln Elem.", city="Knoxville")

    other = make_client()
    register(other, email="grace@example.com", name="Grace Hopper")
    # Grace attended the duplicate venue only -> should be reassigned.
    other.post("/api/users/me/schools", json={"venue_id": dup["id"]})
    # Ada attended both -> the dup-venue row should be dropped, not duplicated.
    client.post("/api/users/me/schools", json={"venue_id": keep["id"]})
    client.post("/api/users/me/schools", json={"venue_id": dup["id"]})

    r = client.post(f"/api/venues/{keep['id']}/merge", json={"from_ids": [dup["id"]]})
    assert r.status_code == 200, r.text

    grace_schools = other.get("/api/users/me/schools").json()
    assert [s["venue"]["id"] for s in grace_schools] == [keep["id"]]

    ada_schools = client.get("/api/users/me/schools").json()
    assert [s["venue"]["id"] for s in ada_schools] == [keep["id"]]  # not duplicated


def test_user_merge_reassigns_schools_dedupes_collision(client, make_client):
    admin = register(client, email="admin@example.com").json()
    venue_a = create_venue(client, name="Venue A")
    venue_b = create_venue(client, name="Venue B")

    other = make_client()
    dup = register(other, email="dup@example.com").json()
    other.post("/api/users/me/schools", json={"venue_id": venue_a["id"]})
    other.post("/api/users/me/schools", json={"venue_id": venue_b["id"]})
    # Admin already has venue_a -> that dup row should be dropped on merge.
    client.post("/api/users/me/schools", json={"venue_id": venue_a["id"]})

    r = client.post(f"/api/admin/users/{dup['id']}/merge", json={"into_id": admin["id"]})
    assert r.status_code == 200, r.text

    schools = {s["venue"]["id"] for s in client.get("/api/users/me/schools").json()}
    assert schools == {venue_a["id"], venue_b["id"]}


def test_profile_orcid_normalize_validate_and_clear(client):
    register(client, email="ada@example.com", name="Ada")

    # A full orcid.org URL is accepted and normalized to the dashed id.
    r = client.patch("/api/users/me", json={"orcid": "https://orcid.org/0000000218250097"})
    assert r.status_code == 200, r.text
    assert r.json()["orcid"] == "0000-0002-1825-0097"
    assert client.get("/api/auth/me").json()["orcid"] == "0000-0002-1825-0097"

    # A bare dashed id with a trailing checksum X is accepted.
    r = client.patch("/api/users/me", json={"orcid": "0000-0002-1825-009X"})
    assert r.status_code == 200
    assert r.json()["orcid"] == "0000-0002-1825-009X"

    # Garbage is rejected.
    assert client.patch("/api/users/me", json={"orcid": "not-an-orcid"}).status_code == 422

    # Sending an empty string clears it.
    r = client.patch("/api/users/me", json={"orcid": ""})
    assert r.status_code == 200
    assert r.json()["orcid"] is None


def test_user_profile_view(client, make_client):
    register(client, email="admin@example.com", name="Admin")  # admin
    client.patch("/api/admin/settings", json={"user_directory_visible": False})

    ada = make_client()
    ada_id = register(ada, email="ada@example.com", name="Ada", affiliation="Physics").json()["id"]
    ada.patch("/api/users/me", json={"orcid": "0000-0002-1825-0097"})
    venue = create_venue(ada)
    create_visit(ada, venue["id"], title="Star party", people_reached=40,
                 reflection="secret reflection", rating=5)

    # Admin can view Ada's profile + events; private fields never appear.
    prof = client.get(f"/api/users/{ada_id}/profile").json()
    assert prof["name"] == "Ada"
    assert prof["affiliation"] == "Physics"
    assert prof["orcid"] == "0000-0002-1825-0097"
    assert prof["total_visits"] == 1
    assert prof["total_people_reached"] == 40
    assert prof["visits"][0]["title"] == "Star party"
    assert "rating" not in prof["visits"][0]
    assert "reflection" not in prof["visits"][0]

    # A non-admin is blocked while the directory is disabled, allowed once on.
    other = make_client()
    register(other, email="other@example.com")
    assert other.get(f"/api/users/{ada_id}/profile").status_code == 403
    client.patch("/api/admin/settings", json={"user_directory_visible": True})
    assert other.get(f"/api/users/{ada_id}/profile").status_code == 200

    assert client.get("/api/users/99999/profile").status_code == 404


def test_profile_roles_roundtrip_and_clean(client, make_client):
    """Additional roles round-trip through the profile; blank rows and stray
    whitespace are cleaned, and they show on the member-directory profile (#22)."""
    register(client, email="admin@example.com", name="Admin")  # admin
    client.patch("/api/admin/settings", json={"user_directory_visible": True})

    ada = make_client()
    ada_id = register(
        ada, email="ada@example.com", name="Ada",
        position="Professor", affiliation="UTK Physics",
    ).json()["id"]

    r = ada.patch("/api/users/me", json={"roles": [
        {"title": "  Board Member  ", "organization": "  City Science Museum "},
        {"title": "Mentor", "organization": ""},
        {"title": "   ", "organization": "dropped — blank title"},
    ]})
    assert r.status_code == 200, r.text
    roles = r.json()["roles"]
    assert roles == [
        {"title": "Board Member", "organization": "City Science Museum"},
        {"title": "Mentor", "organization": None},
    ]
    # Persisted, and visible on the member-directory profile view.
    assert ada.get("/api/auth/me").json()["roles"] == roles
    assert client.get(f"/api/users/{ada_id}/profile").json()["roles"] == roles
    # Sending an empty list clears them.
    assert ada.patch("/api/users/me", json={"roles": []}).json()["roles"] == []


def test_meta_positions_and_institutions(client):
    """The autocomplete reference endpoints are public and merge a curated base
    list with values already in use (#22)."""
    assert "Professor" in client.get("/api/meta/positions").json()  # curated base

    register(
        client, email="pat@example.com", name="Pat",
        position="Planetarium Director", affiliation="Blue Ridge Observatory",
    )
    assert "Planetarium Director" in client.get("/api/meta/positions").json()
    assert "Blue Ridge Observatory" in client.get("/api/meta/institutions").json()


def test_time_format_instance_default_and_member_override(client, make_client):
    register(client)  # first user -> admin
    assert client.get("/api/auth/config").json()["time_format"] == "24h"
    assert client.get("/api/auth/me").json()["time_format"] is None

    saved = client.patch("/api/admin/settings", json={"time_format": "12h"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["time_format"] == "12h"
    assert client.get("/api/auth/config").json()["time_format"] == "12h"

    member = make_client()
    register(member, email="member@example.org")
    assert member.patch("/api/admin/settings", json={"time_format": "24h"}).status_code == 403
    assert member.patch("/api/users/me", json={"time_format": "24h"}).json()["time_format"] == "24h"
    # Saving something else leaves it alone; an explicit null follows the instance again.
    assert member.patch("/api/users/me", json={"name": "New"}).json()["time_format"] == "24h"
    assert member.patch("/api/users/me", json={"time_format": None}).json()["time_format"] is None

    assert member.patch("/api/users/me", json={"time_format": "am"}).status_code == 422
    assert client.patch("/api/admin/settings", json={"time_format": "am"}).status_code == 422


def test_date_format_and_time_zone_settings(client):
    register(client)
    config = client.get("/api/auth/config").json()
    assert (config["date_format"], config["time_zone"]) == ("YYYY-MM-DD", "")

    saved = client.patch(
        "/api/admin/settings",
        json={"date_format": "DD/MM/YYYY", "time_zone": "America/New_York"},
    ).json()
    assert (saved["date_format"], saved["time_zone"]) == ("DD/MM/YYYY", "America/New_York")
    config = client.get("/api/auth/config").json()
    assert (config["date_format"], config["time_zone"]) == ("DD/MM/YYYY", "America/New_York")

    for bad in ({"date_format": "D/M/Y"}, {"time_zone": "Mars/Olympus"}, {"time_zone": "../etc"}):
        assert client.patch("/api/admin/settings", json=bad).status_code == 422
    # The login chart groups by the community's day in SQL.
    assert client.get("/api/admin/login-history").status_code == 200


def test_today_is_the_communitys_day(client, monkeypatch):
    from datetime import datetime, timezone

    from app.services import settings
    from tests.conftest import create_venue, create_visit

    class LateEvening(datetime):
        @classmethod
        def now(cls, tz=None):  # 9 pm on Jan 9 in New York, already Jan 10 in UTC
            return datetime(2026, 1, 10, 2, 0, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(settings, "datetime", LateEvening)
    register(client)
    venue = create_venue(client, latitude=40.0, longitude=-74.0)
    create_visit(client, venue["id"], visit_date="2026-01-10", status="planned")

    def visited():
        return client.get("/api/map/venues").json()[0]["visited"]

    assert visited() is True  # no time zone yet: UTC
    client.patch("/api/admin/settings", json={"time_zone": "America/New_York"})
    assert visited() is False  # tomorrow's event hasn't happened
