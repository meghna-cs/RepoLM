"""Central configuration. Paths are relative to this file; secrets come from the environment."""
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def load_dotenv(path=BASE_DIR / ".env"):
    """Minimal .env loader so no extra dependency is needed."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv()

DATA_DIR = BASE_DIR / "data"
DB_PATH = BASE_DIR / "instance" / "issuepilot.db"
MODEL_PATH = BASE_DIR / "models" / "classifier.joblib"
DATASET_PATH = DATA_DIR / "training" / "dataset.jsonl"
RAW_PATH = DATA_DIR / "training" / "dataset.raw.jsonl"
SOURCES_PATH = DATA_DIR / "training" / "sources.json"
EVALUATION_PATH = DATA_DIR / "results" / "evaluation.json"
QUALITY_PATH = DATA_DIR / "results" / "dataset_quality.json"
FINAL_TEST_PATH = DATA_DIR / "training" / "final_test.raw.jsonl"
REPORTED_BASELINE_PATH = DATA_DIR / "reference" / "reported_baseline.json"
DEMO_FIXTURE_PATH = DATA_DIR / "demo" / "synthetic_demo.json"

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
GITHUB_API = "https://api.github.com"
DEMO_REPOSITORY = "streamlit/streamlit"
ISSUE_LIMITS = (100, 200, 300, 500)
CACHE_TTL_SECONDS = 900

PORT = int(os.environ.get("PORT", "5000"))
PUBLIC_DEMO = os.environ.get("PUBLIC_DEMO", "0") == "1"
ALLOWED_HOSTS = {"127.0.0.1", "localhost"} | {
    h.strip().lower() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()}

DUPLICATE_THRESHOLD = 0.40
LOW_CONFIDENCE = 0.45
MIN_EXAMPLES_PER_CLASS = 15
MIN_TOTAL_EXAMPLES = 60
MIN_CLUSTER_ISSUES = 20


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
