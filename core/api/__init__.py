"""API layer - REST and GraphQL for Intelligence Platform (P2 future)"""
# FROZEN: out of scope (infra) - see PRODUCT_SCOPE.md. Do not extend. Removal requires owner approval.

from .rest_api import create_app, DrillMasterAPI

__all__ = ["create_app", "DrillMasterAPI"]
