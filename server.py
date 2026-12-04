from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from api import auth, backup, cards, dashboard, decks, exams, pdf, stats, tutor
from core.db import init_db

PROJECT_ROOT = Path(__file__).resolve().parent
IMAGES_DIR = PROJECT_ROOT / "data" / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="StudyFlow", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Phục vụ ảnh sơ đồ của flashcard qua đường dẫn /data/images/...
app.mount("/data/images", StaticFiles(directory=str(IMAGES_DIR)), name="card_images")

# Đăng ký các domain routers
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(exams.router)
app.include_router(decks.router)
app.include_router(cards.router)
app.include_router(pdf.router)
app.include_router(tutor.router)
app.include_router(stats.router)
app.include_router(backup.router)

# Phục vụ Frontend SPA (Production / Render)
DIST_DIR = PROJECT_ROOT / "frontend" / "dist"
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DIST_DIR), html=True), name="spa")