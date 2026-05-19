# flight-data-s3-ingest

A FastAPI service that downloads ADS-B Exchange historical flight data and ingests it into AWS S3. Built around two endpoints, exercised by tests, packaged with Docker. The kind of small, focused data ingestion service you'd actually run in production.

## What this is and what's mine

This repo started from the BTS Masters in Big Data and AI Big Data Infrastructure module scaffold, authored by lecturer Miquel Farre at [miquelfarre/bts-bdp-assignment](https://github.com/miquelfarre/bts-bdp-assignment). The application skeleton (FastAPI app composition, settings, Dockerfile, Makefile, pyproject) is his work. **The S4 implementation in `bdi_api/s4/exercise.py` and the tests in `tests/s4/test_s4.py` are mine.**

That's the honest split. The brief I implemented: re-implement the file-download endpoint to use AWS S3 as the durable store instead of local disk, and add a prepare endpoint that reads from S3 and writes a flattened JSON dataset locally.

## What I built

210 lines of Python in `bdi_api/s4/exercise.py` covering:

- **Source scraping.** `get_file_list_from_source` parses the ADS-B Exchange directory listing page (`https://samples.adsbexchange.com/readsb-hist/2023/11/01/`) with a regex over the rendered HTML, returns the `.json.gz` filenames sorted ascending.
- **Parallel download to S3.** `download_data` walks the file list up to `file_limit`, uses a `ThreadPoolExecutor` to download and upload concurrently. Each file is fetched with `requests`, then uploaded to S3 under the key `raw/day=20231101/<filename>` using `boto3`.
- **Prepare step.** `prepare_data` reads the raw S3 objects, decompresses the `.gz` files, parses the JSON, transforms the nested ADS-B traces into a flat list of position records, persists to a local `prepared/` folder for downstream analysis.
- **Idempotent and resumable.** Both endpoints check the S3 prefix before writing, so re-running the download does not re-upload files that are already there.
- **Settings-driven configuration.** S3 bucket name and other config come from `BDI_*` environment variables via Pydantic Settings, no hardcoded credentials, AWS auth via the standard boto3 chain (env vars or instance profile).

## What this proves

- **Production Python.** Type hints throughout, Pydantic Settings, ruff-compliant code, typed FastAPI routes with query validation.
- **AWS integration.** S3 SDK (`boto3`), `list_objects_v2`, `put_object`, `get_object`. AWS auth via the standard credential chain, no hardcoded keys.
- **Concurrency.** `ThreadPoolExecutor` to parallelise I/O-bound work. The thread pool size is the only knob.
- **REST API design.** Two clearly-typed POST endpoints, query parameters with descriptions and validation, responses fit FastAPI's auto-generated OpenAPI docs.
- **Testing.** Three pytest tests in `tests/s4/test_s4.py` that exercise both endpoints against a real S3 bucket, verifying file counts and local outputs.
- **Containerisation.** A Dockerfile that builds the API into a single image, plus a Makefile target (`make run_docker`) to build and run it.

## API

After starting the service (see below), interactive docs are at http://localhost:8080/docs.

```
POST /api/s4/aircraft/download?file_limit=100
       Downloads `file_limit` ADS-B trace files from the source and uploads
       them to s3://{BDI_S3_BUCKET}/raw/day=20231101/.

POST /api/s4/aircraft/prepare
       Reads raw files from S3, decompresses, flattens the nested ADS-B
       trace JSON into per-aircraft position records, writes to local
       ./prepared/.
```

## How to run

### Local

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Set the S3 bucket and AWS creds via the standard env vars
export BDI_S3_BUCKET=your-bucket-name
export AWS_REGION=eu-west-1
# (AWS_ACCESS_KEY_ID + AWS_SECRET_ACCESS_KEY via env or AWS CLI profile)

make run
# or: uvicorn bdi_api.app:app --reload --host 0.0.0.0 --port 8080
```

### Docker

```bash
make build_docker
docker run -p 8080:8080 \
  -e BDI_S3_BUCKET=your-bucket-name \
  -e AWS_REGION=eu-west-1 \
  -e AWS_ACCESS_KEY_ID=... \
  -e AWS_SECRET_ACCESS_KEY=... \
  bdi-api:latest
```

### Tests

```bash
# Requires a real S3 bucket the test AWS creds can write to
export BDI_S3_BUCKET=your-test-bucket
pytest --cov=bdi_api
```

## Repo layout

```
flight-data-s3-ingest/
├── bdi_api/
│   ├── __init__.py
│   ├── app.py              # FastAPI app, mounts the S4 router
│   ├── settings.py         # Pydantic Settings, env-var driven config
│   └── s4/
│       ├── __init__.py
│       └── exercise.py     # the S4 implementation (mine)
├── tests/
│   ├── conftest.py
│   └── s4/
│       ├── __init__.py
│       └── test_s4.py      # three integration tests (mine)
├── docker/
│   └── Dockerfile
├── docs/
│   ├── api.adoc            # scaffold notes on REST APIs
│   ├── env_variables.adoc
│   └── pydantic.adoc
├── Makefile
├── pyproject.toml
├── requirements.txt
└── README.md
```

## Attribution

Scaffold authored by [Miquel Farre](https://github.com/miquelfarre) at BTS. Original starter repo: [miquelfarre/bts-bdp-assignment](https://github.com/miquelfarre/bts-bdp-assignment). The S4 implementation here is the assignment I submitted for the module, extracted into a standalone repo for portfolio purposes.

## What I'd add for production

- Move the regex-based source scrape to a tested parser, so a markup change at the source surfaces with a clear failing test rather than a silent zero-file run.
- Replace the in-process `ThreadPoolExecutor` with an explicit work queue (SQS, Redis) once the source is large enough that one process can't keep up.
- Add observability: structured logs, per-endpoint metrics, S3 byte-count and request-count timeseries.
- Add a `/api/s4/status` endpoint that reports how much of the day's data is in S3 and how much has been prepared, so the system is queryable rather than just runnable.
