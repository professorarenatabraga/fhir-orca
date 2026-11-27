"""
The E1 Executor is the first thing under experiment/ that calls REAL app/
production code directly (PlanService, ExtractionService,
QuestionnaireResponseBuilder, ConversationService's gate policy functions —
by design, per EXPERIMENT_PROTOCOL.md §5.1: B/C must share the identical
pre-gate pipeline production actually runs, not a harness reimplementation)
— so, unlike every other experiment/*/tests/ package, its tests need
app/'s 'src' package importable. Scoped to this test package only, not a
repo-wide conftest.
"""
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[3] / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
