from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import database
from app.errors import DomainError, domain_error_handler
from app.models import Base
from app.routers import catalog, orders, stock


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(database.engine)
    yield


app = FastAPI(
    title="StockSense",
    version="1.0.0",
    description="Multi-warehouse inventory: stock, movements, reservations, transfers.",
    lifespan=lifespan,
)
app.add_exception_handler(DomainError, domain_error_handler)
app.include_router(catalog.router)
app.include_router(stock.router)
app.include_router(orders.router)


@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok"}
