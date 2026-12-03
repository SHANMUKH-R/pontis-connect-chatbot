"""The model demo: fixed questions about a fictional organization, with the safety layers off and on.

Used by the terminal script (demo/model_demo.py) and by the demo routes that the presentation page
calls. The questions and the fictional pages live here, in the package, so the hosted backend has
them too.
"""

from pontis_chat.demo.cases import ARMS, CASES, KNOWLEDGE_BASE, ORG_NAME, summarize
from pontis_chat.demo.runner import DemoBudgetSpent, DemoRunner, DemoUnavailable

__all__ = ["ARMS", "CASES", "KNOWLEDGE_BASE", "ORG_NAME", "DemoBudgetSpent", "DemoRunner", "DemoUnavailable", "summarize"]
