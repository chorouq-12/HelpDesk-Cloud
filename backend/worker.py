"""Worker asynchrone : contrôle des pièces jointes.

Pour chaque message de la file `attachment_processing` :
  1. récupère le fichier dans le stockage objet,
  2. calcule son empreinte SHA-256,
  3. vérifie la cohérence type déclaré / signature réelle et refuse les
     extensions exécutables,
  4. met à jour le statut en base (clean | rejected).

Les messages en échec partent dans la file `attachment_processing.dlq`.
Ce n'est pas un antivirus : un scan ClamAV s'insérerait à l'étape 3.
"""

import hashlib
import json
import logging
import os
import signal
import time
from pathlib import Path

import pika
from prometheus_client import Counter, Histogram, start_http_server

from app import models
from app.database import SessionLocal
from app.logging_config import setup_logging
from app.messaging import QUEUE_NAME, connection_parameters, declare_queues
from app.storage import download_file

HEARTBEAT_FILE = Path(os.environ.get("WORKER_HEARTBEAT_FILE", "/tmp/worker-heartbeat"))  # noqa: S108
METRICS_PORT = int(os.environ.get("WORKER_METRICS_PORT", "9100"))

PROCESSED = Counter("worker_attachments_processed_total", "Pièces jointes traitées", ["result"])
DURATION = Histogram("worker_processing_duration_seconds", "Durée de traitement")

SIGNATURES = {
    "application/pdf": (b"%PDF",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/gif": (b"GIF87a", b"GIF89a"),
}
FORBIDDEN_EXTENSIONS = {".exe", ".bat", ".cmd", ".com", ".scr", ".sh", ".js", ".vbs", ".msi", ".jar"}

log = logging.getLogger("worker")
_stop = False


def inspect(attachment: models.Attachment) -> tuple[str, str | None, str | None]:
    """Retourne (statut, sha256, détail)."""
    if Path(attachment.filename).suffix.lower() in FORBIDDEN_EXTENSIONS:
        return "rejected", None, "extension interdite"

    body = download_file(attachment.object_key)
    digest = hashlib.sha256()
    head = b""
    for chunk in body.iter_chunks(65536):
        if not head:
            head = chunk[:16]
        digest.update(chunk)

    expected = SIGNATURES.get((attachment.content_type or "").lower())
    if expected and not head.startswith(expected):
        return "rejected", digest.hexdigest(), "contenu incohérent avec le type déclaré"
    return "clean", digest.hexdigest(), None


def process_attachment(task: dict) -> None:
    started = time.perf_counter()
    with SessionLocal() as db:
        attachment = db.get(models.Attachment, task["attachment_id"])
        if attachment is None:
            log.warning("pièce jointe inconnue", extra={"task": task})
            PROCESSED.labels("unknown").inc()
            return
        result, sha256, detail = inspect(attachment)
        attachment.status, attachment.sha256, attachment.detail = result, sha256, detail
        db.commit()
    PROCESSED.labels(result).inc()
    DURATION.observe(time.perf_counter() - started)
    log.info(
        "pièce jointe traitée",
        extra={"attachment_id": task["attachment_id"], "result": result, "detail": detail},
    )


def on_message(ch, method, properties, body):
    try:
        process_attachment(json.loads(body.decode("utf-8")))
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception:
        log.exception("échec de traitement, message envoyé en dead-letter")
        PROCESSED.labels("error").inc()
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def _heartbeat(connection) -> None:
    HEARTBEAT_FILE.touch()
    connection.call_later(15, lambda: _heartbeat(connection))


def consume_forever() -> None:
    connection = pika.BlockingConnection(connection_parameters())
    channel = connection.channel()
    declare_queues(channel)
    channel.basic_qos(prefetch_count=1)
    channel.basic_consume(queue=QUEUE_NAME, on_message_callback=on_message)
    _heartbeat(connection)

    def shutdown(*_):
        global _stop
        _stop = True
        connection.add_callback_threadsafe(channel.stop_consuming)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    log.info("worker démarré", extra={"queue": QUEUE_NAME})
    try:
        channel.start_consuming()
    finally:
        if connection.is_open:
            connection.close()


def main() -> None:
    setup_logging(os.environ.get("LOG_LEVEL", "INFO"))
    start_http_server(METRICS_PORT)
    HEARTBEAT_FILE.touch()
    delay = 2
    while not _stop:
        try:
            consume_forever()
            delay = 2
        except (pika.exceptions.AMQPError, OSError):
            if _stop:
                break
            log.exception("connexion RabbitMQ perdue, nouvelle tentative", extra={"delay": delay})
            time.sleep(delay)
            delay = min(delay * 2, 30)


if __name__ == "__main__":
    main()
