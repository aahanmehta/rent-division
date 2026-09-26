import os
import re

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.models import House, Participant, Result


@pytest.fixture
def client(tmp_path):
    """A client on a scratch database.

    Defaults to a throwaway SQLite file. Set TEST_DATABASE_URL to a Postgres
    connection string to run the identical suite against the backend used in
    production; tables are dropped and rebuilt per test for isolation.
    """
    url = os.environ.get("TEST_DATABASE_URL")
    db.configure(url or f"sqlite:///{tmp_path / 'test.db'}")
    if url:
        db.Base.metadata.drop_all(db.engine)
    db.init_db()
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------- helpers
def create_house(client, name, rent, rooms, people, rule="maximin"):
    r = client.post(
        "/houses",
        data={"name": name, "total_rent": str(rent), "rooms": rooms,
              "people": people, "rule": rule},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    return r.headers["location"].rsplit("/h/", 1)[1]


def participant_tokens(client, admin_token):
    """Tokens in participant (position) order, scraped from the admin table."""
    html = client.get(f"/h/{admin_token}").text
    return re.findall(r'/b/([A-Za-z0-9_-]+)"', html)


def room_ids(client, token):
    """Room ids in position order, straight from the database so the helper
    works whatever the bid page is currently showing."""
    with db.SessionLocal() as s:
        p = s.query(Participant).filter_by(token=token).one()
        return [str(r.id) for r in p.house.rooms]


def submit(client, token, values, follow=True):
    ids = room_ids(client, token)
    assert len(ids) == len(values)
    return client.post(
        f"/b/{token}",
        data={"room_ids": ids, "values": [str(v) for v in values]},
        follow_redirects=follow,
    )


def solve(client, admin_token, rule=None):
    data = {"rule": rule} if rule else {}
    return client.post(f"/h/{admin_token}/solve", data=data, follow_redirects=False)


def payload(admin_token, rule):
    with db.SessionLocal() as s:
        house = s.query(House).filter_by(admin_token=admin_token).one()
        res = s.query(Result).filter_by(house_id=house.id, rule=rule).one_or_none()
        return res.payload if res else None
