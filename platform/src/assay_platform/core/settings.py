"""Where the services are, and where their secrets are read from."""

import os
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import URL

REPO_ROOT = Path(__file__).resolve().parents[4]


@dataclass(frozen=True)
class Settings:
    secrets_dir: Path
    contracts_dir: Path
    db_host: str = "127.0.0.1"
    db_port: int = 55432
    db_name: str = "assay"
    s3_endpoint: str = "http://127.0.0.1:58333"
    s3_bucket: str = "assay"
    models_url: str = "http://127.0.0.1:58090"

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ
        return cls(
            secrets_dir=Path(env.get("ASSAY_SECRETS_DIR", REPO_ROOT / ".data" / "secrets")),
            contracts_dir=Path(env.get("ASSAY_CONTRACTS_DIR", REPO_ROOT / "contracts")),
            db_host=env.get("ASSAY_DB_HOST", cls.db_host),
            db_port=int(env.get("ASSAY_DB_PORT", cls.db_port)),
            db_name=env.get("ASSAY_DB_NAME", cls.db_name),
            s3_endpoint=env.get("ASSAY_S3_ENDPOINT", cls.s3_endpoint),
            s3_bucket=env.get("ASSAY_S3_BUCKET", cls.s3_bucket),
            models_url=env.get("ASSAY_MODELS_URL", cls.models_url),
        )

    def secret(self, name: str) -> str:
        """Read at the moment of use, so a secret is never held in settings or logs."""
        return (self.secrets_dir / name).read_text(encoding="ascii").strip()

    def key(self, name: str) -> bytes:
        """A 32-byte key stored as hex."""
        value = bytes.fromhex(self.secret(name))
        if len(value) != 32:
            raise ValueError(f"the secret {name} must be 32 bytes of hex")
        return value

    def _url(self, user: str, secret: str) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=user,
            password=self.secret(secret),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )

    def app_url(self) -> URL:
        return self._url("assay_app", "postgres_app")

    def owner_url(self) -> URL:
        """For migrations and the first-admin command only. It sees every tenant."""
        return self._url("assay_owner", "postgres_owner")
