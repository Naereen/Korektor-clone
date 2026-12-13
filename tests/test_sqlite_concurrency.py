"""SQLite concurrency and recovery tests for project-local databases.

These tests use only sqlite3, threading, and temporary directories.
"""

import os
import sqlite3
import threading
import time

import pytest

from correct_ai.database import (backup_project_db, begin_immediate, get_db, init_db, project_key,
                                 project_lock, replace_corrections_for_copy, restore_atomic,
                                 retry_locked, verify_sqlite_database)


def seed_project(project, copy_ids=(1,), bareme_ids=(1,)):
    conn = get_db(str(project))
    init_db(conn)
    conn.executemany("INSERT OR IGNORE INTO copies (id) VALUES (?)", [(i,) for i in copy_ids])
    conn.executemany(
        "INSERT OR IGNORE INTO bareme (id, question, type_qcm, points) " "VALUES (?, ?, 0, 1)",
        [(i, f"Q{i}") for i in bareme_ids],
    )
    conn.commit()
    return conn


def correction_row(bareme_id, answer):
    return {
        "bareme_id": bareme_id,
        "data": {
            "reponse_etudiant": answer,
            "note": bareme_id,
            "commentaire": f"comment-{answer}",
            "raisonnement": f"reason-{answer}",
            "bounding_boxes": "[]",
        },
    }


def test_get_db_configures_wal_foreign_keys_and_busy_timeout(tmp_path):
    conn = get_db(str(tmp_path))
    init_db(conn)

    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] >= 30000
    conn.close()


