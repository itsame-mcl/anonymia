"""Rend importables les modules du dashboard (hors package anonymia).

Le dashboard Streamlit n'est pas un package installé : ses pages ajoutent
elles-mêmes leur répertoire au sys.path. On reproduit ce mécanisme ici pour
tester dashboard/metrics.py sans dépendre de Streamlit.
"""

import sys
from pathlib import Path

_DASHBOARD_DIR = Path(__file__).resolve().parents[2] / "dashboard"
if str(_DASHBOARD_DIR) not in sys.path:
    sys.path.insert(0, str(_DASHBOARD_DIR))
