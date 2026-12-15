import sys
from pathlib import Path


_ACCOUNT_SERVICE_DIR = str(Path(__file__).resolve().parents[1] / "account_service")
if _ACCOUNT_SERVICE_DIR not in sys.path:
    sys.path.insert(0, _ACCOUNT_SERVICE_DIR)
