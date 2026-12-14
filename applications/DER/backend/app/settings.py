"""DER settings, read from applications/DER/backend/.env (scripts\\SETUP.bat writes it)."""
from pathlib import Path

from pydantic_settings import BaseSettings

BACKEND_DIR = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    ENVIRONMENT: str = "development"           # "production" on the server: hides /api/docs
    # Database nibl_der, e.g. postgresql+psycopg2://postgres:<pw>@127.0.0.1:5432/nibl_der
    DATABASE_URL: str

    # Sign-in comes from the NIBL portal (same value as portal JWT_SECRET_KEY)
    PORTAL_JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    PORTAL_SERVICE_KEY: str = ""               # X-Portal-Key, to ask the portal for DER roles
    PORTAL_INTERNAL_URL: str = "http://127.0.0.1:8010/portal-api"
    APP_BASE_URL: str = "http://nibl/der"      # links in mails

    # Files: uploads, reports, norms. Default ../data = applications/DER/data
    STORAGE_DIR: str = "../data"

    # Mail (reports, approval, HR daily mail). Gmail: use an App Password.
    MAIL_USER: str = ""
    MAIL_PASSWORD: str = ""
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    IMAP_HOST: str = "imap.gmail.com"           # DER reads the DPR mails from MAIL_USER's mailbox
    MAIL_SENDER_NAME: str = "NIBL Production Reports"
    EMAIL_ENABLED: bool = True
    DRY_RUN: bool = False                      # build everything, send nothing (copies are still saved)
    # Test PC only (set by scripts\TEST-DER-ON-THIS-PC.bat, never on the server): every mail goes ONLY to this address.
    DEV_REDIRECT_MAIL_TO: str = ""

    # Jobs
    SCHEDULER_ENABLED: bool = True
    SCHEDULER_TIMEZONE: str = "Asia/Kolkata"
    HR_MAIL_TIME: str = "09:30"                # daily worker-master mail (yesterday's changes)

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def data_dir(self) -> Path:
        p = Path(self.STORAGE_DIR)
        return (p if p.is_absolute() else (BACKEND_DIR / p)).resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    model_config = {"env_file": ENV_FILE, "env_file_encoding": "utf-8-sig", "extra": "ignore"}   # utf-8-sig: a BOM never hides the first line


settings = Settings()
