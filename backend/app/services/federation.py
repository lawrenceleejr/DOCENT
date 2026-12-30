# DOCENT — Distributed Outreach & Community Engagement Network Tracker
# Copyright (C) 2026 Lawrence Lee
# Licensed under the GNU General Public License v3.0 or later. See LICENSE.
"""Consuming siblings: fetch a peer's published feed and cache it locally.

Scheduled syncs are incremental (only rows changed since a high-water mark) and
paged, so arbitrarily large peers sync fully and cheaply. A periodic full
reconcile (and every manual sync) re-fetches everything and prunes rows the peer
no longer publishes — that's how remote deletions/unpublishes propagate. Failing
peers back off exponentially (never more often than their interval).
"""
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import FederatedActivity, FederationInterval, FederationPeer
from app.schemas import MAX_PEOPLE_REACHED, normalize_tags

MAX_INT32 = 2_147_483_647

USER_AGENT = "DOCENT-outreach-tracker/0.1 (+https://github.com/lawrenceleejr/docent)"

INTERVAL_DELTA = {
    FederationInterval.hour: timedelta(hours=1),
    FederationInterval.day: timedelta(days=1),
    FederationInterval.week: timedelta(weeks=1),
}

FETCH_TIMEOUT = 30
PAGE_SIZE = 1000
MAX_PAGES = 50  # safety backstop: at most 50k rows/sync
# Re-fetch everything (and prune) at least this often, to catch remote deletions.
FULL_RECONCILE_INTERVAL = timedelta(days=1)
# Overlap the incremental cursor slightly so a row updated during the previous
# fetch isn't skipped; dedup by uid makes the re-fetch harmless.
CURSOR_OVERLAP = timedelta(minutes=1)
BACKOFF_CAP = timedelta(days=7)


def interval_delta(interval: FederationInterval) -> timedelta:
    return INTERVAL_DELTA[interval]


