"""Business-logic layer.

Only services (and the worker) may call app.db.gateway.execute_query().
One file per domain, one responsibility per file (spec: development workflow).

M0: intentionally empty. Files arrive with their features:
  auth_service.py (M1A), ingestion_service.py (M1), qa_service.py (M3), …
"""
