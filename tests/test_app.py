from app import create_app
from app.extensions import db
from app.models import Product, Transfer, User
from app.security import normalize_identifier


def make_app(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
            "SECRET_KEY": "test-secret-key",
            "REPORT_THRESHOLD": 3,
        }
    )
    with app.app_context():
        db.create_all()
    return app


def register(client, username, email, password="StrongPassword!123"):
    return client.post(
        "/register",
        data={"username": username, "email": email, "password": password, "password_confirm": password},
        follow_redirects=True,
    )


def login(client, username, password="StrongPassword!123"):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)


def test_registration_and_duplicate_username(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    response = register(client, "alice", "alice@example.com")
    assert response.status_code == 200
    response = register(client, "alice", "other@example.com")
    assert "이미 사용 중인 아이디" in response.get_data(as_text=True)


def test_product_creation_and_search(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    register(client, "alice", "alice@example.com")
    login(client, "alice")
    response = client.post(
        "/products/new",
        data={"name": "기계식 키보드", "description": "깨끗하게 사용했습니다.", "price_won": 50000},
        follow_redirects=True,
    )
    assert response.status_code == 200
    response = client.get("/?q=키보드")
    assert "기계식 키보드" in response.get_data(as_text=True)
    with app.app_context():
        assert Product.query.count() == 1


def test_atomic_transfer(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    register(client, "alice", "alice@example.com")
    register(client, "bob", "bob@example.com")
    with app.app_context():
        alice = User.query.filter_by(username_normalized=normalize_identifier("alice")).first()
        alice.balance_won = 100000
        db.session.commit()
    login(client, "alice")
    response = client.post(
        "/wallet/transfer",
        data={"recipient_username": "bob", "amount_won": 30000, "memo": "테스트", "request_token": "a" * 32},
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        alice = User.query.filter_by(username_normalized="alice").first()
        bob = User.query.filter_by(username_normalized="bob").first()
        assert alice.balance_won == 70000
        assert bob.balance_won == 30000
        assert Transfer.query.count() == 1
