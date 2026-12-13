"""
Module de gestion de la base de données SQLite pour Korektor.

Ce module gère :
- L'initialisation du schéma SQLite
- Le chargement/sauvegarde des sujets, corrigés, barèmes, copies, corrections
- La protection des extractions vérifiées manuellement

Utilisation:
    from correct_ai.database import get_db, init_db, load_sujet, load_corrige, load_bareme

    db = get_db("exemple")
    init_db(db)
    load_sujet(db, "exemple/sujet.md")
    ...
"""

import csv
import hashlib
import os
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional

try:
    import fcntl
except ImportError:  # pragma: no cover - kept for non-Unix hosts
    fcntl = None

# =============================================================================
# Configuration
# =============================================================================

DB_PATH = "korektor.db"
DB_TIMEOUT_SECONDS = 30.0
LOCK_RETRY_ATTEMPTS = 8
LOCK_RETRY_DELAY_SECONDS = 0.05

_PROJECT_LOCKS: Dict[str, threading.RLock] = {}
_PROJECT_LOCKS_GUARD = threading.Lock()


def is_database_locked(error: BaseException) -> bool:
    """Return whether a sqlite exception represents the bounded lock case."""
    return isinstance(error, sqlite3.OperationalError) and "locked" in str(error).lower()


def retry_locked(
    operation: Callable[[], Any],
    attempts: int = LOCK_RETRY_ATTEMPTS,
    delay: float = LOCK_RETRY_DELAY_SECONDS,
) -> Any:
    """Execute a short operation, retrying only SQLite's database-lock error."""
    last_error = None
    for attempt in range(max(1, attempts)):
        try:
            return operation()
        except sqlite3.OperationalError as error:
            last_error = error
            if not is_database_locked(error) or attempt == max(1, attempts) - 1:
                raise
            time.sleep(delay * (attempt + 1))
    if last_error is not None:
        raise last_error
    raise RuntimeError("retry_locked exhausted without executing")


execute_with_retry = retry_locked


def begin_immediate(conn: sqlite3.Connection) -> None:
    """Begin an explicit write transaction, retrying bounded SQLite locks."""
    retry_locked(lambda: conn.execute("BEGIN IMMEDIATE"))


def rollback_transaction(conn: sqlite3.Connection) -> None:
    """Best-effort rollback for failed transactions."""
    try:
        conn.rollback()
    except sqlite3.Error:
        pass


rollback_quietly = rollback_transaction


def commit_transaction(conn: sqlite3.Connection) -> None:
    """Commit explicitly, retrying only the bounded SQLite lock case."""
    retry_locked(lambda: conn.commit())