def _aware(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def effective_delay(peer: FederationPeer) -> timedelta:
    """Normal interval when healthy; exponential backoff when failing (always
    >= the interval, capped)."""
    base = interval_delta(peer.interval)
    failures = peer.consecutive_failures or 0
    if failures > 0:
        backoff = base * (2 ** min(failures, 6))
        return min(backoff, BACKOFF_CAP)
    return base


def due(peer: FederationPeer, now: datetime) -> bool:
    if not peer.enabled:
        return False
    last = _aware(peer.last_synced_at)
    if last is None:
        return True
    return now - last >= effective_delay(peer)


def due_peers(db: Session, now: datetime) -> list[FederationPeer]:
    peers = db.scalars(select(FederationPeer).where(FederationPeer.enabled.is_(True))).all()
    return [p for p in peers if due(p, now)]


def _with_params(feed_url: str, extra: dict[str, Any]) -> str:
    """Merge `extra` query params INTO the feed URL, preserving its existing
    query string (which carries the auth token). httpx's `params=` argument
    REPLACES the query string rather than merging, so we must build the URL
    ourselves or the token is dropped and the peer answers 403."""
    parts = urlsplit(feed_url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    query.extend((k, str(v)) for k, v in extra.items())
    return urlunsplit(parts._replace(query=urlencode(query)))


def fetch_page(
    feed_url: str, *, updated_since: datetime | None, offset: int
) -> dict[str, Any]:
    """GET one page of a peer's feed (status=all). Raises httpx.HTTPError."""
    verify = os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE") or True
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    params: dict[str, Any] = {"status": "all", "limit": PAGE_SIZE, "offset": offset}
    if updated_since is not None:
        params["updated_since"] = updated_since.isoformat()
    url = _with_params(feed_url, params)
    with httpx.Client(
        verify=verify, trust_env=True, timeout=FETCH_TIMEOUT, headers=headers
    ) as client:
        response = client.get(url)
    response.raise_for_status()
    return response.json()


def mask_feed_token(text: str) -> str:
    """Hide the token in a feed URL (or any text containing one) for display."""
    return re.sub(r"(token=)[^&\s'\"]+", r"\1•••", text)


def fetch_peer(feed_url: str, *, updated_since: datetime | None = None) -> dict[str, Any]:
    """Page through a peer's feed, returning a single merged envelope."""
    activities: list[dict[str, Any]] = []
    envelope: dict[str, Any] = {}
    for page in range(MAX_PAGES):
        envelope = fetch_page(feed_url, updated_since=updated_since, offset=page * PAGE_SIZE)
        batch = envelope.get("activities") or []
        activities.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
    envelope["activities"] = activities
    return envelope


def check_feed(feed_url: str) -> None:
    """Raise ValueError, with a reason fit to show, unless this URL serves a feed."""
    try:
        envelope = fetch_page(feed_url, updated_since=None, offset=0)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code == 403:
            raise ValueError("the sibling refused this URL's token (HTTP 403)") from exc
        raise ValueError(f"the sibling answered HTTP {code}") from exc
    except ValueError as exc:  # not JSON
        raise ValueError("this address isn't a DOCENT feed") from exc
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise ValueError(mask_feed_token(str(exc))[:500]) from exc
    # A full sync drops whatever the feed doesn't list, so an unrelated JSON
    # page must not pass for a feed with no activities.
    if not isinstance(envelope, dict) or not isinstance(envelope.get("activities"), list):
        raise ValueError("this address isn't a DOCENT feed")


def _clean_contributors(raw: Any) -> list[dict[str, Any]]:
    """Keep only well-formed {name, orcid} entries from a peer's feed (#9)."""
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return out
    for c in raw[:50]:
        if isinstance(c, dict) and c.get("name"):
            orcid = c.get("orcid")
            out.append({"name": str(c["name"])[:255], "orcid": str(orcid) if orcid else None})
    return out


def _clean_tags(raw: Any) -> list[str]:
    """Normalize a peer's tags list the same way local tags are (#31); anything
    that isn't a list is treated as no tags (older feeds omit the field)."""
    return normalize_tags(raw) if isinstance(raw, list) else []


def _text(raw: Any, limit: int) -> str | None:
    """A peer-supplied string trimmed to its column width (None if not text)."""
    if raw is None:
        return None
    if not isinstance(raw, (str, int, float)):
        return None
    return str(raw)[:limit] or None


def _coordinate(raw: Any, bound: float) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if -bound <= value <= bound else None


def _coerce_row(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Validate/normalize one feed activity; None if unusable.

    A peer is another server we don't control, so nothing here is trusted:
    every field is type-checked and trimmed to its column, and a row that
    can't be made sense of is skipped rather than failing the whole sync.
    """
    if not isinstance(raw, dict):
        return None
    remote_id = raw.get("remote_id")
    uid = raw.get("uid") or (str(remote_id) if remote_id is not None else None)
    if not uid or len(str(uid)) > 36:
        return None
    try:
        visit_date = date.fromisoformat(str(raw.get("visit_date")))
    except ValueError:
        return None
    try:
        remote_id = int(remote_id) if remote_id is not None else 0
    except (TypeError, ValueError):
        remote_id = 0
    if not 0 <= remote_id <= MAX_INT32:
        remote_id = 0
    status = raw.get("status") or "completed"
    if status not in ("completed", "planned"):
        status = "completed"
    try:
        people_reached = int(raw.get("people_reached") or 0)
    except (TypeError, ValueError):
        people_reached = 0
    people_reached = min(max(people_reached, 0), MAX_PEOPLE_REACHED)
    # The permalink is rendered as a link, so only a web address is kept.
    permalink = _text(raw.get("permalink"), 2000)
    if permalink and not permalink.lower().startswith(("http://", "https://")):
        permalink = None
    return {
        "remote_uid": str(uid),
        "remote_id": remote_id,
        "status": status,
        "visit_date": visit_date,
        "venue_name": _text(raw.get("venue_name"), 255),
        "venue_city": _text(raw.get("venue_city"), 255),
        "latitude": _coordinate(raw.get("latitude"), 90),
        "longitude": _coordinate(raw.get("longitude"), 180),
        "venue_type": _text(raw.get("venue_type"), 50),
        "event_type": _text(raw.get("event_type"), 50),
        "audience_level": _text(raw.get("audience_level"), 50),
        "person_name": _text(raw.get("person_name"), 255),
        "contributors": _clean_contributors(raw.get("contributors")),
        "tags": _clean_tags(raw.get("tags")),
        "people_reached": people_reached,
        "is_broadcast": bool(raw.get("is_broadcast", False)),
        "permalink": permalink,
    }


def upsert_activities(
    db: Session, peer: FederationPeer, envelope: dict[str, Any], *, prune: bool
) -> None:
    """Upsert the feed's rows keyed by (peer, remote_uid). When `prune`, also
    delete cached rows the peer no longer publishes (full-reconcile only)."""
    parsed = [r for r in (_coerce_row(x) for x in envelope.get("activities") or []) if r]
    # Per-sibling tag filter (#31): when set, only pull in this peer's events
    # whose tags overlap it. Non-matching rows are simply not cached, and on a
    # full reconcile they fall out of `seen` below and get pruned.
    wanted_tags = set(peer.tag_filter or [])
    if wanted_tags:
        parsed = [r for r in parsed if wanted_tags & set(r["tags"])]
    existing = {
        a.remote_uid: a
        for a in db.scalars(
            select(FederatedActivity).where(FederatedActivity.peer_id == peer.id)
        ).all()
    }
    now = datetime.now(timezone.utc)
    seen: set[str] = set()
    for row in parsed:
        seen.add(row["remote_uid"])
        current = existing.get(row["remote_uid"])
        if current is None:
            db.add(FederatedActivity(peer_id=peer.id, fetched_at=now, **row))
        else:
            for key, value in row.items():
                setattr(current, key, value)
            current.fetched_at = now
    if prune:
        stale = [uid for uid in existing if uid not in seen]
        if stale:
            db.execute(
                delete(FederatedActivity).where(
                    FederatedActivity.peer_id == peer.id,
                    FederatedActivity.remote_uid.in_(stale),
                )
            )


def sync_peer(
    db: Session, peer: FederationPeer, now: datetime | None = None, *, force_full: bool = False
) -> None:
    """Fetch a peer and refresh its cache, recording status/backoff state.

    Never raises for network/parse errors — they're recorded on the peer."""
    now = now or datetime.now(timezone.utc)
    last_full = _aware(peer.last_full_synced_at)
    do_full = (
        force_full
        or last_full is None
        or (now - last_full) >= FULL_RECONCILE_INTERVAL
    )
    updated_since = None if do_full else _aware(peer.last_updated_at)
    try:
        envelope = fetch_peer(peer.feed_url, updated_since=updated_since)
        upsert_activities(db, peer, envelope, prune=do_full)
        # The session has autoflush disabled, so flush the upserted rows before
        # recomputing activity_count below (otherwise the count sees zero).
        db.flush()

        # Advance the high-water mark to the server's feed timestamp (server
        # clock, consistent with row updated_at), with a small overlap.
        generated = envelope.get("generated_at")
        cursor: datetime | None = None
        if generated:
            try:
                cursor = datetime.fromisoformat(generated) - CURSOR_OVERLAP
            except ValueError:
                cursor = None
        if cursor is not None:
            peer.last_updated_at = cursor
        if do_full:
            peer.last_full_synced_at = now

        # Follow the sibling's own name, so a rename there shows up here.
        name = str(envelope.get("instance_name") or "").strip()
        if name:
            peer.label = name[:255]
        peer.activity_count = db.scalar(
            select(func.count())
            .select_from(FederatedActivity)
            .where(FederatedActivity.peer_id == peer.id)
        ) or 0
        peer.last_status = "ok"
        peer.last_error = None
        peer.consecutive_failures = 0
    except Exception as exc:  # noqa: BLE001 — record, don't crash the loop
        # Discard whatever the failed attempt left in the session; without this
        # a database error above poisons the commit below and the failure is
        # never recorded (so the peer would be retried every tick, forever).
        db.rollback()
        peer.last_status = "error"
        # httpx puts the full request URL — token included — in its messages.
        peer.last_error = mask_feed_token(str(exc))[:2000]
        peer.consecutive_failures = (peer.consecutive_failures or 0) + 1
    peer.last_synced_at = now
    db.commit()


def next_sync_at(peer: FederationPeer) -> datetime | None:
    """When this peer is next eligible to sync (None if never synced → due now)."""
    last = _aware(peer.last_synced_at)
    if last is None:
        return None
    return last + effective_delay(peer)


def has_enabled_peers(db: Session) -> bool:
    """True when at least one enabled sibling peer exists — used to hide the
    sibling controls on instances that have none (#6, #25)."""
    return bool(
        db.scalar(
            select(func.count())
            .select_from(FederationPeer)
            .where(FederationPeer.enabled.is_(True))
        )
    )


def federated_query(
    db: Session,
    *,
    status: str = "completed",
    date_from=None,
    date_to=None,
    venue_type: str | None = None,
    event_type: str | None = None,
):
    """Cached federated activities matching the filters. Returns
    (FederatedActivity, peer_label) pairs for enabled peers."""
    query = (
        select(FederatedActivity, FederationPeer.label)
        .join(FederationPeer, FederatedActivity.peer_id == FederationPeer.id)
        .where(FederationPeer.enabled.is_(True), FederatedActivity.status == status)
    )
    if date_from:
        query = query.where(FederatedActivity.visit_date >= date_from)
    if date_to:
        query = query.where(FederatedActivity.visit_date <= date_to)
    if venue_type:
        query = query.where(FederatedActivity.venue_type == venue_type)
    if event_type:
        query = query.where(FederatedActivity.event_type == event_type)
    return db.execute(query).all()
