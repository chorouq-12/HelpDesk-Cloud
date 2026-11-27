from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(150), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), default="user", nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Ticket(Base):
    __tablename__ = "tickets"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    priority = Column(String(20), default="medium")
    category = Column(String(100), default="general")
    status = Column(String(20), default="open")
    owner_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    attachments = relationship("Attachment", back_populates="ticket", cascade="all, delete-orphan")


class Attachment(Base):
    """Pièce jointe : le fichier est dans le stockage objet, les métadonnées ici.

    `status` est mis à jour par le worker asynchrone : pending -> clean | rejected.
    """

    __tablename__ = "attachments"

    id = Column(Integer, primary_key=True, index=True)
    ticket_id = Column(Integer, ForeignKey("tickets.id", ondelete="CASCADE"), index=True, nullable=False)
    object_key = Column(String(500), unique=True, nullable=False)
    filename = Column(String(255), nullable=False)
    content_type = Column(String(150))
    size = Column(Integer, nullable=False)
    status = Column(String(20), default="pending", nullable=False)
    sha256 = Column(String(64))
    detail = Column(String(255))
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    ticket = relationship("Ticket", back_populates="attachments")
