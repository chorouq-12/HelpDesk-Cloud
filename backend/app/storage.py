"""Accès au stockage objet. S3 AWS en production (identifiants via le rôle IAM
du pod, aucune clé statique), MinIO en local (endpoint + clés)."""

import logging

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app import config

log = logging.getLogger(__name__)

S3_BUCKET = config.S3_BUCKET

_kwargs = {
    "region_name": config.S3_REGION,
    "config": Config(signature_version="s3v4", s3={"addressing_style": "path"}),
}
if config.S3_ENDPOINT:
    _kwargs["endpoint_url"] = config.S3_ENDPOINT
if config.S3_ACCESS_KEY and config.S3_SECRET_KEY:
    _kwargs["aws_access_key_id"] = config.S3_ACCESS_KEY
    _kwargs["aws_secret_access_key"] = config.S3_SECRET_KEY

s3_client = boto3.client("s3", **_kwargs)


def create_bucket() -> None:
    """Crée le bucket s'il manque (développement local uniquement)."""
    try:
        s3_client.head_bucket(Bucket=S3_BUCKET)
    except ClientError:
        s3_client.create_bucket(Bucket=S3_BUCKET)
        log.info("bucket créé", extra={"bucket": S3_BUCKET})


def upload_file(file, object_name: str) -> str:
    extra = {"ServerSideEncryption": config.S3_SSE} if config.S3_SSE else None
    s3_client.upload_fileobj(file, S3_BUCKET, object_name, ExtraArgs=extra)
    return object_name


def download_file(object_name: str):
    return s3_client.get_object(Bucket=S3_BUCKET, Key=object_name)["Body"]


def delete_file(object_name: str) -> None:
    s3_client.delete_object(Bucket=S3_BUCKET, Key=object_name)
