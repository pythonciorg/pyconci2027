import re

# Emails envoyés par le module auth pendant un test (vidée avant chaque test par conftest).
OUTBOX: list[dict] = []


def last_code(email: str) -> str | None:
    for sent in reversed(OUTBOX):
        if sent["recipient"] == email:
            match = re.search(r"\b(\d{6})\b", sent["message"])
            if match:
                return match.group(1)
    return None


async def create_user(db_session, email: str, role: str = "participant", password: str = "MotDePasse123", full_name: str = "Test"):
    from app.core.security import get_password_hash
    from app.models.user import User, UserRole

    user = User(email=email, full_name=full_name, hashed_password=get_password_hash(password), role=UserRole(role))
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def login_as(client, db_session, email: str, role: str) -> str:
    """Crée un compte avec ce rôle, le connecte (mot de passe + code) et renvoie l'access_token."""
    await create_user(db_session, email, role)
    return await login(client, email)


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def login(client, email: str, password: str = "MotDePasse123") -> str:
    """Connexion complète : mot de passe, puis code reçu par email. Renvoie l'access_token."""
    response = await client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    otp_token = response.json()["otp_token"]
    response = await client.post("/auth/otp/verify", json={"otp_token": otp_token, "code": last_code(email)})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]