commit_with_retry = commit_transaction


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a write as an explicit BEGIN IMMEDIATE / COMMIT / ROLLBACK block."""
    begin_immediate(conn)
    try:
        yield conn
        commit_transaction(conn)
    except BaseException:
        rollback_transaction(conn)
        raise


# =============================================================================
# Fonctions de Base de Données
# =============================================================================


def get_db(project_dir: str) -> sqlite3.Connection:
    """
    Retourne une connexion à la base SQLite du projet.

    Args:
        project_dir: Chemin vers le dossier du projet (ex: "exemple2")

    Returns:
        sqlite3.Connection: Connexion à la base de données
    """
    project_dir = os.path.abspath(os.fspath(project_dir))
    db_path = os.path.join(project_dir, DB_PATH)
    os.makedirs(project_dir, exist_ok=True)

    def open_connection() -> sqlite3.Connection:
        conn = sqlite3.connect(db_path, timeout=DB_TIMEOUT_SECONDS)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {int(DB_TIMEOUT_SECONDS * 1000)}")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        return conn

    conn = retry_locked(open_connection)
    try:
        migrate_corrections(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def migrate_corrections(conn: sqlite3.Connection) -> None:
    """Add nullable image metadata to an existing corrections table if needed."""

    def migrate() -> None:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(corrections)")}
        if not columns:
            return
        begin_immediate(conn)
        try:
            # Refresh inside the write transaction.
            columns = {row[1] for row in conn.execute("PRAGMA table_info(corrections)")}
            for column in ("crop_image_path", "bounding_boxes"):
                if column not in columns:
                    conn.execute(f"ALTER TABLE corrections ADD COLUMN {column} TEXT")
            commit_transaction(conn)
        except BaseException:
            rollback_transaction(conn)
            raise

    retry_locked(migrate)


def init_db(conn: sqlite3.Connection) -> None:
    """
    Initialise les tables SQLite si elles n'existent pas.

    Args:
        conn: Connexion à la base de données
    """
    statements = (
        """
        CREATE TABLE IF NOT EXISTS sujet (
            id INTEGER PRIMARY KEY,
            contenu TEXT NOT NULL,
            date_creation DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS corrige (
            id INTEGER PRIMARY KEY,
            contenu TEXT NOT NULL,
            date_creation DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS bareme (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question TEXT NOT NULL,
            texte_question TEXT,
            type_qcm BOOLEAN NOT NULL,
            reponse_attendue TEXT,
            points REAL NOT NULL,
            UNIQUE(question)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS copies (
            id INTEGER PRIMARY KEY,
            etudiant_id TEXT,
            nom TEXT,
            prenom TEXT,
            pdf_path TEXT,
            extraction_texte TEXT,
            extraction_verified BOOLEAN DEFAULT 0,
            date_extraction DATETIME
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS corrections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            copie_id INTEGER NOT NULL,
            bareme_id INTEGER NOT NULL,
            reponse_etudiant TEXT NOT NULL,
            -- Notes LLM
            note_llm REAL,
            commentaire_llm TEXT,
            raisonnement_llm TEXT,
            nb_bonnes_llm INTEGER DEFAULT 0,
            nb_mauvaises_llm INTEGER DEFAULT 0,
            bonus_redaction_llm INTEGER DEFAULT 0,
            date_correction_llm DATETIME DEFAULT CURRENT_TIMESTAMP,
            -- Notes Prof (prioritaires si validées)
            note_prof REAL,
            commentaire_prof TEXT,
            validee_par_prof BOOLEAN DEFAULT 0,
            date_validation DATETIME,
            crop_image_path TEXT,
            bounding_boxes TEXT,
            FOREIGN KEY(copie_id) REFERENCES copies(id),
            FOREIGN KEY(bareme_id) REFERENCES bareme(id),
            UNIQUE(copie_id, bareme_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            copie_id INTEGER,
            tokens_used INTEGER,
            processing_time_ms INTEGER,
            date_processed DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS resumes_correcteur (
            cle TEXT PRIMARY KEY,
            empreinte TEXT NOT NULL,
            contenu TEXT NOT NULL,
            date_generation DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_corrections_copie ON corrections(copie_id)",
        "CREATE INDEX IF NOT EXISTS idx_corrections_bareme ON corrections(bareme_id)",
        "CREATE INDEX IF NOT EXISTS idx_corrections_validees ON corrections(copie_id) WHERE validee_par_prof = 1",
    )

    def initialize() -> None:
        begin_immediate(conn)
        try:
            for statement in statements:
                conn.execute(statement)
            # Migrate under the same write transaction.
            columns = {row[1] for row in conn.execute("PRAGMA table_info(corrections)")}
            for column in ("crop_image_path", "bounding_boxes"):
                if column not in columns:
                    conn.execute(f"ALTER TABLE corrections ADD COLUMN {column} TEXT")
                    columns.add(column)
            commit_transaction(conn)
        except BaseException:
            rollback_transaction(conn)
            raise

    retry_locked(initialize)


# =============================================================================
# Chargement des Données de Base
# =============================================================================


def load_sujet(conn: sqlite3.Connection, sujet_path: str) -> None:
    """
    Charge sujet.md dans la base.

    Args:
        conn: Connexion à la base de données
        sujet_path: Chemin vers le fichier sujet.md
    """
    with open(sujet_path, "r", encoding="utf-8") as f:
        content = f.read()
    conn.execute("INSERT OR REPLACE INTO sujet (id, contenu) VALUES (1, ?)", [content])
    conn.commit()


def load_corrige(conn: sqlite3.Connection, corrige_path: str) -> None:
    """
    Charge corrige.md dans la base.

    Args:
        conn: Connexion à la base de données
        corrige_path: Chemin vers le fichier corrige.md
    """
    with open(corrige_path, "r", encoding="utf-8") as f:
        content = f.read()
    conn.execute("INSERT OR REPLACE INTO corrige (id, contenu) VALUES (1, ?)", [content])
    conn.commit()


def load_bareme(
    conn: sqlite3.Connection, bareme_path: str, sujet_content: Optional[str] = None
) -> None:
    """
    Charge bareme.csv dans la base avec texte_question extrait du sujet.

    Args:
        conn: Connexion à la base de données
        bareme_path: Chemin vers le fichier bareme.csv
        sujet_content: Contenu de sujet.md (optionnel, pour extraire texte_question)
    """
    # Extraire le texte des questions depuis sujet.md si disponible
    question_texts = {}
    if sujet_content:
        pattern = r"\(--(Q[\w.\-]+)\)"
        parts = re.split(pattern, sujet_content)
        for i in range(0, len(parts) - 1, 2):
            question_id = parts[i + 1]
            question_text = parts[i].strip()
            question_texts[question_id] = question_text

    with open(bareme_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            conn.execute(
                """
                INSERT INTO bareme 
                (question, texte_question, type_qcm, reponse_attendue, points)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(question) DO UPDATE SET
                    texte_question = excluded.texte_question,
                    type_qcm = excluded.type_qcm,
                    reponse_attendue = excluded.reponse_attendue,
                    points = excluded.points
            """,
                [
                    row["question"],
                    question_texts.get(row["question"], ""),
                    row["qcm (oui/non)"].strip().casefold() == "oui",
                    row["réponse attendue"],
                    row["points"],
                ],
            )
    conn.commit()


# =============================================================================
# Gestion des Copies et Extractions
# =============================================================================


def save_extraction(
    conn: sqlite3.Connection,
    copy_id: int,
    pdf_path: str,
    extraction_text: str,
    etudiant_info: Optional[Dict[str, Any]] = None,
    verified: bool = False,
) -> bool:
    """
    Sauvegarde une extraction OCR dans la base.

    ⚠️ **PROTECTION** : Si une extraction est déjà marquée comme vérifiée (extraction_verified=1),
    cette fonction ne l'écrasera PAS. Cela protège les extractions manuellement vérifiées
    dans exemple2/copies_anonymes_validees/.

    Args:
        conn: Connexion à la base de données
        copy_id: ID de la copie
        pdf_path: Chemin vers le PDF
        extraction_text: Texte extrait (OCR)
        etudiant_info: Dict avec 'id', 'name', 'firstname' (optionnel)
        verified: Si True, marque comme vérifié manuellement

    Returns:
        bool: True si sauvegardé, False si bloqué (déjà vérifié)
    """
    # Vérifier si cette copie est déjà marquée comme vérifiée
    existing = conn.execute(
        """
        SELECT extraction_verified FROM copies WHERE id = ?
    """,
        [copy_id],
    ).fetchone()

    if existing and existing["extraction_verified"]:
        # ❌ **PROTECTION** : Ne pas écraser une extraction vérifiée
        return False

    # Sauvegarder
    conn.execute(
        """
        INSERT OR REPLACE INTO copies 
        (id, pdf_path, extraction_texte, etudiant_id, nom, prenom, extraction_verified)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """,
        [
            copy_id,
            pdf_path,
            extraction_text,
            etudiant_info.get("id") if etudiant_info else None,
            etudiant_info.get("name") if etudiant_info else None,
            etudiant_info.get("firstname") if etudiant_info else None,
            1 if verified else 0,
        ],
    )
    conn.commit()
    return True


def load_all_extractions(conn: sqlite3.Connection, project_dir: str) -> None:
    """
    Charge toutes les extractions OCR depuis les fichiers.

    ⚠️ **NE CHARGE PAS** les extractions déjà vérifiées manuellement (exemple2/)

    Args:
        conn: Connexion à la base de données
        project_dir: Dossier du projet contenant les extractions
    """
    base_dir = os.path.join(project_dir, "copies_anonymes_validees")
    if not os.path.exists(base_dir):
        return

    for copy_dir in sorted(os.listdir(base_dir)):
        copy_path = os.path.join(base_dir, copy_dir)
        if not os.path.isdir(copy_path):
            continue
        if copy_dir.startswith("Copie_"):
            try:
                copy_id = int(copy_dir.split("_")[1])
            except (ValueError, IndexError):
                continue

            extraction_file = os.path.join(copy_path, "extraction.md")
            pdf_file = os.path.join(base_dir, f"{copy_dir}.pdf")

            if os.path.exists(extraction_file):
                with open(extraction_file, "r", encoding="utf-8") as f:
                    extraction_text = f.read()

                # ⚠️ NE PAS ÉCRASER si déjà vérifié manuellement
                existing = conn.execute(
                    """
                    SELECT extraction_verified FROM copies WHERE id = ?
                """,
                    [copy_id],
                ).fetchone()

                if existing and existing["extraction_verified"]:
                    continue

                # Trouver l'étudiant (optionnel)
                etudiant_info = _find_student_for_copy(copy_id, project_dir)

                # Stocker le PDF comme chemin RELATIF à project_dir
                # base_dir = project_dir/copies_anonymes_validees
                # donc pdf_file = project_dir/copies_anonymes_validees/Copie_01.pdf
                # on veut stocker : copies_anonymes_validees/Copie_01.pdf
                pdf_path_relatif = os.path.relpath(pdf_file, project_dir)

                # Sauvegarder (non vérifié par défaut)
                save_extraction(
                    conn=conn,
                    copy_id=copy_id,
                    pdf_path=pdf_path_relatif,
                    extraction_text=extraction_text,
                    etudiant_info=etudiant_info,
                    verified=False,
                )

    conn.commit()


def _find_student_for_copy(copy_id: int, project_dir: str) -> Optional[Dict[str, str]]:
    """
    Trouve les infos de l'étudiant pour une copie donnée.
    Utilise correspondance.csv pour mapper Copie_ID → Etudiant_ID,
    puis liste-etudiants.csv pour obtenir Nom/Prénom.

    Args:
        copy_id: ID de la copie
        project_dir: Dossier du projet

    Returns:
        Dict avec 'id', 'name', 'firstname' ou None
    """
    # 1. Lire correspondance.csv pour trouver l'Etudiant_ID
    corr_file = os.path.join(project_dir, "correspondance.csv")
    etudiant_id = None
    if os.path.exists(corr_file):
        with open(corr_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if int(row.get("Copie_ID", -1)) == copy_id:
                    etudiant_id = row.get("Etudiant_ID", "").strip()
                    break

    # 2. Lire liste-etudiants.csv pour trouver le nom
    students_file = os.path.join(project_dir, "liste-etudiants.csv")
    if not os.path.exists(students_file):
        return None

    with open(students_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    # Chercher la ligne d'en-tête réelle (contient "Nom" ou "N° étudiant")
    header_idx = None
    for i, line in enumerate(lines):
        if "Nom" in line or "N° étudiant" in line or "Num" in line:
            header_idx = i
            break

    if header_idx is None:
        return None

    import io

    reader = csv.DictReader(io.StringIO("".join(lines[header_idx:])))
    students = list(reader)

    # Chercher par Etudiant_ID, ou fallback par position
    for student in students:
        sid = student.get("Num", "").strip() or student.get("N° étudiant", "").strip()
        if etudiant_id and sid == etudiant_id:
            return {
                "id": sid,
                "name": student.get("Nom", ""),
                "firstname": student.get("Prénom", ""),
            }

    # Fallback: position dans la liste (moins fiable)
    if copy_id <= len(students):
        student = students[copy_id - 1]
        return {
            "id": student.get("Num", ""),
            "name": student.get("Nom", ""),
            "firstname": student.get("Prénom", ""),
        }
    return None


def mark_extractions_verified(
    conn: sqlite3.Connection, project_dir: str, verified: bool = True
) -> None:
    """
    Marque toutes les extractions d'un projet comme vérifiées manuellement.

    Args:
        conn: Connexion à la base de données
        project_dir: Dossier du projet
        verified: True pour marquer comme vérifié, False pour annuler
    """
    base_dir = os.path.join(project_dir, "copies_anonymes_validees")

    for copy_dir in sorted(os.listdir(base_dir)):
        copy_path = os.path.join(base_dir, copy_dir)
        if not os.path.isdir(copy_path):
            continue
        if copy_dir.startswith("Copie_"):
            try:
                copy_id = int(copy_dir.split("_")[1])
            except (ValueError, IndexError):
                continue

            conn.execute(
                """
                UPDATE copies SET extraction_verified = ? WHERE id = ?
            """,
                [1 if verified else 0, copy_id],
            )

    conn.commit()


# =============================================================================
# Gestion des Corrections
# =============================================================================


def save_correction(
    conn: sqlite3.Connection,
    copy_id: int,
    bareme_id: int,
    data: Dict[str, Any],
    is_prof: bool = False,
) -> None:
    """
    Sauvegarde une correction dans la base (LLM ou Prof).

    Args:
        conn: Connexion à la base de données
        copy_id: ID de la copie
        bareme_id: ID de la question dans le barème
        data: Dict contenant au moins 'reponse_etudiant', 'note', 'commentaire', 'raisonnement' (optionnel)
        is_prof: Si True, marque comme correction validée par le prof (prioritaire)
    """
    if is_prof:
        # Correction validée par le professeur (prioritaire)
        conn.execute(
            """
            INSERT INTO corrections
            (copie_id, bareme_id, reponse_etudiant, 
             note_prof, commentaire_prof, validee_par_prof, date_validation)
            VALUES (?, ?, ?, ?, ?, 1, CURRENT_TIMESTAMP)
            ON CONFLICT(copie_id, bareme_id) DO UPDATE SET
                reponse_etudiant = excluded.reponse_etudiant,
                note_prof = excluded.note_prof,
                commentaire_prof = excluded.commentaire_prof,
                validee_par_prof = 1,
                date_validation = CURRENT_TIMESTAMP
        """,
            [
                copy_id,
                bareme_id,
                data.get("reponse_etudiant"),
                data.get("note"),
                data.get("commentaire"),
            ],
        )
    else:
        # Correction par LLM
        migrate_corrections(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO corrections 
            (copie_id, bareme_id, reponse_etudiant, 
             note_llm, commentaire_llm, raisonnement_llm, 
             nb_bonnes_llm, nb_mauvaises_llm, bonus_redaction_llm, 
             bounding_boxes, crop_image_path, date_correction_llm)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """,
            [
                copy_id,
                bareme_id,
                data.get("reponse_etudiant"),
                data.get("note"),
                data.get("commentaire"),
                data.get("raisonnement"),
                data.get("nb_bonnes", 0),
                data.get("nb_mauvaises", 0),
                data.get("bonus_redaction", 0),
                data.get("bounding_boxes", "[]"),
                data.get("crop_image_path"),
            ],
        )
    conn.commit()


def replace_corrections_for_copy(
    conn: sqlite3.Connection,
    copy_id: int,
    prepared_rows: List[Dict[str, Any]],
    project_dir: Optional[str] = None,
    force: bool = False,
) -> int:
    """Replace or upsert one copy's prepared corrections in one transaction."""
    if not prepared_rows:
        return 0

    lock_context = project_lock(project_dir, "correction") if project_dir else transaction(conn)
    with lock_context:
        try:
            if force:
                if project_dir:
                    backup_project_db(
                        project_dir,
                        label=f"before-force-copie-{copy_id}",
                        conn=conn,
                    )
            if project_dir is not None:
                begin_immediate(conn)
            if force:
                conn.execute("DELETE FROM corrections WHERE copie_id = ?", (copy_id,))

            saved_count = 0
            for row in prepared_rows:
                bareme_id = row["bareme_id"]
                data = row["data"]
                if force:
                    conn.execute(
                        """
                        INSERT INTO corrections
                        (copie_id, bareme_id, reponse_etudiant,
                         note_llm, commentaire_llm, raisonnement_llm,
                         nb_bonnes_llm, nb_mauvaises_llm, bonus_redaction_llm,
                         bounding_boxes, crop_image_path, date_correction_llm)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                        """,
                        (
                            copy_id,
                            bareme_id,
                            data.get("reponse_etudiant"),
                            data.get("note"),
                            data.get("commentaire"),
                            data.get("raisonnement"),
                            data.get("nb_bonnes", 0),
                            data.get("nb_mauvaises", 0),
                            data.get("bonus_redaction", 0),
                            data.get("bounding_boxes", "[]"),
                            data.get("crop_image_path"),
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO corrections
                        (copie_id, bareme_id, reponse_etudiant,
                         note_llm, commentaire_llm, raisonnement_llm,
                         nb_bonnes_llm, nb_mauvaises_llm, bonus_redaction_llm,
                         bounding_boxes, crop_image_path, date_correction_llm)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                        ON CONFLICT(copie_id, bareme_id) DO UPDATE SET
                            reponse_etudiant = excluded.reponse_etudiant,
                            note_llm = excluded.note_llm,
                            commentaire_llm = excluded.commentaire_llm,
                            raisonnement_llm = excluded.raisonnement_llm,
                            nb_bonnes_llm = excluded.nb_bonnes_llm,
                            nb_mauvaises_llm = excluded.nb_mauvaises_llm,
                            bonus_redaction_llm = excluded.bonus_redaction_llm,
                            bounding_boxes = excluded.bounding_boxes,
                            crop_image_path = excluded.crop_image_path,
                            date_correction_llm = CURRENT_TIMESTAMP
                        """,
                        (
                            copy_id,
                            bareme_id,
                            data.get("reponse_etudiant"),
                            data.get("note"),
                            data.get("commentaire"),
                            data.get("raisonnement"),
                            data.get("nb_bonnes", 0),
                            data.get("nb_mauvaises", 0),
                            data.get("bonus_redaction", 0),
                            data.get("bounding_boxes", "[]"),
                            data.get("crop_image_path"),
                        ),
                    )
                saved_count += 1

            if project_dir is not None:
                commit_transaction(conn)
            return saved_count
        except BaseException:
            rollback_transaction(conn)
            raise


def get_previous_corrections(
    conn: sqlite3.Connection, current_copy_id: int
) -> List[Dict[str, Any]]:
    """
    Récupère les corrections des copies 1..n-1 (avec notes finales = prof si validé, sinon LLM).

    Args:
        conn: Connexion à la base de données
        current_copy_id: ID de la copie courante

    Returns:
        Liste de dicts avec copie_id, bareme_id, question, texte_question,
        reponse_etudiant, note, commentaire, raisonnement
    """
    return conn.execute(
        """
        SELECT c.copie_id, c.bareme_id, b.question, b.texte_question,
               c.reponse_etudiant,
               CASE WHEN c.validee_par_prof THEN c.note_prof ELSE c.note_llm END as note,
               CASE WHEN c.validee_par_prof THEN c.commentaire_prof ELSE c.commentaire_llm END as commentaire,
               c.raisonnement_llm as raisonnement
        FROM corrections c
        JOIN bareme b ON c.bareme_id = b.id
        WHERE c.copie_id < ?
        ORDER BY c.copie_id, c.bareme_id
    """,
        [current_copy_id],
    ).fetchall()


def has_corrections(conn: sqlite3.Connection, copy_id: int) -> bool:
    """
    Vérifie si une copie a TOUTES ses corrections (pas seulement quelques-unes).

    Args:
        conn: Connexion à la base de données
        copy_id: ID de la copie à vérifier

    Returns:
        bool: True si la copie a TOUTES les corrections, False sinon
    """
    # Compter les corrections de cette copie
    correction_count = conn.execute(
        "SELECT COUNT(*) FROM corrections WHERE copie_id = ?", [copy_id]
    ).fetchone()[0]

    # Compter le nombre total de questions dans le barème
    question_count = conn.execute("SELECT COUNT(*) FROM bareme").fetchone()[0]

    return correction_count >= question_count


def get_random_previous_corrections(
    conn: sqlite3.Connection, current_copy_id: int, max_count: int = 10
) -> List[Dict[str, Any]]:
    """
    Récupère TOUTES les corrections de max_count copies précédentes
    (choisies aléatoirement si > max_count, pour limiter la taille du prompt).

    Chaque copie incluse a l'intégralité de ses corrections (toutes les questions).

    Args:
        conn: Connexion à la base de données
        current_copy_id: ID de la copie courante
        max_count: Nombre maximum de copies précédentes à inclure

    Returns:
        Liste de dicts avec toutes les corrections des copies sélectionnées
    """
    return conn.execute(
        """
        SELECT c.copie_id, c.bareme_id, b.question, b.texte_question,
               c.reponse_etudiant,
               CASE WHEN c.validee_par_prof THEN c.note_prof ELSE c.note_llm END as note,
               CASE WHEN c.validee_par_prof THEN c.commentaire_prof ELSE c.commentaire_llm END as commentaire,
               c.raisonnement_llm as raisonnement
        FROM corrections c
        JOIN bareme b ON c.bareme_id = b.id
        WHERE c.copie_id IN (
            SELECT copie_id FROM corrections
            WHERE copie_id < ?
            GROUP BY copie_id
            HAVING COUNT(*) >= (SELECT COUNT(*) FROM bareme)
            ORDER BY RANDOM()
            LIMIT ?
        )
        ORDER BY c.copie_id, c.bareme_id
    """,
        [current_copy_id, max_count],
    ).fetchall()


def get_all_extractions(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """
    Récupère toutes les extractions OCR.

    Args:
        conn: Connexion à la base de données

    Returns:
        Liste de dicts avec id, extraction_texte
    """
    return conn.execute("SELECT id, extraction_texte FROM copies ORDER BY id").fetchall()


def get_note_for_copy(conn: sqlite3.Connection, copy_id: int, bareme_id: int) -> Optional[float]:
    """
    Récupère la note finale (priorité au prof si validée, sinon LLM).

    Args:
        conn: Connexion à la base de données
        copy_id: ID de la copie
        bareme_id: ID de la question

    Returns:
        Note finale (float) ou None
    """
    row = conn.execute(
        """
        SELECT note_prof, note_llm, validee_par_prof 
        FROM corrections 
        WHERE copie_id = ? AND bareme_id = ?
    """,
        [copy_id, bareme_id],
    ).fetchone()

    if row and row["validee_par_prof"]:
        return row["note_prof"]
    elif row:
        return row["note_llm"]
    return None


def get_sujet(conn: sqlite3.Connection) -> str:
    """Récupère le sujet."""
    row = conn.execute("SELECT contenu FROM sujet LIMIT 1").fetchone()
    return row[0] if row else ""


def get_corrige(conn: sqlite3.Connection) -> str:
    """Récupère le corrige."""
    row = conn.execute("SELECT contenu FROM corrige LIMIT 1").fetchone()
    return row[0] if row else ""


def get_bareme(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Récupère toutes les questions du barème."""
    return conn.execute("SELECT * FROM bareme ORDER BY id").fetchall()


# =============================================================================
# Utilitaires
# =============================================================================


def backup_db(conn: sqlite3.Connection, backup_path: str) -> None:
    """
    Crée un backup de la base.

    Args:
        conn: Connexion à la base de données
        backup_path: Chemin vers le fichier de backup
    """
    backup_path = os.fspath(backup_path)
    backup_dir = os.path.dirname(os.path.abspath(backup_path))
    os.makedirs(backup_dir, exist_ok=True)

    destination = sqlite3.connect(backup_path, timeout=DB_TIMEOUT_SECONDS)
    try:
        retry_locked(lambda: conn.backup(destination))
        commit_transaction(destination)
        verify_sqlite_database(backup_path)
    finally:
        destination.close()


def verify_sqlite_database(db_path: str) -> bool:
    """Return True only if SQLite can open the file and quick_check succeeds."""
    db_path = os.path.abspath(os.fspath(db_path))
    if not os.path.isfile(db_path) or os.path.getsize(db_path) <= 0:
        raise sqlite3.DatabaseError("Le fichier SQLite est absent ou vide")
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=DB_TIMEOUT_SECONDS)
        row = conn.execute("PRAGMA quick_check").fetchone()
        if not row or str(row[0]).lower() != "ok":
            detail = str(row[0]) if row else "aucun résultat"
            raise sqlite3.DatabaseError(f"PRAGMA quick_check en échec: {detail}")
        return True
    finally:
        if conn is not None:
            conn.close()


def project_key(project_dir: str) -> str:
    """Return a stable identity key for a normalized absolute project path."""
    normalized = os.path.normcase(
        os.path.abspath(os.path.realpath(os.path.expanduser(os.fspath(project_dir))))
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def is_project_key_current(project_dir: str, key: str) -> bool:
    """Check that a project key still identifies the supplied project."""
    return bool(key) and project_key(project_dir) == key


def _project_thread_lock(key: str) -> threading.RLock:
    with _PROJECT_LOCKS_GUARD:
        lock = _PROJECT_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PROJECT_LOCKS[key] = lock
        return lock


@contextmanager
def project_lock(project_dir: str, kind: str = "default") -> Iterator[None]:
    """Serialize project writes across threads and processes."""
    normalized = os.path.abspath(os.path.realpath(os.path.expanduser(os.fspath(project_dir))))
    os.makedirs(normalized, exist_ok=True)
    key = project_key(normalized)
    thread_lock = _project_thread_lock(key)
    with thread_lock:
        lock_path = os.path.join(normalized, ".korektor.lock")
        lock_file = open(lock_path, "a+", encoding="utf-8")
        try:
            if fcntl is not None:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            lock_file.close()


@contextmanager
def with_project_lock(project_dir: str, kind: str = "default") -> Iterator[None]:
    with project_lock(project_dir, kind):
        yield


def _safe_backup_label(label: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(label or "manual").strip())
    return safe.strip(".-")[:80] or "manual"


def backup_project_db(
    project_dir: str, label: str = "manual", conn: Optional[sqlite3.Connection] = None
) -> str:
    """Create a verified coherent backup inside <project>/backups."""
    project_dir = os.path.abspath(os.path.realpath(os.path.expanduser(os.fspath(project_dir))))
    os.makedirs(project_dir, exist_ok=True)
    backup_dir = os.path.join(project_dir, "backups")
    os.makedirs(backup_dir, exist_ok=True)
    timestamp = (
        time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + f"-{time.time_ns() % 1_000_000_000:09d}"
    )
    safe_label = _safe_backup_label(label)
    backup_path = os.path.join(
        backup_dir,
        f"korektor-{timestamp}-{safe_label}.db",
    )

    owns_conn = False
    if conn is None:
        conn = get_db(project_dir)
        owns_conn = True
    try:
        backup_db(conn, backup_path)
        verify_sqlite_database(backup_path)
        return backup_path
    finally:
        if owns_conn:
            conn.close()


def restore_atomic(project_dir: str, backup_path: str) -> str:
    """Atomically replace korektor.db from a verified backup via a staged file."""
    project_dir = os.path.abspath(os.path.realpath(os.path.expanduser(os.fspath(project_dir))))
    backup_path = os.path.abspath(os.fspath(backup_path))
    verify_sqlite_database(backup_path)
    os.makedirs(project_dir, exist_ok=True)
    destination = os.path.join(project_dir, DB_PATH)
    staged = os.path.join(project_dir, f".korektor.restore-{uuid.uuid4().hex}.db")

    with project_lock(project_dir, "restore"):
        try:
            source = sqlite3.connect(backup_path, timeout=DB_TIMEOUT_SECONDS)
            staged_conn = sqlite3.connect(staged, timeout=DB_TIMEOUT_SECONDS)
            try:
                staged_conn.execute("PRAGMA foreign_keys = ON")
                retry_locked(lambda: source.backup(staged_conn))
                commit_transaction(staged_conn)
            except BaseException:
                rollback_transaction(staged_conn)
                raise
            finally:
                staged_conn.close()
                source.close()

            verify_sqlite_database(staged)
            for suffix in ("-wal", "-shm"):
                auxiliary = destination + suffix
                if os.path.exists(auxiliary):
                    os.unlink(auxiliary)
            os.replace(staged, destination)
        finally:
            if os.path.exists(staged):
                os.unlink(staged)
    return destination
