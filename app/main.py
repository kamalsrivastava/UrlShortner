import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .blocklist import seed_blocklist
from .db import connect, disconnect
from .routers import auth, links, redirect, shorten

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await connect()
    await seed_blocklist()
    yield
    await disconnect()


app = FastAPI(
    title="URL Shortener",
    description="Shorten long URLs, redirect with sub-100ms latency, track click analytics.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health", tags=["meta"])
async def health():
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(shorten.router)
app.include_router(links.router)
app.include_router(redirect.router)
