"""Vercel HTTP entry point. Streamlit's equivalent is app.py."""

from datetime import date
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from src.engine import ROOT, SPEC, connect, health, brief, ask_metrics, json

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


class Request(BaseModel):
    question: str = Field(min_length=1, max_length=350)


@app.get("/api/pulse")
def inspect(
    action: str = "",
    start: date = date(2017, 1, 1),
    end: date = date(2018, 8, 31),
    day: date | None = None,
    category: str = "All",
):
    if action == "governance":
        return {
            "spec": SPEC,
            "evaluation": json.loads((ROOT / "data/evaluation.json").read_text()),
        }
    with connect() as db:
        data = health(
            db,
            dict(
                start=str(start),
                end=str(end),
                category=category,
                day=str(day) if day else None,
            ),
        )
    if action == "brief":
        data.update(brief(data))
    return data


@app.post("/api/pulse")
def chat(payload: Request):
    with connect() as db:
        return ask_metrics(db, payload.question)


if (ROOT / "public").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "public", html=True), name="web")
