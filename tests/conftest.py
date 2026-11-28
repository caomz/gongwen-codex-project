"""Keep independent acceptance tests pointed at this isolated project, never a live vault."""
import os
from pathlib import Path
os.environ['GONGWEN_PROJECT']=str(Path(__file__).resolve().parents[1])
