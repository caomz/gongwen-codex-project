import os
from pathlib import Path
os.environ.setdefault("GONGWEN_CLUSTER_ROOT", str(Path(__file__).resolve().parents[1]))

os.environ.setdefault("GONGWEN_TEST_ROOT", str(Path(__file__).resolve().parents[1]))
