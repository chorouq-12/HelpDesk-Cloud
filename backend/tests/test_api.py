TICKET = {"title": "Écran noir", "description": "Le PC ne démarre plus", "priority": "high"}


def test_health_and_ready(client):
    assert client.get("/health").json() == {"status": "healthy"}
    assert client.get("/ready").status_code == 200


def test_metrics_exposed(client):
    client.get("/health")
    body = client.get("/metrics").text
    assert "http_requests_total" in body


def test_register_and_login(client):
    r = client.post("/register", json={"name": "A", "email": "A@Example.com", "password": "password123"})
    assert r.status_code == 201
    assert r.json()["email"] == "a@example.com"
    assert r.json()["role"] == "user"
    assert "hashed_password" not in r.json()
    assert (
        client.post("/login", json={"email": "a@example.com", "password": "password123"}).status_code == 200
    )
    assert (
        client.post("/login", json={"email": "a@example.com", "password": "mauvais-mdp"}).status_code == 401
    )


def test_short_password_rejected(client):
    r = client.post("/register", json={"name": "A", "email": "a@example.com", "password": "123"})
    assert r.status_code == 422


def test_admin_email_gets_admin_role(client):
    r = client.post(
        "/register", json={"name": "Admin", "email": "admin@example.com", "password": "password123"}
    )
    assert r.json()["role"] == "admin"


def test_tickets_require_authentication(client):
    assert client.get("/tickets").status_code in (401, 403)
    assert client.post("/tickets", json=TICKET).status_code in (401, 403)
    assert client.delete("/tickets/1").status_code in (401, 403)


def test_invalid_token_rejected(client):
    r = client.get("/tickets", headers={"Authorization": "Bearer pas-un-jwt"})
    assert r.status_code == 401


def test_ticket_lifecycle(client, alice):
    created = client.post("/tickets", json=TICKET, headers=alice)
    assert created.status_code == 201
    tid = created.json()["id"]
    assert client.get("/tickets", headers=alice).json()[0]["id"] == tid
    r = client.patch(f"/tickets/{tid}/status", json={"status": "resolved"}, headers=alice)
    assert r.json()["status"] == "resolved"
    assert client.delete(f"/tickets/{tid}", headers=alice).status_code == 200
    assert client.get(f"/tickets/{tid}", headers=alice).status_code == 404


def test_invalid_status_and_priority_rejected(client, alice):
    tid = client.post("/tickets", json=TICKET, headers=alice).json()["id"]
    assert client.patch(f"/tickets/{tid}/status", json={"status": "bidon"}, headers=alice).status_code == 422
    assert client.post("/tickets", json={**TICKET, "priority": "urgent!!"}, headers=alice).status_code == 422


def test_user_cannot_access_other_users_ticket(client, alice, bob):
    tid = client.post("/tickets", json=TICKET, headers=alice).json()["id"]
    assert client.get("/tickets", headers=bob).json() == []
    assert client.get(f"/tickets/{tid}", headers=bob).status_code == 404
    assert client.delete(f"/tickets/{tid}", headers=bob).status_code == 404


def test_admin_sees_all_tickets(client, alice, admin):
    client.post("/tickets", json=TICKET, headers=alice)
    assert len(client.get("/tickets", headers=admin).json()) == 1


def test_upload_publishes_task_and_stores_object(client, alice, stored):
    tid = client.post("/tickets", json=TICKET, headers=alice).json()["id"]
    r = client.post(
        f"/tickets/{tid}/attachments",
        files={"file": ("capture.png", b"\x89PNG\r\n\x1a\nxxxx", "image/png")},
        headers=alice,
    )
    assert r.status_code == 201
    assert r.json()["status"] == "pending"
    assert len(stored["objects"]) == 1
    assert stored["published"] == [{"attachment_id": r.json()["id"]}]


def test_upload_too_large_and_empty(client, alice):
    tid = client.post("/tickets", json=TICKET, headers=alice).json()["id"]
    big = client.post(
        f"/tickets/{tid}/attachments", files={"file": ("a.txt", b"x" * 2048, "text/plain")}, headers=alice
    )
    assert big.status_code == 413
    empty = client.post(
        f"/tickets/{tid}/attachments", files={"file": ("a.txt", b"", "text/plain")}, headers=alice
    )
    assert empty.status_code == 400


def test_filename_path_traversal_is_neutralised(client, alice, stored):
    tid = client.post("/tickets", json=TICKET, headers=alice).json()["id"]
    r = client.post(
        f"/tickets/{tid}/attachments",
        files={"file": ("../../etc/passwd", b"data", "text/plain")},
        headers=alice,
    )
    assert r.json()["filename"] == "passwd"
    assert all(k.startswith(f"tickets/{tid}/") for k in stored["objects"])


def test_download_and_isolation(client, alice, bob):
    tid = client.post("/tickets", json=TICKET, headers=alice).json()["id"]
    att = client.post(
        f"/tickets/{tid}/attachments", files={"file": ("n.txt", b"hello", "text/plain")}, headers=alice
    ).json()
    url = f"/tickets/{tid}/attachments/{att['id']}/download"
    ok = client.get(url, headers=alice)
    assert ok.status_code == 200 and ok.content == b"hello"
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert client.get(url, headers=bob).status_code == 404
