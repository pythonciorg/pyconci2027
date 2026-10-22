"""Crée le premier compte admin, ou donne le rôle admin à un compte existant.

Usage (à la racine du projet) :

    python -m app.create_admin adresse@exemple.com
    python -m app.create_admin adresse@exemple.com --name "Awa Koné"

Si le compte n'existe pas, le mot de passe est demandé au clavier (il ne s'affiche pas).
Dans Docker : docker exec -it pyconci_api python -m app.create_admin adresse@exemple.com
"""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import select

from app.core.security import get_password_hash
from app.db.base import metadata  # noqa: F401 — enregistre tous les modèles (relations)
from app.db.session import AsyncSessionLocal, engine
from app.models.user import User, UserRole

MIN_PASSWORD_LENGTH = 8


async def create_or_promote_admin(email: str, full_name: str | None, password: str | None) -> tuple[User, bool]:
    """Renvoie (compte, créé ?). Le mot de passe n'est utilisé que pour un nouveau compte."""
    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).filter_by(email=email))).scalar_one_or_none()
        created = user is None
        if created:
            if not password or len(password) < MIN_PASSWORD_LENGTH:
                raise ValueError(f"Le mot de passe doit faire au moins {MIN_PASSWORD_LENGTH} caractères")
            user = User(email=email, full_name=full_name, hashed_password=get_password_hash(password))
            db.add(user)
        user.role = UserRole.admin
        user.is_active = True
        await db.commit()
        await db.refresh(user)
        return user, created


def _ask_password() -> str:
    password = getpass.getpass("Mot de passe du nouveau compte : ")
    if getpass.getpass("Confirmez le mot de passe : ") != password:
        raise ValueError("Les deux mots de passe ne correspondent pas")
    return password


async def _run(email: str, full_name: str | None) -> tuple[User, bool]:
    try:
        async with AsyncSessionLocal() as db:
            exists = (await db.execute(select(User.id).filter_by(email=email))).first() is not None
        password = None if exists else _ask_password()
        return await create_or_promote_admin(email, full_name, password)
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Crée un compte admin ou passe un compte existant en admin.")
    parser.add_argument("email", help="Email du compte")
    parser.add_argument("--name", help="Nom complet (seulement pour un nouveau compte)")
    args = parser.parse_args()

    try:
        user, created = asyncio.run(_run(args.email.strip().lower(), args.name))
    except ValueError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1

    action = "créé" if created else "passé en admin"
    print(f"Compte {user.email} {action}. Il peut se connecter à l'interface d'administration.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
