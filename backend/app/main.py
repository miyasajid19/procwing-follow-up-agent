"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api.v1.router import api_router

app = FastAPI(
    title="Follow-Up Agent API",
    description=(
        "API for overdue invoice follow-up, customer reply analysis, "
        "human review, and simulated outbound email activity. "
        "The application does not deliver real emails."
    ),
    version="1.0.0",
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "follow-up-agent-api"}
