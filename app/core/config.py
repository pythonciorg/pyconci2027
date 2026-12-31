from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = Field(..., env="DATABASE_URL")
    jwt_secret_key: str = Field(..., env="JWT_SECRET_KEY")
    jwt_algorithm: str = Field("HS256", env="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(60, env="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(7, env="REFRESH_TOKEN_EXPIRE_DAYS")
    password_reset_token_expire_minutes: int = Field(30, env="PASSWORD_RESET_TOKEN_EXPIRE_MINUTES")
    otp_expire_minutes: int = Field(10, env="OTP_EXPIRE_MINUTES")
    frontend_url: str = Field("http://localhost:3000", env="FRONTEND_URL")
    # Adresse du back-office, pour les liens dans les emails envoyés à l'équipe.
    admin_url: str = Field("http://localhost:5173", env="ADMIN_URL")
    # Adresse publique de cette API, pour les photos et le lien de l'espace speaker.
    public_api_url: str = Field("https://api.pycon.ci", env="PUBLIC_API_URL")
    # Photos et présentations des speakers.
    upload_dir: str = Field("uploads", env="UPLOAD_DIR")
    # SasPay : l'environnement choisit l'URL appelée, donc si l'argent est réel ou non. La clé
    # doit correspondre (sk_test_... en sandbox, sk_live_... en live), sinon elle est refusée.
    saspay_environment: Literal["sandbox", "live"] = Field("sandbox", env="SASPAY_ENVIRONMENT")
    saspay_api_key: str = Field("", env="SASPAY_API_KEY")
    # Secret de signature du webhook, affiché une seule fois à sa création. Vide : tous les
    # webhooks sont refusés.
    saspay_webhook_secret: str = Field("", env="SASPAY_WEBHOOK_SECRET")
    # Tests sans clé SasPay : fausse page de paiement servie par l'API. Jamais en production.
    saspay_simulation: bool = Field(False, env="SASPAY_SIMULATION")
    app_host: str = Field("0.0.0.0", env="APP_HOST")
    app_port: int = Field(8000, env="APP_PORT")
    deepl_api_key: str | None = Field(None, env="DEEPL_API_KEY")
    allowed_origins: str = Field("http://localhost:3000,http://localhost:5173", env="ALLOWED_ORIGINS")
    smtp_host: str | None = Field(None, env="SMTP_HOST")
    smtp_port: int = Field(587, env="SMTP_PORT")
    smtp_user: str | None = Field(None, env="SMTP_USER")
    smtp_password: str | None = Field(None, env="SMTP_PASSWORD")
    smtp_from: str | None = Field(None, env="SMTP_FROM")
    smtp_starttls: bool = Field(True, env="SMTP_STARTTLS")
    smtp_use_ssl: bool = Field(False, env="SMTP_USE_SSL")
    # Imprimés sur les billets PDF.
    event_name: str = Field("PyCon Côte d'Ivoire 2027", env="EVENT_NAME")
    event_dates: str = Field("22 janvier 2027 (atelier) et 23 janvier 2027 (conférence)", env="EVENT_DATES")
    event_venue: str = Field("Abidjan. Le lieu exact vous sera communiqué le moment venu.", env="EVENT_VENUE")

    class Config:
        # Le dernier fichier l'emporte : .env doit venir après .env.example.
        env_file = [".env.example", ".env"]
        env_file_encoding = "utf-8"
        # Une variable inconnue dans .env (ex. les anciennes GENIUSPAY_*) n'empêche pas de démarrer.
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
