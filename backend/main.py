import logging
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Secrets live in the project-root .env.local (git-ignored); backend/.env can override for local runs.
ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env.local")
load_dotenv(Path(__file__).resolve().parent / ".env", override=True)

from api import analyze_routes  # noqa: E402  (needs the env loaded first)
from services.repository import PostgisHazardRepository, RepositoryUnavailable  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("minar")

app = FastAPI(
    title="MinaR Backend",
    description="REST API for hazard analysis, AI risk summaries and monitoring.",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

app.include_router(analyze_routes.router, prefix="/api", tags=["AI risk analysis"])

# Earlier prototype endpoints. They need torch / langchain and still return placeholder data,
# so they are only mounted when those packages are installed.
try:
    from api import ai_routes, vision_routes

    app.include_router(ai_routes.router, prefix="/api/ai", tags=["Prototype: LLM chat"])
    app.include_router(vision_routes.router, prefix="/api/vision", tags=["Prototype: vision"])
except ImportError as exc:
    log.info("prototype routes not mounted (%s)", exc)


@app.get("/")
@app.get("/health")
def health_check():
    try:
        db_ok = PostgisHazardRepository().ping()
    except RepositoryUnavailable:
        db_ok = False
    return {"status": "operational" if db_ok else "degraded", "database": "up" if db_ok else "down"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
