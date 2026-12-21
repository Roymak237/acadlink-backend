import os
import shutil
import tempfile
from collections.abc import Iterator

# Must be set before anything from `app` is imported: settings and the
# engine are created at import time.
_UPLOAD_DIR = tempfile.mkdtemp(prefix="acadlink-test-uploads-")
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["UPLOAD_DIR"] = _UPLOAD_DIR
os.environ["MAX_UPLOAD_MB"] = "1"
# Keep auth-rate-limit tests fast while still exercising the same code path.
os.environ["LOGIN_RATE_LIMIT_ATTEMPTS"] = "5"
os.environ["LOGIN_RATE_LIMIT_WINDOW_SECONDS"] = "60"
os.environ["REGISTER_RATE_LIMIT_ATTEMPTS"] = "5"
os.environ["REGISTER_RATE_LIMIT_WINDOW_SECONDS"] = "60"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.security import create_access_token, hash_password  # noqa: E402

PASSWORD = "correct-horse-1"


@pytest.fixture(autouse=True)
def _fresh_db() -> Iterator[None]:
    app.state.rate_limiter.reset()
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    app.state.rate_limiter.reset()
    for entry in os.listdir(_UPLOAD_DIR):
        os.remove(os.path.join(_UPLOAD_DIR, entry))


def pytest_sessionfinish(session, exitstatus) -> None:
    shutil.rmtree(_UPLOAD_DIR, ignore_errors=True)


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


class Account:
    def __init__(self, user: User):
        self.id = user.id
        self.email = user.email
        self.headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _make_user(email: str, role: Role) -> Account:
    with SessionLocal() as db:
        user = User(email=email, name=email.split("@")[0], password_hash=hash_password(PASSWORD), role=role)
        db.add(user)
        db.commit()
        db.refresh(user)
        return Account(user)


@pytest.fixture
def student() -> Account:
    return _make_user("student@uni.edu", Role.student)


@pytest.fixture
def other_student() -> Account:
    return _make_user("other@uni.edu", Role.student)


@pytest.fixture
def admin() -> Account:
    return _make_user("admin@uni.edu", Role.admin)
