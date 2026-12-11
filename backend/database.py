"""SQLite 적재 허브: weather_logs 테이블 생성 및 안전한(파라미터 바인딩) CRUD."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DB_PATH = Path(__file__).resolve().parent / "weather_logs.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS weather_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    temperature REAL NOT NULL,
    condition   TEXT NOT NULL,
    timestamp   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_weather_logs_timestamp ON weather_logs (timestamp);
"""


@contextmanager
def connect(path: Path = DB_PATH) -> Iterator[sqlite3.Connection]:
    """성공 시 commit, 예외 시 rollback 후 연결을 닫는다."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db(path: Path = DB_PATH) -> None:
    """DB 파일과 테이블이 없으면 생성한다 (이미 있으면 아무 일도 하지 않음)."""
    with connect(path) as conn:
        conn.executescript(SCHEMA)


def insert_weather_log(temperature: float, condition: str, timestamp: str, path: Path = DB_PATH) -> int:
    with connect(path) as conn:
        cur = conn.execute(
            "INSERT INTO weather_logs (temperature, condition, timestamp) VALUES (?, ?, ?)",
            (temperature, condition, timestamp),
        )
        return int(cur.lastrowid)


def fetch_weather_logs(limit: int = 50, path: Path = DB_PATH) -> list[dict]:
    """최신순으로 기상 적재 이력을 조회한다."""
    with connect(path) as conn:
        rows = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
