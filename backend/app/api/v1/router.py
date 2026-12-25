from fastapi import APIRouter

from app.api.v1.endpoints import (
    audit_logs,
    customers,
    dashboard,
    emails,
    invoices,
    replies,
    reviews,
    workers,
)

api_router = APIRouter()
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
api_router.include_router(customers.router, prefix="/customers", tags=["customers"])
api_router.include_router(invoices.router, prefix="/invoices", tags=["invoices"])
api_router.include_router(replies.router, prefix="/replies", tags=["customer replies"])
api_router.include_router(
    emails.router, prefix="/outbound-emails", tags=["simulated emails"]
)
api_router.include_router(reviews.router, prefix="/review-queue", tags=["human review"])
api_router.include_router(audit_logs.router, prefix="/audit-logs", tags=["audit logs"])
api_router.include_router(workers.router, prefix="/workers", tags=["workers"])
