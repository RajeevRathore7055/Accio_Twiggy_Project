import uuid, pytest
from test_app import user  # sets up the test database first
from fastapi.testclient import TestClient
from app.main import app
from app import service as svc
from app.db import Session, Confirmation, Dish

api = TestClient(app)

@pytest.mark.parametrize("said,stored", [("peanuts", "peanut"), ("tree nuts", "tree_nut"), ("nuts", "tree_nut"), ("Peanut", "peanuts")])
def test_allergen_spellings(said, stored):
    assert svc.norm([said]) & svc.norm([stored])

def test_auth_and_eval_location():
    c = {"email": f"{uuid.uuid4().hex}@x.com", "password": "password123"}
    assert api.post("/api/auth/signup", json=c).status_code == 200
    assert api.post("/api/auth/login", json=c).status_code == 200
    assert api.post("/api/auth/login", json={**c, "password": "wrongpass1"}).status_code == 401
    assert api.get("/api/auth/me").status_code == 401
    t = api.post("/api/eval/token", json={"diet": "veg", "city": "X"}).json()["token"]
    assert api.get("/api/auth/me", headers={"Authorization": f"Bearer {t}"}).json()["lat"] == 0

def test_expired_confirmation_and_isolation():
    a, b = user(), user()
    svc.set_item(a, "ok", 1)
    cid = svc.preview_order(a)["confirmation_id"]
    assert svc.view_cart(b)["items"] == []
    with Session.begin() as s: s.get(Confirmation, cid).expires = 0
    with pytest.raises(svc.Rejected): svc.place_order(a, cid)

def test_diet():
    with Session.begin() as s:
        s.merge(Dish(id="meat", restaurant_id="r", name="m", price=1, diet="nonveg", allergens=[]))
    with pytest.raises(svc.Rejected): svc.set_item(user(), "meat", 1)
