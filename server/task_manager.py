"""Task queue and state management with SQLite persistence."""

import sqlite3
import json
import time
import logging
from enum import Enum
from dataclasses import dataclass, asdict
from typing import Optional
from pathlib import Path

from config import DB_PATH

logger = logging.getLogger(__name__)


class TaskStatus(str, Enum):
    PENDING = "pending"
    DOWNLOADING = "downloading"
    SEGMENTING = "segmenting"
    TRANSCRIBING = "transcribing"
    POST_PROCESSING = "post_processing"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class Task:
    id: str
    url: str
    status: TaskStatus
    progress: float  # 0.0 - 1.0
    created_at: float
    updated_at: float
    vtt_path: Optional[str] = None
    error: Optional[str] = None
    segments_total: int = 0
    segments_done: int = 0


def _init_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            status TEXT NOT NULL,
            progress REAL DEFAULT 0.0,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            vtt_path TEXT,
            error TEXT,
            segments_total INTEGER DEFAULT 0,
            segments_done INTEGER DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()


_init_db()


def _row_to_task(row) -> Task:
    return Task(
        id=row[0], url=row[1], status=TaskStatus(row[2]),
        progress=row[3], created_at=row[4], updated_at=row[5],
        vtt_path=row[6], error=row[7],
        segments_total=row[8], segments_done=row[9],
    )


def create_task(task_id: str, url: str) -> Task:
    now = time.time()
    task = Task(
        id=task_id, url=url, status=TaskStatus.PENDING,
        progress=0.0, created_at=now, updated_at=now,
    )
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute(
        "INSERT OR REPLACE INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?)",
        (task.id, task.url, task.status.value, task.progress,
         task.created_at, task.updated_at, task.vtt_path, task.error,
         task.segments_total, task.segments_done),
    )
    conn.commit()
    conn.close()
    return task


def get_task(task_id: str) -> Optional[Task]:
    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,))
    row = cur.fetchone()
    conn.close()
    return _row_to_task(row) if row else None


def update_task(task_id: str, **kwargs):
    kwargs["updated_at"] = time.time()
    sets = ", ".join(f"{k}=?" for k in kwargs)
    vals = list(kwargs.values()) + [task_id]
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute(f"UPDATE tasks SET {sets} WHERE id=?", vals)
    conn.commit()
    conn.close()


def list_tasks(limit: int = 20) -> list[Task]:
    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,))
    tasks = [_row_to_task(r) for r in cur.fetchall()]
    conn.close()
    return tasks
