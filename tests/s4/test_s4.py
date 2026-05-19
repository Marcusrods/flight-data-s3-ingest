import os

import boto3
from fastapi.testclient import TestClient

from bdi_api.settings import Settings

settings = Settings()


class TestS4Student:
    """Student-written tests to validate S4 endpoint behaviour.

    These tests verify that:
    - The download endpoint correctly stores files in S3
    - The prepare endpoint correctly reads from S3 and writes locally
    """

    def test_download_stores_files_in_s3(self, client: TestClient) -> None:
        """After downloading, files should exist in S3 under raw/day=20231101/."""
        with client as client:
            response = client.post("/api/s4/aircraft/download?file_limit=1")
            assert not response.is_error

            s3 = boto3.client("s3")
            result = s3.list_objects_v2(
                Bucket=settings.s3_bucket,
                Prefix="raw/day=20231101/",
            )
            assert "Contents" in result, "No files found in S3 after download"
            assert len(result["Contents"]) >= 1

    def test_download_respects_file_limit(self, client: TestClient) -> None:
        """The number of files in S3 should match the requested file_limit."""
        with client as client:
            limit = 3
            response = client.post(f"/api/s4/aircraft/download?file_limit={limit}")
            assert not response.is_error

            s3 = boto3.client("s3")
            result = s3.list_objects_v2(
                Bucket=settings.s3_bucket,
                Prefix="raw/day=20231101/",
            )
            assert len(result.get("Contents", [])) == limit

    def test_prepare_creates_local_files(self, client: TestClient) -> None:
        """After prepare, local prepared directory should contain JSON files."""
        with client as client:
            # First ensure there are files in S3
            client.post("/api/s4/aircraft/download?file_limit=2")
            # Then prepare
            response = client.post("/api/s4/aircraft/prepare")
            assert not response.is_error

            prepared_dir = settings.prepared_dir
            assert os.path.exists(prepared_dir), "Prepared directory not created"

            files = os.listdir(prepared_dir)
            assert len(files) >= 1, "No files found in prepared directory"

    def test_prepared_files_are_valid_json(self, client: TestClient) -> None:
        """Each prepared file should be valid, parseable JSON."""
        import json

        with client as client:
            client.post("/api/s4/aircraft/download?file_limit=1")
            client.post("/api/s4/aircraft/prepare")

            prepared_dir = settings.prepared_dir
            json_files = [f for f in os.listdir(prepared_dir) if f.endswith(".json")]
            assert len(json_files) >= 1, "No JSON files in prepared dir"

            for fname in json_files:
                fpath = os.path.join(prepared_dir, fname)
                with open(fpath) as f:
                    data = json.load(f)
                assert "aircraft" in data, f"Missing 'aircraft' key in {fname}"


class TestItCanBeEvaluated:
    """Validation tests to ensure the instructor can evaluate the exercise.

    Do not modify these tests! They must all pass or the grade is 0.
    """

    def test_download(self, client: TestClient) -> None:
        with client as client:
            response = client.post("/api/s4/aircraft/download?file_limit=1")
            assert not response.is_error, "Error at the download endpoint"

    def test_prepare(self, client: TestClient) -> None:
        with client as client:
            response = client.post("/api/s4/aircraft/prepare")
            assert not response.is_error, "Error at the prepare endpoint"
