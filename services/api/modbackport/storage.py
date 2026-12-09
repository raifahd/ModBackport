import os
from functools import lru_cache
from time import sleep
from typing import BinaryIO
from uuid import UUID

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

BUCKET = os.getenv("S3_BUCKET", "private-inspections")


@lru_cache
def client():
    return boto3.client(
        "s3",
        endpoint_url=os.getenv("S3_ENDPOINT"),
        aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
        region_name=os.getenv("S3_REGION", "auto"),
        config=Config(s3={"addressing_style": "path"}, connect_timeout=4, read_timeout=10, retries={"total_max_attempts": 2}),
    )


def put(key: str, stream: BinaryIO, size: int, *, media_type: str = "application/java-archive") -> None:
    client().put_object(Bucket=BUCKET, Key=key, Body=stream, ContentLength=size, ContentType=media_type)


def candidate_key(upload_id: UUID) -> str:
    return f"candidates/{upload_id}.jar"


def recovery_key(upload_id: UUID) -> str:
    return f"recovered-sources/{upload_id}.zip"


def adaptation_key(upload_id: UUID) -> str:
    return f"adapted-sources/{upload_id}.zip"


def delete(key: str) -> None:
    client().delete_object(Bucket=BUCKET, Key=key)


def initialize() -> None:
    for attempt in range(25):
        try:
            try:
                client().head_bucket(Bucket=BUCKET)
            except ClientError as error:
                if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                    raise
                client().create_bucket(Bucket=BUCKET)
            return
        except (BotoCoreError, ClientError) as error:
            if attempt == 24:
                raise SystemExit(f"Storage initialization failed ({type(error).__name__})") from None
            sleep(2)


if __name__ == "__main__":
    initialize()
