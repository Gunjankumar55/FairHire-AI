"""Demo authentication and backend-enforced role permissions."""
from app.database.models import AuditEvent, User
from app.database.connection import seed_demo_users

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

    priya = anon_client.post("/auth/login", json={"email": "hr@fairhire.demo"})
    assert priya.status_code == 200
    assert priya.json()["user"]["name"] == "Priya HR Operations"
    assert priya.json()["user"]["role"] == "hr_operations"
    assert anon_client.post("/auth/login", json={"email": "compliance@fairhire.demo"}).status_code == 401


def test_seed_migrates_priya_to_hr_and_retires_asha(db_session_factory):
    db = db_session_factory()
    priya = db.query(User).filter(User.email == "hr@fairhire.demo").first()
    priya.email = "compliance@fairhire.demo"
    asha = User(
        name="Asha HR Operations",
        email="hr@fairhire.demo",
        role="hr_operations",
        roles=["hr_operations"],
        active=True,
    )
    legacy = User(
        name="Riya Recruiter (old demo)",
        email="recruiter@recruitlens.demo",
        role="recruiter",
        roles=["recruiter"],
        active=True,
    )
    db.add_all([asha, legacy])
    db.flush()
    # A referenced legacy identity is preserved (inactive) for audit history.
    db.add(AuditEvent(actor_id=asha.id, actor_role="hr_operations", action="legacy.seed_test"))
    db.commit()
    priya_id, asha_id, legacy_id = priya.id, asha.id, legacy.id

    seed_demo_users(db)

    migrated_priya = db.get(User, priya_id)
    retired_asha = db.get(User, asha_id)
    assert migrated_priya.email == "hr@fairhire.demo"
    assert migrated_priya.name == "Priya HR Operations"
    assert migrated_priya.active is True
    assert migrated_priya.roles == ["hr_operations"]
    assert retired_asha is not None
    assert retired_asha.email.endswith("@fairhire.invalid")
    assert retired_asha.active is False
    # An unreferenced old demo account is removed rather than shown as a duplicate person.
    assert db.get(User, legacy_id) is None
    assert db.query(User).filter(
        User.active.is_(True), User.role == "hr_operations"
    ).count() == 1
    db.close()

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
    r = client.post("/auth/login", json={"email": "recruiter@fairhire.demo", "role": "system_admin"})
    assert r.json()["user"]["role"] == "recruiter"
    job = client.post("/jobs", json=JOB).json()
    r = client.post(f"/jobs/{job['id']}/approve", json={"role": "hiring_manager"})
    assert r.status_code == 403


def test_stale_token_role_rejected(anon_client, db_session_factory):
    login = anon_client.post("/auth/login", json={"email": "recruiter@fairhire.demo"}).json()
    headers = {"Authorization": f"Bearer {login['token']}"}
    db = db_session_factory()
    user = db.query(User).filter(User.email == "recruiter@fairhire.demo").first()
    user.role = "system_admin"  # simulate a privilege change after the token was issued
    db.commit()
    db.close()
    assert anon_client.get("/auth/me", headers=headers).status_code == 401


def test_users_requires_auth(anon_client, client, headers_for):
    assert anon_client.get("/users").status_code == 401
    assert client.get("/users").status_code == 403
    users = client.get("/users", headers=headers_for("system_admin")).json()
    assert {u["role"] for u in users} == {
        "recruiter", "hiring_manager", "hr_operations", "system_admin"
    }


