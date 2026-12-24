import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import os

os.environ["TUNISHOP_SANS_ACTIONS"] = "1"        # les tests de l'application ne chargent pas Django
