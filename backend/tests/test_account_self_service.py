"""M6.6 (D7): a user can get a copy of their data and delete their account from the app. Deletion needs the password
and the word DELETE, removes every row tied to the user, ends the session, and leaves other users untouched."""

import pytest
from sqlalchemy import func, select

from app.models.user import User
from app.services import accounts

PASSWORD = "testpass123"
API = "/api/v1/account"


async def signed_up(client, email):
    tokens = (await client.post("/api/v1/auth/signup", json={"email": email, "password": PASSWORD})).json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}, tokens


async def with_data(client, headers):
    """A profile, a tracked application and a chat message of the user's own."""
    await client.put("/api/v1/profile", headers=headers, json={"first_name": "Asha", "education_level": "bachelor"})
    await client.post("/api/v1/applications", headers=headers, json={"university_name": "UBC", "program_name": "MSc AI"})


async def user_id(db, email):
    return (await db.execute(select(User.id).where(User.email == email))).scalar_one_or_none()


@pytest.mark.asyncio
async def test_export_holds_the_users_rows_and_never_the_password_hash(client, db_session):
    headers, _ = await signed_up(client, "export-me@example.com")
    await with_data(client, headers)
    other, _ = await signed_up(client, "export-other@example.com")
    await client.post("/api/v1/applications", headers=other, json={"university_name": "McGill", "program_name": "MSc"})

    export = (await client.get(f"{API}/export", headers=headers)).json()
    assert export["account"]["email"] == "export-me@example.com"
    assert "hashed_password" not in str(export) and "$2b$" not in str(export)
    assert export["tables"]["profiles"][0]["first_name"] == "Asha"
    assert [a["university_name"] for a in export["tables"]["application_trackers"]] == ["UBC"]  # not the other user's
    assert (await client.get(f"{API}/export")).status_code in (401, 403)


@pytest.mark.asyncio
async def test_deleting_removes_every_row_tied_to_the_user_and_ends_the_session(client, db_session):
    headers, tokens = await signed_up(client, "delete-me@example.com")
    await with_data(client, headers)
    other, _ = await signed_up(client, "keep-me@example.com")
    await with_data(client, other)
    uid = await user_id(db_session, "delete-me@example.com")
    assert await accounts.data_summary(db_session, uid)  # there is something to delete

    done = await client.post(f"{API}/delete", headers=headers, json={"password": PASSWORD, "confirm": "DELETE"})
    assert done.status_code == 200 and done.json()["deleted"] is True and done.json()["rows_removed"] >= 2

    assert await user_id(db_session, "delete-me@example.com") is None
    assert await accounts.data_summary(db_session, uid) == {}  # no table still references the user
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 404  # the old token finds no user
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})).status_code == 401
    assert (await client.post("/api/v1/auth/login", json={"email": "delete-me@example.com", "password": PASSWORD})
            ).status_code == 401

    kept = await user_id(db_session, "keep-me@example.com")
    assert len(await accounts.data_summary(db_session, kept)) >= 2  # the other user's rows are all still there
    assert len((await client.get("/api/v1/applications", headers=other)).json()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("body,status", [
    ({"password": "wrong-password-1", "confirm": "DELETE"}, 403),
    ({"password": PASSWORD, "confirm": "delete"}, 400),
    ({"password": PASSWORD, "confirm": ""}, 400),
    ({"password": PASSWORD}, 422),
    ({"confirm": "DELETE"}, 422),
])
async def test_without_the_password_and_the_word_nothing_is_deleted(client, db_session, body, status):
    email = f"careful-{status}-{len(str(body))}@example.com"
    headers, _ = await signed_up(client, email)
    await with_data(client, headers)
    assert (await client.post(f"{API}/delete", headers=headers, json=body)).status_code == status
    assert await user_id(db_session, email) is not None
    assert len((await client.get("/api/v1/applications", headers=headers)).json()) == 1


@pytest.mark.asyncio
async def test_nobody_else_can_delete_an_account_and_admins_use_the_script(client, db_session):
    headers, _ = await signed_up(client, "admin-self@example.com")
    assert (await client.post(f"{API}/delete", json={"password": PASSWORD, "confirm": "DELETE"})).status_code in (401, 403)

    user = (await db_session.execute(select(User).where(User.email == "admin-self@example.com"))).scalar_one()
    user.is_admin = True
    await db_session.commit()
    refused = await client.post(f"{API}/delete", headers=headers, json={"password": PASSWORD, "confirm": "DELETE"})
    assert refused.status_code == 409 and "delete_account.py" in refused.json()["detail"]
    assert (await db_session.execute(select(func.count()).select_from(User))).scalar() == 1


# ---------------------------------------------------------------- name, password and sessions (2026-11-29)

NEW_PASSWORD = "brand-new-pass-42"


async def refresh(client, tokens):
    return await client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})


