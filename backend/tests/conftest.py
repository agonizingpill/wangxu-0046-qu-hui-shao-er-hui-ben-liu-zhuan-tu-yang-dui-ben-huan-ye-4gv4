import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("DATABASE_URL", "postgresql://wangxu@127.0.0.1:15432/wangxu_test")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
os.environ.setdefault("PROJECT_ID", "wangxu-0046-test")
os.environ.setdefault("JWT_SECRET", "test-secret-key-with-at-least-32-chars!")
os.environ.setdefault("SEED_DEMO", "true")
