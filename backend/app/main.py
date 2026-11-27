import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from uuid import uuid4

import jwt
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pwdlib import PasswordHash
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import config, metrics, models, schemas
from app.database import get_db, init_db
from app.logging_config import security_log, setup_logging
from app.messaging import publish_attachment_task
from app.storage import create_bucket, delete_file, download_file, upload_file

setup_logging(config.LOG_LEVEL)
log = logging.getLogger("app")

password_hash = PasswordHash.recommended()
security = HTTPBearer()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if config.S3_AUTO_CREATE_BUCKET:
        create_bucket()
    yield


app = FastAPI(
    title="HelpDesk Cloud API",
    description="API de gestion des tickets, utilisateurs et pièces jointes",
    version="2.0.0",
    lifespan=lifespan,
)

if config.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )


# ---------------------------------------------------------------------------
# Observabilité : une métrique + un log JSON par requête
# ---------------------------------------------------------------------------
@app.middleware("http")
async def observe_requests(request: Request, call_next):
    if request.url.path == "/metrics":
        return await call_next(request)

    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        duration = time.perf_counter() - start
        route = request.scope.get("route")
        path = route.path if route else "unmatched"  # évite l'explosion de cardinalité
        metrics.HTTP_REQUESTS.labels(request.method, path, str(status_code)).inc()
        metrics.HTTP_LATENCY.labels(request.method, path).observe(duration)
        if path not in ("/health", "/ready"):
            log.info(
                "request",
                extra={
                    "method": request.method,
                    "path": path,
                    "status": status_code,
                    "duration_ms": round(duration * 1000, 1),
                },
            )


# ---------------------------------------------------------------------------
# Sécurité
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    to_encode["exp"] = datetime.now(timezone.utc) + timedelta(minutes=config.ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode(to_encode, config.JWT_SECRET_KEY, algorithm=config.JWT_ALGORITHM)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> models.User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token invalide ou expiré",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            credentials.credentials, config.JWT_SECRET_KEY, algorithms=[config.JWT_ALGORITHM]
        )
    except jwt.InvalidTokenError:
        raise unauthorized

    email = payload.get("sub")
    if not email:
        raise unauthorized

    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None or not user.is_active:
        raise unauthorized
    return user


def get_ticket_for_user(db: Session, ticket_id: int, user: models.User) -> models.Ticket:
    """Un utilisateur n'accède qu'à ses tickets ; un admin à tous
    (ISO 27001 A.5.15 / A.8.3). Un ticket d'autrui répond 404, pas 403."""
    ticket = db.query(models.Ticket).filter(models.Ticket.id == ticket_id).first()
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket introuvable")
    if user.role != "admin" and ticket.owner_id != user.id:
        security_log.warning("access_denied", extra={"user_id": user.id, "ticket_id": ticket_id})
        raise HTTPException(status_code=404, detail="Ticket introuvable")
    return ticket


# ---------------------------------------------------------------------------
# Routes techniques
# ---------------------------------------------------------------------------
@app.get("/")
def home():
    return {"message": "Bienvenue sur HelpDesk Cloud !", "status": "API opérationnelle"}


@app.get("/health")
def health():
    """Liveness : le processus répond."""
    return {"status": "healthy"}