@pytest.mark.asyncio
async def test_the_name_can_be_changed_and_the_email_cannot(client, db_session):
    headers, _ = await signed_up(client, "rename-me@example.com")
    renamed = await client.patch(API, headers=headers, json={"full_name": "  Asha   Verma ", "email": "x@example.com"})
    assert renamed.status_code == 200 and renamed.json()["full_name"] == "Asha Verma"
    me = (await client.get("/api/v1/auth/me", headers=headers)).json()
    assert me["full_name"] == "Asha Verma" and me["email"] == "rename-me@example.com"
    assert (await client.patch(API, headers=headers, json={"full_name": ""})).status_code == 422


@pytest.mark.asyncio
async def test_a_password_change_needs_the_current_one_and_the_policy(client, db_session):
    headers, _ = await signed_up(client, "pw-rules@example.com")
    wrong = await client.post(f"{API}/password", headers=headers,
                              json={"current_password": "not-it-123", "new_password": NEW_PASSWORD})
    assert wrong.status_code == 403            # 403, so the app doesn't renew the session and resend it
    weak = await client.post(f"{API}/password", headers=headers,
                             json={"current_password": PASSWORD, "new_password": "aaaaaaaaaaaa"})
    assert weak.status_code == 422
    same = await client.post(f"{API}/password", headers=headers,
                             json={"current_password": PASSWORD, "new_password": PASSWORD + "x1"})
    assert same.status_code == 200             # a different, valid password is accepted


@pytest.mark.asyncio
async def test_changing_the_password_ends_every_session_and_only_the_new_one_signs_in(client, db_session):
    headers, tokens = await signed_up(client, "pw-change@example.com")
    other_device = (await client.post("/api/v1/auth/login", json={"email": "pw-change@example.com",
                                                                   "password": PASSWORD})).json()

    changed = await client.post(f"{API}/password", headers=headers,
                                json={"current_password": PASSWORD, "new_password": NEW_PASSWORD})
    assert changed.status_code == 200 and changed.json()["signed_out_everywhere"] is True

    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    other_headers = {"Authorization": f"Bearer {other_device['access_token']}"}
    assert (await client.get("/api/v1/auth/me", headers=other_headers)).status_code == 401
    assert (await refresh(client, tokens)).status_code == 401           # can't renew an ended session either
    assert (await refresh(client, other_device)).status_code == 401

    old = await client.post("/api/v1/auth/login", json={"email": "pw-change@example.com", "password": PASSWORD})
    assert old.status_code == 401
    new = await client.post("/api/v1/auth/login", json={"email": "pw-change@example.com", "password": NEW_PASSWORD})
    assert new.status_code == 200
    fresh = {"Authorization": f"Bearer {new.json()['access_token']}"}
    assert (await client.get("/api/v1/auth/me", headers=fresh)).status_code == 200
    assert (await refresh(client, new.json())).status_code == 200


@pytest.mark.asyncio
async def test_sign_out_everywhere_ends_old_sessions_and_a_new_sign_in_works(client, db_session):
    headers, tokens = await signed_up(client, "everywhere@example.com")
    assert (await client.post(f"{API}/sign-out-everywhere", headers=headers)).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 401
    assert (await refresh(client, tokens)).status_code == 401
    again = await client.post("/api/v1/auth/login", json={"email": "everywhere@example.com", "password": PASSWORD})
    assert (await client.get("/api/v1/auth/me",
                             headers={"Authorization": f"Bearer {again.json()['access_token']}"})).status_code == 200


@pytest.mark.asyncio
async def test_a_token_without_an_issue_time_counts_as_old_only_after_sessions_were_ended(client, db_session):
    from app.core.security import session_still_valid
    from datetime import datetime

    user = User(email="legacy@example.com", hashed_password="x")
    assert session_still_valid(user, {"sub": "1"})                       # nothing ended: old tokens still work
    user.sessions_valid_after = datetime.utcnow()
    assert not session_still_valid(user, {"sub": "1"})
    assert not session_still_valid(user, {"issued": 0})


def test_a_token_from_the_same_clock_tick_as_the_sign_out_counts_as_old():
    """time.time() keeps digits below a microsecond and the stored datetime doesn't: a token issued in the same
    Windows clock tick as the sign-out must not look newer because of them (this made the sign-out test flaky)."""
    from app.core.security import session_still_valid
    from datetime import datetime, timedelta

    ended = datetime(2026, 11, 30, 12, 0, 0, 123456)
    ended_epoch = (ended - datetime(1970, 1, 1)).total_seconds()
    user = User(email="tick@example.com", hashed_password="x", sessions_valid_after=ended)

    assert not session_still_valid(user, {"issued": ended_epoch + 0.0000004})   # same tick, sub-microsecond later
    assert not session_still_valid(user, {"issued": ended_epoch})
    assert not session_still_valid(user, {"issued": ended_epoch - 1})
    later = (ended + timedelta(milliseconds=16) - datetime(1970, 1, 1)).total_seconds()
    assert session_still_valid(user, {"issued": later})                          # the next tick: a new sign-in
