from contextlib import closing
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app import journal

Preference = Literal["auto", "llama3.2:3b", "llama3.1:8b"]


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    classify: Preference = "auto"
    summarize: Preference = "auto"
    answer: Preference = "auto"
    extract: Preference = "auto"
    brief_limit: int = Field(default=600, ge=1, le=20000)
    long_limit: int = Field(default=1200, ge=1, le=20000)
    detect_complexity: bool = True
    fallback: bool = True


def load() -> Rules:
    with closing(journal.connect()) as db:
        row = db.execute("SELECT settings FROM routing WHERE id=1").fetchone()
        return Rules.model_validate_json(row[0]) if row else Rules()


def save(settings: Rules) -> Rules:
    with closing(journal.connect()) as db, db:
        db.execute("INSERT OR REPLACE INTO routing VALUES (1, ?)", (settings.model_dump_json(),))
    return settings