@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    """Readiness : la base répond (le pod ne reçoit du trafic que si c'est le cas)."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="Base de données indisponible")
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ---------------------------------------------------------------------------
# Authentification
# ---------------------------------------------------------------------------
@app.post("/register", response_model=schemas.UserResponse, status_code=status.HTTP_201_CREATED)
def register(user: schemas.UserCreate, db: Session = Depends(get_db)):
    email = user.email.strip().lower()
    if "@" not in email or not user.name.strip():
        raise HTTPException(status_code=400, detail="Nom et email valides obligatoires")

    if db.query(models.User).filter(models.User.email == email).first():
        raise HTTPException(status_code=400, detail="Cette adresse email est déjà utilisée")

    new_user = models.User(
        name=user.name.strip(),
        email=email,
        hashed_password=hash_password(user.password),
        role="admin" if email in config.ADMIN_EMAILS else "user",
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    security_log.info("user_registered", extra={"user_id": new_user.id, "role": new_user.role})
    return new_user


@app.post("/login", response_model=schemas.Token)
def login(credentials: schemas.UserLogin, db: Session = Depends(get_db)):
    email = credentials.email.strip().lower()
    user = db.query(models.User).filter(models.User.email == email).first()

    if not user or not verify_password(credentials.password, user.hashed_password):
        metrics.LOGIN_FAILURES.inc()
        security_log.warning("login_failed", extra={"email": email})
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Email ou mot de passe incorrect"
        )
    if not user.is_active:
        security_log.warning("login_inactive_account", extra={"user_id": user.id})
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Ce compte est désactivé")

    security_log.info("login_success", extra={"user_id": user.id})
    return {
        "access_token": create_access_token({"sub": user.email, "role": user.role}),
        "token_type": "bearer",
    }


@app.get("/me", response_model=schemas.UserResponse)
def get_profile(current_user: models.User = Depends(get_current_user)):
    return current_user


# ---------------------------------------------------------------------------
# Tickets (authentification obligatoire)
# ---------------------------------------------------------------------------
@app.post("/tickets", response_model=schemas.TicketResponse, status_code=status.HTTP_201_CREATED)
def create_ticket(
    ticket: schemas.TicketCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    new_ticket = models.Ticket(**ticket.model_dump(), owner_id=user.id)
    db.add(new_ticket)
    db.commit()
    db.refresh(new_ticket)
    return new_ticket


@app.get("/tickets", response_model=list[schemas.TicketResponse])
def get_tickets(db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    query = db.query(models.Ticket)
    if user.role != "admin":
        query = query.filter(models.Ticket.owner_id == user.id)
    return query.order_by(models.Ticket.id.desc()).all()


@app.get("/tickets/{ticket_id}", response_model=schemas.TicketResponse)
def get_ticket(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    return get_ticket_for_user(db, ticket_id, user)


@app.patch("/tickets/{ticket_id}/status")
def update_ticket_status(
    ticket_id: int,
    update: schemas.TicketStatusUpdate,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    ticket = get_ticket_for_user(db, ticket_id, user)
    ticket.status = update.status
    db.commit()
    db.refresh(ticket)
    return {"message": "Statut modifié", "status": ticket.status}


@app.delete("/tickets/{ticket_id}")
def delete_ticket(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    ticket = get_ticket_for_user(db, ticket_id, user)
    keys = [a.object_key for a in ticket.attachments]
    db.delete(ticket)
    db.commit()
    for key in keys:  # nettoyage du stockage objet, sans bloquer la réponse en cas d'échec
        try:
            delete_file(key)
        except Exception:
            log.warning("suppression objet impossible", extra={"object_key": key})
    security_log.info("ticket_deleted", extra={"user_id": user.id, "ticket_id": ticket_id})
    return {"message": "Ticket supprimé"}


# ---------------------------------------------------------------------------
# Pièces jointes : stockage objet + traitement asynchrone
# ---------------------------------------------------------------------------
@app.post(
    "/tickets/{ticket_id}/attachments",
    response_model=schemas.AttachmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_ticket_attachment(
    ticket_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    get_ticket_for_user(db, ticket_id, user)

    if not file.filename:
        raise HTTPException(status_code=400, detail="Nom de fichier invalide")

    file.file.seek(0, 2)
    file_size = file.file.tell()
    file.file.seek(0)
    if file_size == 0:
        raise HTTPException(status_code=400, detail="Le fichier est vide")
    if file_size > config.MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"Fichier trop volumineux ({config.MAX_FILE_SIZE // (1024 * 1024)} Mo maximum)",
        )

    original_filename = os.path.basename(file.filename.replace("\\", "/"))[:200]
    object_key = f"tickets/{ticket_id}/{uuid4().hex}_{original_filename}"

    try:
        upload_file(file.file, object_key)
    except Exception:
        log.exception("échec upload stockage objet")
        raise HTTPException(status_code=502, detail="Stockage indisponible, réessayez plus tard")
    finally:
        file.file.close()

    attachment = models.Attachment(
        ticket_id=ticket_id,
        object_key=object_key,
        filename=original_filename,
        content_type=file.content_type,
        size=file_size,
        status="pending",
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)
    metrics.ATTACHMENTS_UPLOADED.inc()

    try:
        publish_attachment_task({"attachment_id": attachment.id})
    except Exception:
        # Le fichier est enregistré ; il restera « pending » (alerte possible).
        log.exception("échec publication file de messages", extra={"attachment_id": attachment.id})

    return attachment


@app.get("/tickets/{ticket_id}/attachments", response_model=list[schemas.AttachmentResponse])
def get_ticket_attachments(
    ticket_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    ticket = get_ticket_for_user(db, ticket_id, user)
    return sorted(ticket.attachments, key=lambda a: a.id)


@app.get("/tickets/{ticket_id}/attachments/{attachment_id}/download")
def download_ticket_attachment(
    ticket_id: int,
    attachment_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    get_ticket_for_user(db, ticket_id, user)
    attachment = (
        db.query(models.Attachment)
        .filter(models.Attachment.id == attachment_id, models.Attachment.ticket_id == ticket_id)
        .first()
    )
    if attachment is None:
        raise HTTPException(status_code=404, detail="Pièce jointe introuvable")
    if attachment.status == "rejected":
        raise HTTPException(status_code=409, detail="Fichier rejeté par le contrôle de sécurité")

    try:
        body = download_file(attachment.object_key)
    except Exception:
        raise HTTPException(status_code=404, detail="Fichier introuvable dans le stockage")

    return StreamingResponse(
        body.iter_chunks(65536),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(attachment.filename)}",
            "X-Content-Type-Options": "nosniff",
        },
    )