def test_two_simultaneous_writes_to_same_database(tmp_path):
    project = tmp_path / "project"
    seed_project(project, bareme_ids=(1, 2)).close()
    barrier = threading.Barrier(2)
    errors = []

    def write(bareme_id, answer):
        conn = get_db(str(project))
        try:
            barrier.wait(timeout=5)
            replace_corrections_for_copy(
                conn,
                1,
                [correction_row(bareme_id, answer)],
                project_dir=str(project),
            )
        except BaseException as error:
            errors.append(error)
        finally:
            conn.close()

    threads = [
        threading.Thread(target=write, args=(1, "A")),
        threading.Thread(target=write, args=(2, "B")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert not errors
    conn = get_db(str(project))
    rows = conn.execute(
        "SELECT bareme_id, reponse_etudiant FROM corrections "
        "WHERE copie_id = 1 ORDER BY bareme_id"
    ).fetchall()
    conn.close()
    assert [(row["bareme_id"], row["reponse_etudiant"]) for row in rows] == [(1, "A"), (2, "B")]


def test_retry_after_database_locked(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    db_path = project / "korektor.db"
    lock_conn = sqlite3.connect(db_path, timeout=0.05)
    lock_conn.execute("CREATE TABLE IF NOT EXISTS sample (value TEXT)")
    lock_conn.commit()
    worker_started = threading.Event()
    worker_done = threading.Event()
    result = []

    lock_conn.execute("BEGIN IMMEDIATE")
    lock_conn.execute("INSERT INTO sample VALUES ('held')")

    def worker():
        worker_started.set()
        worker_conn = sqlite3.connect(db_path, timeout=0.05)
        try:
            retry_locked(lambda: begin_immediate(worker_conn), attempts=12, delay=0.02)
            worker_conn.execute("INSERT INTO sample VALUES ('retried')")
            worker_conn.commit()
            result.append("ok")
        except BaseException as error:
            result.append(error)
        finally:
            worker_conn.close()
            worker_done.set()

    thread = threading.Thread(target=worker)
    thread.start()
    assert worker_started.wait(timeout=1)
    time.sleep(0.12)
    lock_conn.commit()
    thread.join(timeout=5)

    assert worker_done.is_set()
    assert result == ["ok"]
    assert lock_conn.execute("SELECT COUNT(*) FROM sample").fetchone()[0] == 2
    lock_conn.close()


def test_reader_sees_complete_states_during_correction_replacement(tmp_path):
    project = tmp_path / "project"
    conn = seed_project(project)
    conn.execute(
        "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant, note_llm) "
        "VALUES (1, 1, 'ancien', 0)"
    )
    conn.commit()
    conn.close()

    writer = get_db(str(project))
    begin_immediate(writer)
    writer.execute("DELETE FROM corrections WHERE copie_id = 1")
    writer.execute(
        "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant, note_llm) "
        "VALUES (1, 1, 'nouveau', 1)"
    )

    reader = sqlite3.connect(project / "korektor.db", timeout=5)
    reader.row_factory = sqlite3.Row
    before_commit = reader.execute(
        "SELECT reponse_etudiant FROM corrections WHERE copie_id = 1"
    ).fetchone()
    assert before_commit is not None
    assert before_commit["reponse_etudiant"] == "ancien"

    writer.commit()
    after_commit = reader.execute(
        "SELECT reponse_etudiant FROM corrections WHERE copie_id = 1"
    ).fetchone()
    assert after_commit["reponse_etudiant"] == "nouveau"

    reader.close()
    writer.close()


def test_two_different_projects_write_in_parallel(tmp_path):
    projects = [tmp_path / "project-a", tmp_path / "project-b"]
    for project in projects:
        seed_project(project).close()

    barrier = threading.Barrier(2)
    errors = []

    def write(project, answer):
        conn = get_db(str(project))
        try:
            barrier.wait(timeout=5)
            replace_corrections_for_copy(
                conn,
                1,
                [correction_row(1, answer)],
                project_dir=str(project),
            )
        except BaseException as error:
            errors.append(error)
        finally:
            conn.close()

    threads = [
        threading.Thread(target=write, args=(projects[0], "A")),
        threading.Thread(target=write, args=(projects[1], "B")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert not errors
    for project, answer in zip(projects, ("A", "B")):
        conn = get_db(str(project))
        assert (
            conn.execute("SELECT reponse_etudiant FROM corrections WHERE copie_id = 1").fetchone()[
                "reponse_etudiant"
            ]
            == answer
        )
        conn.close()


def test_project_lock_serializes_same_project_and_allows_different_projects(tmp_path):
    same_project = tmp_path / "same"
    other_project = tmp_path / "other"
    same_project.mkdir()
    other_project.mkdir()

    first_acquired = threading.Event()
    release_first = threading.Event()

    def hold_same_project():
        with project_lock(str(same_project), "test"):
            first_acquired.set()
            release_first.wait(timeout=5)

    holder = threading.Thread(target=hold_same_project)
    holder.start()
    assert first_acquired.wait(timeout=2)

    same_result = []

    def try_same_project():
        with project_lock(str(same_project), "test"):
            same_result.append("acquired")

    same_thread = threading.Thread(target=try_same_project)
    same_thread.start()
    time.sleep(0.12)
    assert not same_result

    other_result = []

    def try_other_project():
        with project_lock(str(other_project), "test"):
            other_result.append("acquired")

    other_thread = threading.Thread(target=try_other_project)
    other_thread.start()
    other_thread.join(timeout=2)
    assert other_result == ["acquired"]

    release_first.set()
    same_thread.join(timeout=5)
    holder.join(timeout=5)
    assert same_result == ["acquired"]


def test_project_key_changes_when_project_directory_changes(tmp_path):
    original = tmp_path / "original"
    moved = tmp_path / "moved"
    original.mkdir()
    old_key = project_key(str(original))

    os.replace(original, moved)

    new_key = project_key(str(moved))
    assert new_key != old_key
    assert project_key(str(moved)) == new_key


def test_backup_project_db_is_readable_and_corrupt_backup_is_refused(tmp_path):
    project = tmp_path / "project"
    conn = seed_project(project)
    conn.execute(
        "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant) "
        "VALUES (1, 1, 'sauvegarde')"
    )
    conn.commit()
    conn.close()

    backup = backup_project_db(str(project), label="test")
    assert os.path.dirname(backup).endswith("backups")
    assert verify_sqlite_database(backup)
    with sqlite3.connect(backup) as restored:
        assert (
            restored.execute(
                "SELECT reponse_etudiant FROM corrections WHERE copie_id = 1"
            ).fetchone()[0]
            == "sauvegarde"
        )

    corrupt = tmp_path / "corrupt.db"
    corrupt.write_text("not sqlite", encoding="utf-8")
    with pytest.raises(sqlite3.DatabaseError):
        verify_sqlite_database(str(corrupt))


def test_restore_atomic_restores_backup(tmp_path):
    project = tmp_path / "project"
    conn = seed_project(project)
    conn.execute(
        "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant) " "VALUES (1, 1, 'avant')"
    )
    conn.commit()
    conn.close()
    backup = backup_project_db(str(project), label="restore")

    conn = get_db(str(project))
    conn.execute("UPDATE corrections SET reponse_etudiant = 'apres' WHERE copie_id = 1")
    conn.commit()
    conn.close()

    destination = restore_atomic(str(project), backup)
    assert destination == str(project / "korektor.db")
    conn = get_db(str(project))
    assert (
        conn.execute("SELECT reponse_etudiant FROM corrections WHERE copie_id = 1").fetchone()[0]
        == "avant"
    )
    conn.close()


def test_correction_force_failure_rolls_back_and_keeps_old_rows(tmp_path):
    project = tmp_path / "project"
    conn = seed_project(project, bareme_ids=(1, 2))
    conn.execute(
        "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant, note_llm) "
        "VALUES (1, 1, 'ancien', 0)"
    )
    conn.commit()

    prepared_rows = [
        correction_row(1, "nouveau-1"),
        correction_row(2, "nouveau-2"),
    ]

    class FailSecondInsert:
        def __init__(self, wrapped):
            self.wrapped = wrapped
            self.insert_count = 0

        def execute(self, sql, parameters=()):
            if "INSERT INTO corrections" in sql:
                self.insert_count += 1
                if self.insert_count == 2:
                    raise RuntimeError("forced failure on second row")
            return self.wrapped.execute(sql, parameters)

        def rollback(self):
            return self.wrapped.rollback()

        def commit(self):
            return self.wrapped.commit()

    failing_conn = FailSecondInsert(conn)
    with pytest.raises(RuntimeError, match="second row"):
        replace_corrections_for_copy(
            failing_conn,
            1,
            prepared_rows,
            force=True,
        )

    rows = conn.execute(
        "SELECT bareme_id, reponse_etudiant, note_llm "
        "FROM corrections WHERE copie_id = 1 ORDER BY bareme_id"
    ).fetchall()
    assert [(row["bareme_id"], row["reponse_etudiant"], row["note_llm"]) for row in rows] == [
        (1, "ancien", 0)
    ]
    conn.close()


def test_migration_and_init_can_run_simultaneously(tmp_path):
    project = tmp_path / "project"
    barrier = threading.Barrier(4)
    errors = []

    def initialize():
        conn = None
        try:
            barrier.wait(timeout=5)
            conn = get_db(str(project))
            init_db(conn)
        except BaseException as error:
            errors.append(error)
        finally:
            if conn is not None:
                conn.close()

    threads = [threading.Thread(target=initialize) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    assert not errors
    conn = get_db(str(project))
    tables = {
        row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    conn.close()
    assert {"copies", "bareme", "corrections", "stats"} <= tables


def test_project_lock_blocks_restore_then_atomic_restore_succeeds(tmp_path):
    project = tmp_path / "project"
    conn = seed_project(project)
    conn.execute(
        "INSERT INTO corrections (copie_id, bareme_id, reponse_etudiant) "
        "VALUES (1, 1, 'backup-state')"
    )
    conn.commit()
    conn.close()
    backup = backup_project_db(str(project), label="block")

    conn = get_db(str(project))
    conn.execute("UPDATE corrections SET reponse_etudiant = 'changed-state' WHERE copie_id = 1")
    conn.commit()
    conn.close()

    held = threading.Event()
    release = threading.Event()
    restore_done = threading.Event()
    restore_errors = []

    def hold_lock():
        with project_lock(str(project), "hold"):
            held.set()
            release.wait(timeout=5)

    def restore():
        try:
            restore_atomic(str(project), backup)
        except BaseException as error:
            restore_errors.append(error)
        finally:
            restore_done.set()

    holder = threading.Thread(target=hold_lock)
    holder.start()
    assert held.wait(timeout=2)

    restorer = threading.Thread(target=restore)
    restorer.start()
    time.sleep(0.15)
    assert not restore_done.is_set()

    release.set()
    holder.join(timeout=5)
    restorer.join(timeout=10)

    assert not restore_errors
    assert restore_done.is_set()
    conn = get_db(str(project))
    assert (
        conn.execute("SELECT reponse_etudiant FROM corrections WHERE copie_id = 1").fetchone()[0]
        == "backup-state"
    )
    conn.close()


def test_restore_atomic_refuses_corrupt_backup(tmp_path):
    project = tmp_path / "project"
    seed_project(project).close()
    corrupt = tmp_path / "corrupt.db"
    corrupt.write_text("definitely not sqlite", encoding="utf-8")

    with pytest.raises(sqlite3.DatabaseError):
        restore_atomic(str(project), str(corrupt))