def test_admin_sets_granular_permissions_without_granting_workflow_roles(
    client, headers_for, anon_client
):
    recruiter = client.get("/users", headers=headers_for("system_admin")).json()
    recruiter_id = next(row["id"] for row in recruiter if row["role"] == "recruiter")
    permissions = {
        "jobs_criteria": ["read"],
        "candidates_resumes": ["read"],
        "screenings_reports": ["read"],
        "audit_logs": [],
        "users_settings": [],
        "compliance_governance": [],
        "hr_operations": [],
    }
    updated = client.patch(
        f"/admin/users/{recruiter_id}",
        headers=headers_for("system_admin"),
        json={"permissions": permissions},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["user"]["permissions"]["jobs_criteria"] == ["read"]

    login = anon_client.post("/auth/login", json={"email": "recruiter@fairhire.demo"}).json()
    token_headers = {"Authorization": f"Bearer {login['token']}"}
    assert login["user"]["roles"] == ["recruiter"]
    assert client.get("/jobs", headers=token_headers).status_code == 200
    denied_write = client.post("/jobs", headers=token_headers, json=JOB)
    assert denied_write.status_code == 403
    assert denied_write.json()["detail"]["code"] == "permission_denied"

    permissions["jobs_criteria"] = ["read", "write"]
    granted = client.patch(
        f"/admin/users/{recruiter_id}",
        headers=headers_for("system_admin"),
        json={"permissions": permissions},
    )
    assert granted.status_code == 200
    created = client.post("/jobs", headers=token_headers, json=JOB)
    assert created.status_code == 201
    approved = client.post(
        f"/jobs/{created.json()['id']}/approve", headers=token_headers
    )
    assert approved.status_code == 403


def test_granted_resource_permission_opens_area_and_revoke_closes_it(
    client, headers_for, anon_client
):
    users = client.get("/users", headers=headers_for("system_admin")).json()
    recruiter = next(row for row in users if row["role"] == "recruiter")

    login = anon_client.post("/auth/login", json={"email": "recruiter@fairhire.demo"}).json()
    assert "hr_operations" in login["user"]["permissions"]
    token_headers = {"Authorization": f"Bearer {login['token']}"}
    assert client.get("/hr/dashboard", headers=token_headers).status_code == 403

    permissions = {
        "jobs_criteria": ["read", "write", "delete"],
        "candidates_resumes": ["read", "write"],
        "screenings_reports": ["read", "write", "delete"],
        "audit_logs": ["read"],
        "users_settings": [],
        "compliance_governance": [],
        "hr_operations": ["read"],
    }
    granted = client.patch(
        f"/admin/users/{recruiter['id']}",
        headers=headers_for("system_admin"),
        json={"permissions": permissions},
    )
    assert granted.status_code == 200
    # The same token now reaches the HR area because permissions are re-read from the database.
    assert client.get("/hr/dashboard", headers=token_headers).status_code == 200
    refreshed = client.get("/auth/me", headers=token_headers).json()
    assert refreshed["permissions"]["hr_operations"] == ["read"]

    permissions["hr_operations"] = []
    client.patch(
        f"/admin/users/{recruiter['id']}",
        headers=headers_for("system_admin"),
        json={"permissions": permissions},
    )
    assert client.get("/hr/dashboard", headers=token_headers).status_code == 403


def test_hr_can_read_jobs_and_admin_cannot_remove_own_access(client, headers_for):
    assert client.get("/jobs", headers=headers_for("hr_operations")).status_code == 200
    overview = client.get("/admin/overview", headers=headers_for("system_admin")).json()
    admin = next(row for row in overview["users"] if row["name"] == "Arun Administrator")
    permissions = dict(admin["permissions"])
    permissions["users_settings"] = ["read"]
    denied = client.patch(
        f"/admin/users/{admin['id']}",
        headers=headers_for("system_admin"),
        json={"permissions": permissions},
    )
    assert denied.status_code == 409


def test_admin_permission_matrix_validates_resources_and_actions(client, headers_for):
    users = client.get("/admin/overview", headers=headers_for("system_admin")).json()["users"]
    recruiter_id = next(row["id"] for row in users if row["name"] == "Riya Recruiter")
    invalid = client.patch(
        f"/admin/users/{recruiter_id}",
        headers=headers_for("system_admin"),
        json={"permissions": {"unknown_resource": ["read"]}},
    )
    assert invalid.status_code == 422
    role_assignment = client.patch(
        f"/admin/users/{recruiter_id}",
        headers=headers_for("system_admin"),
        json={"roles": ["recruiter", "hiring_manager"]},
    )
    assert role_assignment.status_code == 422


def test_crud_permissions_are_enforced_by_resource(client, headers_for):
    response = client.post("/jobs", headers=headers_for("hr_operations"), json=JOB)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "permission_denied"
