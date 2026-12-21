from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.api.audit_exports import _csv_cell
from app.core.config import Settings
from app.core.config_secrets import MASK, mask_secrets, restore_masked, without_secrets
from app.core.login_limit import MAX_FAILURES, login_limiter
from app.core.refresh_tokens import generate_refresh_token, rotate_refresh_token, store_refresh_token
from app.core.security_passwords import hash_password
from conftest import add_member, create_user, create_workspace

PASSWORD = "Password123!"


def _login(client, email: str, password: str = PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


# ---- config ----
@pytest.mark.parametrize("secret", ["", "change_me", "qwertyuiop!12", "short"])
def test_weak_jwt_secret_stops_the_api_outside_dev(secret):
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, ENV="prod", JWT_SECRET=secret)
    Settings(_env_file=None, ENV="dev", JWT_SECRET=secret)


def test_strong_jwt_secret_is_accepted():
    assert Settings(_env_file=None, ENV="prod", JWT_SECRET="x" * 32).ENV == "prod"


# ---- connector credentials ----
def test_masking_round_trip():
    stored = {"owner": "a", "client_secret": "s1", "nested": {"api_key": "k1", "n": 1}, "refresh_token": ""}
    shown = mask_secrets(stored)
    assert shown == {"owner": "a", "client_secret": MASK, "nested": {"api_key": MASK, "n": 1}, "refresh_token": ""}
    assert restore_masked({**shown, "owner": "b"}, stored) == {**stored, "owner": "b"}
    assert restore_masked({"client_secret": "s2"}, stored) == {"client_secret": "s2"}
    assert restore_masked({"client_secret": MASK}, None) == {}
    assert without_secrets(stored) == {"owner": "a", "nested": {"api_key": "k1", "n": 1}, "refresh_token": ""}


def test_connector_answers_never_show_credentials(client, db):
    from app.db.models import Connector

    owner = create_user(db, email="o@example.com", password_hash=hash_password(PASSWORD))
    ws = create_workspace(db, name="W", owner_user_id=owner.id)
    assert _login(client, "o@example.com").status_code == 200
    r = client.post(
        f"/workspaces/{ws.id}/connectors",
        json={"type": "docs", "name": "D", "config": {"folder_id": "f", "refresh_token": "very-secret"}},
    )
    assert r.status_code == 200, r.text
    assert "very-secret" not in r.text
    assert "very-secret" not in client.get(f"/workspaces/{ws.id}/connectors").text

    # Saving what was shown keeps the stored credential.
    cid = r.json()["id"]
    r = client.patch(f"/connectors/{cid}", json={"config": {**r.json()["config"], "folder_id": "g"}})
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.get(Connector, uuid.UUID(cid)).config == {"folder_id": "g", "refresh_token": "very-secret"}


# ---- login ----
def test_password_guessing_is_stopped(client, db):
    create_user(db, email="g@example.com", password_hash=hash_password(PASSWORD))
    login_limiter.clear("g@example.com")
    for _ in range(MAX_FAILURES):
        assert _login(client, "g@example.com", "wrong-password").status_code == 401
    assert _login(client, "g@example.com").status_code == 429
    login_limiter.clear("g@example.com")
    assert _login(client, "g@example.com").status_code == 200


def test_refresh_token_works_once(client, db):
    u = create_user(db, email="r@example.com", password_hash="x")
    token = generate_refresh_token()
    store_refresh_token(db, user_id=u.id, token=token)
    user_id, new = rotate_refresh_token(db, token)
    assert user_id == u.id and new
    assert rotate_refresh_token(db, token) == (None, None)
    assert rotate_refresh_token(db, new)[0] == u.id


# ---- custom agents ----
def test_custom_agents_are_seen_by_their_workspace_only(client, db):
    from app.db.models import AgentBase, AgentDefinition

    owner = create_user(db, email="a@example.com", password_hash=hash_password(PASSWORD))
    member = create_user(db, email="m@example.com", password_hash=hash_password(PASSWORD))
    other = create_user(db, email="b@example.com", password_hash=hash_password(PASSWORD))
    ws = create_workspace(db, name="A", owner_user_id=owner.id)
    other_ws = create_workspace(db, name="B", owner_user_id=other.id)
    add_member(db, workspace_id=ws.id, user_id=member.id, role="viewer")
    base = AgentBase(workspace_id=ws.id, key="k", name="Hidden agent", description="")
    db.add(base)
    db.commit()
    agent_id = f"custom:{base.id}"
    db.add(AgentDefinition(id=agent_id, name="Hidden agent", description="", version="1", input_schema={}, output_artifact_types=[]))
    db.commit()

    try:
        assert _login(client, "m@example.com").status_code == 200
        assert agent_id in client.get("/agents").text
        assert client.get(f"/agents/{agent_id}").status_code == 200

        assert _login(client, "b@example.com").status_code == 200
        assert agent_id not in client.get("/agents").text
        assert client.get(f"/agents/{agent_id}").status_code == 404
        r = client.post(f"/workspaces/{other_ws.id}/runs", json={"agent_id": agent_id, "input_payload": {}})
        assert r.status_code == 400
    finally:
        # agent_definitions is not truncated between tests.
        db.delete(db.get(AgentDefinition, agent_id))
        db.commit()


# ---- CSV ----
def test_csv_cells_are_not_formulas():
    assert _csv_cell('=HYPERLINK("http://x")') == '\'=HYPERLINK("http://x")'
    assert _csv_cell("@x") == "'@x"
    assert _csv_cell(-3) == -3
    assert _csv_cell("plain") == "plain"
    assert _csv_cell(None) == ""
