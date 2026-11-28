import base64
import binascii
import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from image_validation import validate_jpeg_bytes
from security import require_same_origin

ROOT = Path(__file__).resolve().parent
MAX_RECORD_BYTES = 25 * 1024 * 1024
PHOTO_PREFIX = "data:image/jpeg;base64,"
LEGACY_PHOTO_MODEL = "nvidia/nemotron-3.5-super-vl:free"
LEGACY_TEXT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
PHOTO_MODEL = "qwen/qwen3.8-flash"
TEXT_MODEL = "qwen/qwen3.8-flash"

SurveyId = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")]


router = APIRouter(prefix="/api/surveys", dependencies=[Depends(require_same_origin)])


class SurveyContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=80)
    sun: str = Field(default="", max_length=40)
    details: str = Field(default="", max_length=1800)
    question: str = Field(default="", max_length=700)
    photo: str | None = Field(default=None, max_length=4_200_025)
    savedAt: int = Field(default=0, ge=0, le=8_640_000_000_000_000)

    @field_validator("photo")
    @classmethod
    def jpeg_data_url(cls, photo: str | None) -> str | None:
        if photo is not None:
            if not photo.startswith(PHOTO_PREFIX + "/9j/"):
                raise ValueError("Expected a JPEG data URL")
            try:
                validate_jpeg_bytes(base64.b64decode(photo[len(PHOTO_PREFIX):], validate=True))
            except (binascii.Error, ValueError) as error:
                raise ValueError("Expected a complete JPEG image") from error
        return photo


class FollowupEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=700)
    text: str = Field(min_length=1, max_length=16_000)
    savedAt: int = Field(default=0, ge=0, le=8_640_000_000_000_000)
    model: str = Field(default=LEGACY_TEXT_MODEL, max_length=160)
    editorModel: str = Field(default="", max_length=160)


class AnalysisEntry(SurveyContext):
    text: str = Field(max_length=16_000)
    model: str = Field(default=LEGACY_PHOTO_MODEL, max_length=160)
    editorModel: str = Field(default="", max_length=160)
    followups: list[FollowupEntry] = Field(default_factory=list, max_length=30)


class SurveyRecord(SurveyContext):
    id: SurveyId
    version: int = Field(default=0, ge=0, le=2_000_000_000)
    notes: str = Field(default="", max_length=4000)
    checks: list[Annotated[str, Field(max_length=80)]] = Field(default_factory=list, max_length=5)
    result: str = Field(default="", max_length=16_000)
    history: list[AnalysisEntry] = Field(default_factory=list, max_length=100)
    draft: bool = False

    @field_validator("id")
    @classmethod
    def allowed_id(cls, value: str) -> str:
        if value in {"backup", "import", ".", ".."}:
            raise ValueError("Reserved record ID")
        return value


@contextmanager
def connect():
    configured_path = os.environ.get("ECOARCH_DB_PATH")
    path = Path(configured_path) if configured_path else ROOT / "data" / "ecoarch.sqlite3"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=8)) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute("""
                CREATE TABLE IF NOT EXISTS surveys (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    city TEXT NOT NULL,
                    saved_at INTEGER NOT NULL,
                    version INTEGER NOT NULL,
                    draft INTEGER NOT NULL,
                    document TEXT NOT NULL
                )
            """)
            yield connection
    except (sqlite3.DatabaseError, OSError):
        raise HTTPException(
            503, "Журнал недоступен. Проверьте доступ к папке данных и повторите действие."
        ) from None


def full_record(row: sqlite3.Row) -> dict:
    return {**json.loads(row["document"]), "version": row["version"]}


async def parse_record(request: Request) -> SurveyRecord:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Отправьте карточку в формате JSON.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_RECORD_BYTES:
            raise HTTPException(413, "Карточка слишком большая для сохранения.")
        body.extend(chunk)
    try:
        return await run_in_threadpool(SurveyRecord.model_validate_json, body)
    except ValidationError:
        raise HTTPException(422, "Проверьте поля карточки, фото и историю разборов.") from None


def document_values(record: SurveyRecord) -> tuple:
    return (
        record.title,
        record.city,
        record.savedAt,
        int(record.draft),
        record.model_dump_json(exclude={"version"}),
    )


def insert_if_absent(connection: sqlite3.Connection, record: SurveyRecord) -> bool:
    operation = connection.execute("""
        INSERT INTO surveys (title, city, saved_at, draft, document, id, version)
        VALUES (?, ?, ?, ?, ?, ?, 1)
        ON CONFLICT(id) DO NOTHING
    """, (*document_values(record), record.id))
    return operation.rowcount == 1


def conflict() -> None:
    raise HTTPException(409, "Карточка изменилась на другом устройстве. Откройте последнюю версию.")


@router.get("")
def list_records():
    with connect() as connection:
        rows = connection.execute("""
            SELECT id, title, city, saved_at AS savedAt, version, draft
            FROM surveys ORDER BY saved_at DESC, id
        """).fetchall()
    return {"records": [{**dict(row), "draft": bool(row["draft"])} for row in rows]}


@router.get("/backup")
def backup():
    with connect() as connection:
        rows = connection.execute("SELECT document, version FROM surveys ORDER BY saved_at DESC, id").fetchall()
    return {"schema": 1, "records": [full_record(row) for row in rows]}


def import_record(record: SurveyRecord) -> dict:
    with connect() as connection:
        inserted = insert_if_absent(connection, record)
    return {"imported": inserted}


@router.post("/import")
async def import_survey(request: Request):
    record = await parse_record(request)
    return await run_in_threadpool(import_record, record)


@router.get("/{survey_id}")
def get_survey(survey_id: SurveyId):
    with connect() as connection:
        row = connection.execute(
            "SELECT document, version FROM surveys WHERE id = ?", (survey_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Карточка не найдена.")
    return full_record(row)


def store_survey(record: SurveyRecord) -> dict:
    record.savedAt = int(time.time() * 1000)
    if not record.draft and not record.title.strip():
        raise HTTPException(422, "Введите название обследования.")
    with connect() as connection:
        if record.version == 0:
            if not insert_if_absent(connection, record):
                conflict()
        else:
            update = connection.execute("""
                UPDATE surveys
                SET title = ?, city = ?, saved_at = ?, draft = ?, document = ?, version = version + 1
                WHERE id = ? AND version = ?
            """, (*document_values(record), record.id, record.version))
            if update.rowcount != 1:
                conflict()
    return {**record.model_dump(), "version": record.version + 1}


@router.put("/{survey_id}")
async def put_survey(survey_id: SurveyId, request: Request):
    record = await parse_record(request)
    if survey_id != record.id:
        raise HTTPException(422, "Идентификатор карточки не совпадает.")
    return await run_in_threadpool(store_survey, record)


@router.delete("/{survey_id}")
def delete_survey(survey_id: SurveyId, version: Annotated[int, Field(ge=1)]):
    with connect() as connection:
        deleted = connection.execute("DELETE FROM surveys WHERE id = ? AND version = ?", (survey_id, version))
        if deleted.rowcount != 1:
            if connection.execute("SELECT 1 FROM surveys WHERE id = ?", (survey_id,)).fetchone():
                conflict()
            raise HTTPException(404, "Карточка не найдена.")
    return {"deleted": True}
