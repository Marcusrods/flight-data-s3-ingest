import gzip
import json
import os
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated

import boto3
import requests
from fastapi import APIRouter, status
from fastapi.params import Query

from bdi_api.settings import Settings

settings = Settings()

s4 = APIRouter(
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Not found"},
        status.HTTP_422_UNPROCESSABLE_ENTITY: {
            "description": "Something is wrong with the request"
        },
    },
    prefix="/api/s4",
    tags=["s4"],
)

# ──────────────────────────────────────────────────────────────────────
# Helper: scrape available filenames from the ADS-B Exchange listing
# ──────────────────────────────────────────────────────────────────────


def get_file_list_from_source(base_url: str) -> list[str]:
    """Scrape the ADS-B Exchange directory listing page to get .json.gz filenames.

    This parses the HTML page at `base_url` and extracts all href links
    that end with '.json.gz', then returns them sorted in ascending order.
    """
    response = requests.get(base_url, timeout=30)
    response.raise_for_status()

    # The directory listing page contains <a href="FILENAME.json.gz"> links
    filenames = re.findall(r'href="([^"]+\.json\.gz)"', response.text)
    filenames.sort()
    return filenames


# ──────────────────────────────────────────────────────────────────────
# Helper: download one file from source and upload to S3
# ──────────────────────────────────────────────────────────────────────


def _download_single_file(
    filename: str,
    base_url: str,
    s3_bucket: str,
    s3_prefix: str,
) -> tuple[bool, str, str | None]:
    """Download a single .json.gz file from the source URL and upload it to S3.

    Returns a tuple of (success, filename, error_message).
    """
    url = f"{base_url}{filename}"
    s3_key = f"{s3_prefix}{filename}"
    s3_client = boto3.client("s3")

    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()

        s3_client.put_object(
            Bucket=s3_bucket,
            Key=s3_key,
            Body=resp.content,
            ContentType="application/gzip",
        )
        return (True, filename, None)

    except Exception as e:
        return (False, filename, str(e))


# ──────────────────────────────────────────────────────────────────────
# Helper: clean all objects under an S3 prefix (handles pagination)
# ──────────────────────────────────────────────────────────────────────


def _clean_s3_prefix(s3_client, bucket: str, prefix: str) -> None:
    """Delete all objects in S3 under the given prefix.

    Uses a paginator to handle buckets with more than 1000 objects.
    """
    paginator = s3_client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        objects = page.get("Contents", [])
        if not objects:
            continue
        delete_keys = [{"Key": obj["Key"]} for obj in objects]
        s3_client.delete_objects(Bucket=bucket, Delete={"Objects": delete_keys})


# ──────────────────────────────────────────────────────────────────────
# Endpoint: /aircraft/download
# ──────────────────────────────────────────────────────────────────────


@s4.post("/aircraft/download")
def download_data(
    file_limit: Annotated[
        int,
        Query(
            ...,
            description="""
    Limits the number of files to download.
    You must always start from the first the page returns and
    go in ascending order in order to correctly obtain the results.
    I'll test with increasing number of files starting from 100.""",
        ),
    ] = 100,
) -> str:
    """Same as s1 but store to an aws s3 bucket taken from settings
    and inside the path `raw/day=20231101/`

    NOTE: you can change that value via the environment variable `BDI_S3_BUCKET`
    """
    base_url = settings.source_url + "/2023/11/01/"
    s3_bucket = settings.s3_bucket
    s3_prefix = "raw/day=20231101/"
    s3_client = boto3.client("s3")

    # Step 1: Clean the S3 folder (paginated to handle >1000 objects)
    _clean_s3_prefix(s3_client, s3_bucket, s3_prefix)

    # Step 2: Scrape filenames from the source URL directory listing
    all_files = get_file_list_from_source(base_url)
    files_to_download = all_files[:file_limit]

    # Step 3: Download files in parallel and upload to S3
    downloaded = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = [
            executor.submit(
                _download_single_file, fname, base_url, s3_bucket, s3_prefix
            )
            for fname in files_to_download
        ]

        for future in futures:
            success, filename, error = future.result()
            if success:
                downloaded += 1
            else:
                failed += 1

    return "OK"


# ──────────────────────────────────────────────────────────────────────
# Endpoint: /aircraft/prepare
# ──────────────────────────────────────────────────────────────────────


@s4.post("/aircraft/prepare")
def prepare_data() -> str:
    """Obtain the data from AWS s3 and store it in the local `prepared` directory
    as done in s1.

    All the `/api/s1/aircraft/` endpoints should work as usual
    """
    s3_bucket = settings.s3_bucket
    s3_prefix = "raw/day=20231101/"
    prepared_dir = settings.prepared_dir
    s3_client = boto3.client("s3")

    # Step 1: Clean the local prepared folder to avoid stale data
    if os.path.exists(prepared_dir):
        shutil.rmtree(prepared_dir)
    os.makedirs(prepared_dir, exist_ok=True)

    # Step 2: List all raw files in S3 (paginated)
    file_keys: list[str] = []
    paginator = s3_client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=s3_bucket, Prefix=s3_prefix):
        for obj in page.get("Contents", []):
            file_keys.append(obj["Key"])

    # Step 3: Download each file, decompress, and save as JSON locally
    for key in file_keys:
        response = s3_client.get_object(Bucket=s3_bucket, Key=key)
        body = response["Body"].read()

        # Decompress if gzipped (magic bytes \x1f\x8b)
        if body[:2] == b"\x1f\x8b":
            content = gzip.decompress(body)
        else:
            content = body

        # Derive local filename: strip .gz extension if present
        raw_filename = os.path.basename(key)
        if raw_filename.endswith(".gz"):
            raw_filename = raw_filename[: -len(".gz")]

        local_path = os.path.join(prepared_dir, raw_filename)
        with open(local_path, "wb") as f:
            f.write(content)

    return "OK"
