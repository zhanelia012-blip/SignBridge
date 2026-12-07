from __future__ import annotations

import sqlite3
from dataclasses import astuple, dataclass, replace
from pathlib import Path


@dataclass
class Phrase:
    phrase_id: str
    text: str
    category: str
    direction: str = "К → Қ"
    text_language: str = "Қазақша"
    sign_language: str = "Қазақ ым тілі"
    video_status: str = "Видео жоқ"


SEED = [
    Phrase("SB-001", "Маған қызметкердің көмегі керек.", "Көмек"),
    Phrase("SB-002", "Талонды қайдан алуға болады?", "ЦОН"),
    Phrase("SB-003", "Қайталаңыз.", "Жалпы"),
    Phrase("SB-004", "Мен қызмет ақысын төлегім келеді.", "Касса"),
    Phrase("SB-005", "Маған анықтама керек.", "Банк"),
    Phrase("SB-006", "Маманның кабинеті қайда?", "Медицина"),
    Phrase("SB-007", "Қызметкер жаныңызға келіп, көмектеседі.", "Көмек", "Қ → К"),
    Phrase("SB-008", "Талон алыңыз.", "ЦОН", "Қ → К"),
    Phrase("SB-009", "Мен көмек сұраймын.", "Көмек"),
    Phrase("SB-010", "Жүгінгеніңізге рақмет.", "Жалпы", "Қ → К"),
]


class PhraseStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.create_function("casefold", 1, str.casefold, deterministic=True)
        self._setup()

    def _setup(self) -> None:
        with self.connection:
            self.connection.execute("BEGIN IMMEDIATE")
            exists = self.connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'phrases'"
            ).fetchone()
            if exists:
                if self.connection.execute("PRAGMA user_version").fetchone()[0] == 0:
                    self._migrate_staff_directions()
                return
            self.connection.execute(
                """
                CREATE TABLE phrases (
                    phrase_id TEXT PRIMARY KEY,
                    text TEXT NOT NULL,
                    category TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    text_language TEXT NOT NULL,
                    sign_language TEXT NOT NULL,
                    video_status TEXT NOT NULL
                )
                """
            )
            self.connection.executemany(
                "INSERT INTO phrases VALUES (?, ?, ?, ?, ?, ?, ?)",
                [astuple(p) for p in SEED],
            )
            self.connection.execute("PRAGMA user_version = 1")

    def _migrate_staff_directions(self) -> None:
        # Match the original shipped rows, independent of any future seed changes.
        self.connection.executemany(
            """UPDATE phrases SET direction = 'Қ → К'
               WHERE (phrase_id, text, category) = (?, ?, ?)
                 AND direction = 'К → Қ' AND text_language = 'Қазақша'
                 AND sign_language = 'Қазақ ым тілі' AND video_status = 'Видео жоқ'""",
            [
                ("SB-007", "Қызметкер жаныңызға келіп, көмектеседі.", "Көмек"),
                ("SB-008", "Талон алыңыз.", "ЦОН"),
                ("SB-010", "Жүгінгеніңізге рақмет.", "Жалпы"),
            ],
        )
        self.connection.execute("PRAGMA user_version = 1")

    def all(self, query: str = "", category: str = "Барлығы") -> list[Phrase]:
        sql = "SELECT * FROM phrases WHERE (instr(casefold(text), ?) OR instr(casefold(phrase_id), ?))"
        needle = query.strip().casefold()
        args: list[str] = [needle, needle]
        if category != "Барлығы":
            sql += " AND category = ?"
            args.append(category)
        sql += " ORDER BY phrase_id"
        rows = self.connection.execute(sql, args).fetchall()
        return [Phrase(**dict(row)) for row in rows]

    def get(self, phrase_id: str) -> Phrase | None:
        row = self.connection.execute("SELECT * FROM phrases WHERE phrase_id = ?", (phrase_id,)).fetchone()
        return Phrase(**dict(row)) if row else None

    def create(self, text: str, category: str, direction: str, video_status: str) -> Phrase:
        """Allocate the next catalogue ID and insert while holding the same write lock."""
        with self.connection:
            self.connection.execute("BEGIN IMMEDIATE")
            highest = self.connection.execute(
                """SELECT MAX(CAST(substr(phrase_id, 4) AS INTEGER)) FROM phrases
                   WHERE phrase_id GLOB 'SB-[0-9]*'
                     AND substr(phrase_id, 4) NOT GLOB '*[^0-9]*'"""
            ).fetchone()[0] or 0
            phrase = Phrase(f"SB-{highest + 1:03d}", text, category, direction, video_status=video_status)
            phrase = self._validate(phrase)
            self.connection.execute("INSERT INTO phrases VALUES (?, ?, ?, ?, ?, ?, ?)", astuple(phrase))
        return phrase

    @staticmethod
    def _validate(phrase: Phrase) -> Phrase:
        phrase = replace(phrase, text=phrase.text.strip(), category=phrase.category.strip())
        if not phrase.text:
            raise ValueError("Фраза мәтінін енгізіңіз.")
        if not phrase.category or phrase.category == "Барлығы":
            raise ValueError("Фразаға жеке санат таңдаңыз немесе жаңа санат атауын жазыңыз.")
        return phrase

    def update(self, previous: Phrase, text: str, category: str, direction: str, video_status: str) -> None:
        changed = self._validate(
            replace(previous, text=text, category=category, direction=direction, video_status=video_status)
        )
        with self.connection:
            result = self.connection.execute(
                """UPDATE phrases SET text=?, category=?, direction=?, video_status=?
                   WHERE (phrase_id,text,category,direction,text_language,sign_language,video_status)
                       = (?,?,?,?,?,?,?)""",
                (changed.text, changed.category, changed.direction, changed.video_status, *astuple(previous)),
            )
            if not result.rowcount:
                raise ValueError("Бұл фраза басқа терезеде өзгертілді немесе жойылды. Каталогтан қайта ашыңыз.")

    def upsert(self, phrase: Phrase) -> None:
        self.connection.execute(
            """
            INSERT INTO phrases VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(phrase_id) DO UPDATE SET
              text=excluded.text,
              category=excluded.category,
              direction=excluded.direction,
              text_language=excluded.text_language,
              sign_language=excluded.sign_language,
              video_status=excluded.video_status
            """,
            tuple(phrase.__dict__.values()),
        )
        self.connection.commit()

    def delete(self, phrase_id: str, *, expected: Phrase | None = None) -> None:
        with self.connection:
            if expected is None:
                self.connection.execute("DELETE FROM phrases WHERE phrase_id = ?", (phrase_id,))
                return
            result = self.connection.execute(
                """DELETE FROM phrases WHERE phrase_id = ? AND
                      (phrase_id,text,category,direction,text_language,sign_language,video_status)
                      = (?,?,?,?,?,?,?)""",
                (phrase_id, *astuple(expected)),
            )
            if not result.rowcount:
                raise ValueError("Фраза басқа терезеде өзгертілді немесе жойылды. Жазбаны қайта таңдаңыз.")

    def categories(self) -> list[str]:
        rows = self.connection.execute("SELECT DISTINCT category FROM phrases ORDER BY category").fetchall()
        return [r[0] for r in rows]

    def close(self) -> None:
        self.connection.close()
