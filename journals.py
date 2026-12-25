"""Local simulation accounts. Each write checks the last loaded revision."""
from contextlib import closing
from datetime import date
import os
from pathlib import Path
import sqlite3
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/journals")
db = Path(os.environ.get("REPLAY_TRAINING_DB", "data/training.sqlite"))


class Point(BaseModel):
    day: date
    at: int = Field(ge=0, le=86399)
    code: str
    name: str


class Fill(Point):
    side: Literal["买入", "卖出"]
    price: int = Field(gt=0)
    qty: int = Field(gt=0)
    fee: int = Field(default=0, ge=0)
    reference: int | None = None
    tag: str = ""


class Note(Point):
    text: str


class Score(BaseModel):
    equity: int
    profit: int
    count: int
    estimated: bool


class Journal(BaseModel):
    fills: list[Fill]
    notes: list[Note]
    scores: dict[date, Score]


class Create(BaseModel):
    name: str = Field(min_length=1, max_length=32, pattern=r"\S")
    journal: Journal


def connect():
    db.parent.mkdir(exist_ok=True, parents=True)
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS accounts(
        id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,
        revision INTEGER NOT NULL, payload TEXT NOT NULL)""")
    return con


@router.get("")
def accounts():
    with closing(connect()) as con:
        return [dict(r) for r in con.execute("SELECT id,name FROM accounts ORDER BY id")]


@router.post("")
def create(body: Create):
    with closing(connect()) as con, con:
        try:
            result = con.execute("INSERT INTO accounts(name,revision,payload) VALUES (?,1,?)",
                                 (body.name.strip(), body.journal.model_dump_json(exclude_none=True)))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "账户名称已存在") from exc
        return {"id": result.lastrowid, "name": body.name.strip()}


@router.get("/{account}")
def read(account: int):
    with closing(connect()) as con:
        row = con.execute("SELECT revision,payload FROM accounts WHERE id=?", (account,)).fetchone()
        if not row:
            raise HTTPException(404, "未找到账户")
        return dict(revision=row["revision"], journal=Journal.model_validate_json(row["payload"]))


@router.put("/{account}")
def save(account: int, revision: int, journal: Journal):
    with closing(connect()) as con, con:
        result = con.execute("""UPDATE accounts SET payload=?, revision=revision+1
                                WHERE id=? AND revision=?""",
                             (journal.model_dump_json(exclude_none=True), account, revision))
        if not result.rowcount:
            raise HTTPException(409, "账户版本已变化，请另存副本，避免覆盖其他窗口的记录")
        return {"revision": revision+1}
