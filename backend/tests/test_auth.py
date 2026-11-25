"""Demo authentication and backend-enforced role permissions."""
from app.database.models import User

JOB = {
    "title": "Backend Developer",
    "criteria": [
        {"name": "Python", "type": "mandatory"},
        {"name": "SQL", "type": "mandatory"},
        {"name": "REST API", "type": "preferred"},
    ],
}


def test_demo_login_and_me(anon_client):
    r = anon_client.post("/auth/login", json={"email": "recruiter@fairhire.demo"})
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "recruiter" and body["token"]

    me = anon_client.get("/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200 and me.json()["email"] == "recruiter@fairhire.demo"


def test_missing_and_invalid_token_401(anon_client):
    assert anon_client.get("/auth/me").status_code == 401
    assert anon_client.get("/auth/me", headers={"Authorization": "Bearer not-a-token"}).status_code == 401
    assert anon_client.get("/jobs").status_code == 401


def test_unknown_demo_user_401(anon_client):
    assert anon_client.post("/auth/login", json={"email": "nobody@example.com"}).status_code == 401


def test_recruiter_cannot_approve_criteria(client, headers_for):
    job = client.post("/jobs", json=JOB).json()
    r = client.post(f"/jobs/{job['id']}/approve", headers=headers_for("recruiter"))
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "forbidden"


def test_hiring_manager_can_approve(client, headers_for):
    job = client.post("/jobs", json=JOB).json()
    r = client.post(f"/jobs/{job['id']}/approve", headers=headers_for("hiring_manager"))
    assert r.status_code == 200
    assert r.json()["approval_status"] == "approved"
    assert r.json()["approved_by"] is not None


def test_frontend_supplied_role_cannot_escalate(client):
    """A body field or frontend dropdown must never grant permission."""
    r = client.post("/auth/login", json={"email": "recruiter@fairhire.demo", "role": "compliance"})
    assert r.json()["user"]["role"] == "recruiter"
    job = client.post("/jobs", json=JOB).json()
    r = client.post(f"/jobs/{job['id']}/approve", json={"role": "hiring_manager"})
    assert r.status_code == 403


def test_stale_token_role_rejected(anon_client, db_session_factory):
    login = anon_client.post("/auth/login", json={"email": "recruiter@fairhire.demo"}).json()
    headers = {"Authorization": f"Bearer {login['token']}"}
    db = db_session_factory()
    user = db.query(User).filter(User.email == "recruiter@fairhire.demo").first()
    user.role = "compliance"  # simulate a privilege change after the token was issued
    db.commit()
    db.close()
    assert anon_client.get("/auth/me", headers=headers).status_code == 401


def test_users_requires_auth(anon_client, client, headers_for):
    assert anon_client.get("/users").status_code == 401
    assert client.get("/users").status_code == 403
    users = client.get("/users", headers=headers_for("system_admin")).json()
    assert {u["role"] for u in users} == {"recruiter", "hiring_manager", "compliance", "system_admin"}


def test_multiple_roles_combine_permissions(client, headers_for, anon_client):
    job = client.post("/jobs", json=JOB).json()
    recruiter = client.get("/users", headers=headers_for("system_admin")).json()
    recruiter_id = next(row["id"] for row in recruiter if row["role"] == "recruiter")
    updated = client.patch(
        f"/admin/users/{recruiter_id}",
        headers=headers_for("system_admin"),
        json={"roles": ["recruiter", "hiring_manager"]},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["user"]["roles"] == ["recruiter", "hiring_manager"]
    assert updated.json()["user"]["effective_permissions"]["jobs_criteria"] == [
        "delete", "read", "write"
    ]

    login = anon_client.post("/auth/login", json={"email": "recruiter@fairhire.demo"}).json()
    token_headers = {"Authorization": f"Bearer {login['token']}"}
    assert login["user"]["roles"] == ["recruiter", "hiring_manager"]
    approved = client.post(f"/jobs/{job['id']}/approve", headers=token_headers)
    assert approved.status_code == 200


def test_crud_permissions_are_enforced_by_resource(client, headers_for):
    response = client.post("/jobs", headers=headers_for("compliance"), json=JOB)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"
