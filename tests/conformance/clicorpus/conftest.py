"""Makes `clicorpus_support` importable: the test directories are not packages."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
