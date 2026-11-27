"""Configuration centralisée.

Aucune valeur secrète n'a de valeur par défaut : si une variable obligatoire
manque, l'application refuse de démarrer (fail fast) plutôt que de tourner avec
un secret de développement oublié (ISO 27001 A.5.17, A.8.9).
"""

import os


def _required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Variable d'environnement obligatoire manquante : {name}")
    return value


def _optional(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value else default


def _bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


# --- Base de données -------------------------------------------------------
DATABASE_URL = _required("DATABASE_URL")

# --- Authentification ------------------------------------------------------
JWT_SECRET_KEY = _required("JWT_SECRET_KEY")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
# Adresses e-mail promues administrateur à l'inscription (séparées par des virgules).
ADMIN_EMAILS = {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}

# --- Stockage objet (S3 AWS en prod, MinIO en local) -------------------------
S3_BUCKET = _required("S3_BUCKET")
S3_REGION = os.environ.get("S3_REGION", "us-east-1")
# Vide en production AWS (endpoint par défaut) ; renseigné pour MinIO.
S3_ENDPOINT = _optional("S3_ENDPOINT")
# Vides en production : les identifiants viennent du rôle IAM du pod (IRSA).
S3_ACCESS_KEY = _optional("S3_ACCESS_KEY")
S3_SECRET_KEY = _optional("S3_SECRET_KEY")
# Création automatique du bucket : uniquement en local (en prod c'est Terraform).
S3_AUTO_CREATE_BUCKET = _bool("S3_AUTO_CREATE_BUCKET", False)
# Chiffrement côté serveur demandé à chaque écriture (ISO 27001 A.8.24).
S3_SSE = _optional("S3_SSE")  # ex. "aws:kms" ou "AES256" ; vide pour MinIO sans KMS
MAX_FILE_SIZE = int(os.environ.get("MAX_FILE_SIZE", str(10 * 1024 * 1024)))

# --- File de messages ------------------------------------------------------
RABBITMQ_HOST = _required("RABBITMQ_HOST")
RABBITMQ_PORT = int(os.environ.get("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = _required("RABBITMQ_USER")
RABBITMQ_PASSWORD = _required("RABBITMQ_PASSWORD")

# --- Divers ----------------------------------------------------------------
# Origines autorisées par CORS (inutile derrière le proxy nginx du front, même origine).
CORS_ORIGINS = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper()
