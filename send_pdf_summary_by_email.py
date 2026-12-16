#!/usr/bin/env python3

"""
Ce script envoie des rapports PDF individualisés aux étudiants via SMTP. Il lit un fichier CSV contenant les informations des étudiants (prénom, nom, email, chemin vers le PDF) et envoie un courriel à chaque étudiant avec le PDF en pièce jointe.

Le corps du message peut être personnalisé en utilisant un fichier texte avec des variables de substitution pour le prénom, le nom, l'email et le nom du PDF. Le script prend également en charge une option "dry-run" pour vérifier les fichiers et afficher les envois sans contacter le serveur SMTP.

>>> ./send_pdf_summary_by_email.py --help
usage: send_pdf_summary_by_email.py [-h] --csv CSV --subject SUBJECT --body-file BODY_FILE [--smtp-host SMTP_HOST] [--smtp-port SMTP_PORT] [--smtp-user SMTP_USER] [--smtp-password SMTP_PASSWORD] [--sender SENDER] [--delay DELAY] [--dry-run]

Envoie les rapports PDF individualisés aux étudiants via SMTP.

options:
  -h, --help            show this help message and exit
  --csv CSV             Fichier CSV des étudiants
  --subject SUBJECT     Objet du courriel
  --body-file BODY_FILE
                        Fichier texte du corps du message (variables: {prenom}, {nom}, {email}, {pdf_name})
  --smtp-host SMTP_HOST
  --smtp-port SMTP_PORT
  --smtp-user SMTP_USER
  --smtp-password SMTP_PASSWORD
  --sender SENDER
  --delay DELAY         Pause en secondes entre deux envois
  --dry-run             Vérifie les fichiers et affiche les envois sans contacter le serveur SMTP
"""

import argparse
import csv
import os
import smtplib
import ssl
import time
import unicodedata
from email.message import EmailMessage
from pathlib import Path


def _normalized_name(value: str) -> str:
    value = unicodedata.normalize("NFKD", value)
    value = "".join(character for character in value if not unicodedata.combining(character))
    return "".join(character for character in value.lower() if character.isalnum())


def _read_csv(csv_path: Path) -> list[list[str]]:
    raw = None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            raw = csv_path.read_text(encoding=encoding)
            break
        except UnicodeDecodeError:
            continue
    if raw is None:
        raise ValueError(f"Encodage CSV non pris en charge : {csv_path}")

    try:
        dialect = csv.Sniffer().sniff(raw[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return list(csv.reader(raw.splitlines(), dialect=dialect))


def _find_header(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
    required = {"nom", "prenom", "email"}
    for row_index, row in enumerate(rows):
        header = {_normalized_name(value): column_index for column_index, value in enumerate(row)}
        if required.issubset(header):
            return row_index, header
    raise ValueError(
        "Impossible de trouver les colonnes Nom, Prénom et Email dans le CSV."
    )


def _csv_value(row: list[str], header: dict[str, int], *names: str) -> str:
    for name in names:
        column_index = header.get(_normalized_name(name))
        if column_index is not None and column_index < len(row):
            return row[column_index].strip()
    return ""


def find_pdf(
    pdf_dir: Path | None,
    pdf_pattern: str,
    copy_id: int,
    explicit_pdf_path: str = "",
    base_dir: Path | None = None,
) -> Path | None:
    if explicit_pdf_path:
        candidate = Path(explicit_pdf_path)
        if not candidate.is_absolute():
            candidate = (base_dir or Path.cwd()) / candidate
        return candidate if candidate.is_file() else None
    if pdf_dir is None:
        return None

    filename = pdf_pattern.format(copy_id=copy_id, copy_id_02d=f"{copy_id:02d}")
    candidate = pdf_dir / filename
    if candidate.is_file():
        return candidate

    for candidate in pdf_dir.glob("*"):
        if candidate.is_file() and candidate.suffix.lower() == ".pdf":
            stem = candidate.stem
            if f"_{copy_id:02d}." in stem or f"_{copy_id}." in stem:
                return candidate
    return None


def read_student_rows(
    csv_path: Path,
    pdf_dir: Path | None = None,
    pdf_pattern: str = "Rapport_court_copie_{copy_id:02d}.pdf",
) -> list[tuple[str, str, str, Path | None, int]]:
    rows = _read_csv(csv_path)
    header_index, header = _find_header(rows)
    students: list[tuple[str, str, str, Path | None, int]] = []
    # copy_id = 0

    for row in rows[header_index + 1 :]:

        copy_id = _csv_value(row, header, "copie_id")
        if copy_id:
            try:
                copy_id = int(copy_id)
            except ValueError:
                copy_id = 0
        else:
            copy_id = 0

        prenom = _csv_value(row, header, "prénom", "prenom")
        nom = _csv_value(row, header, "nom")
        recipient = _csv_value(row, header, "email", "adresse email", "courriel")
        explicit_pdf_path = _csv_value(
            row,
            header,
            "pdf_path",
            "chemin_pdf",
            "chemin du pdf",
            "fichier_pdf",
        )
        if not nom and not prenom:
            continue

        # copy_id += 1
        pdf_path = find_pdf(
            pdf_dir,
            pdf_pattern,
            copy_id,
            explicit_pdf_path,
            base_dir=csv_path.resolve().parent,
        )
        if recipient:
            students.append((prenom, nom, recipient, pdf_path, copy_id))

    return students


def build_message(
    sender: str,
    recipient: str,
    prenom: str,
    nom: str,
    subject: str,
    body_template: str,
    pdf_path: Path,
) -> EmailMessage:
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Pièce jointe introuvable : {pdf_path}")

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(
        body_template.format(
            prenom=prenom,
            nom=nom,
            email=recipient,
            pdf_name=pdf_path.name,
        )
    )

    pdf_bytes = pdf_path.read_bytes()
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename=pdf_path.name,
    )
    return msg


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Envoie les rapports PDF individualisés aux étudiants via SMTP."
    )
    parser.add_argument("--csv", required=True, type=Path, help="Fichier CSV des étudiants")
    parser.add_argument("--subject", required=True, help="Objet du courriel")
    parser.add_argument(
        "--body-file",
        required=True,
        type=Path,
        help="Fichier texte du corps du message (variables: {prenom}, {nom}, {email}, {pdf_name})",
    )
    parser.add_argument("--smtp-host", default=os.getenv("SMTP_HOST", "mail.monbureaunumerique.fr"))
    parser.add_argument("--smtp-port", type=int, default=int(os.getenv("SMTP_PORT", "465")))
    parser.add_argument("--smtp-user", default=os.getenv("SMTP_USER", ""))
    parser.add_argument("--smtp-password", default=os.getenv("SMTP_PASSWORD", ""))
    parser.add_argument("--sender", default=os.getenv("SMTP_SENDER", ""))
    parser.add_argument("--delay", type=float, default=1.0, help="Pause en secondes entre deux envois")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Vérifie les fichiers et affiche les envois sans contacter le serveur SMTP",
    )
    parser.add_argument(
        "--pdf-dir",
        type=Path,
        help="Dossier contenant les PDF individualisés (par défaut: export_pdf du dossier du CSV)",
    )
    parser.add_argument(
        "--pdf-pattern",
        default="Rapport_court_copie_{copy_id:02d}.pdf",
        help="Nom des PDF, avec {copy_id} ou {copy_id:02d}",
    )
    args = parser.parse_args()

    sender = args.sender or args.smtp_user
    if not args.dry_run and (not args.smtp_user or not args.smtp_password or not sender):
        raise SystemExit(
            "Erreur : renseignez --smtp-user, --smtp-password et --sender (ou les variables d'environnement)."
        )

    body_template = args.body_file.read_text(encoding="utf-8")
    pdf_dir = args.pdf_dir
    if pdf_dir is None:
        inferred_pdf_dir = args.csv.resolve().parent / "exports_pdf"
        pdf_dir = inferred_pdf_dir if inferred_pdf_dir.is_dir() else None

    students = read_student_rows(args.csv, pdf_dir=pdf_dir, pdf_pattern=args.pdf_pattern)

    messages: list[tuple[int, str, EmailMessage, str]] = []
    missing: list[tuple[str, str, int]] = []
    for prenom, nom, recipient, pdf_path, copy_id in students:
        if pdf_path is None:
            missing.append((nom, prenom, copy_id))
            continue
        msg = build_message(sender, recipient, prenom, nom, args.subject, body_template, pdf_path)
        messages.append((copy_id, recipient, msg, pdf_path.name))

    if missing:
        details = ", ".join(
            f"{copy_id:02d}: {prenom} {nom}"
            for nom, prenom, copy_id in missing
        )
        print(f"PDF introuvables pour : {details}")

    if args.dry_run:
        for copy_id, recipient, msg, pdf_name in messages:
            msg_body_preview = str(msg.get_body('plain')).split('\n')[3][:50]  # Preview of the body
            print(f"[DRY-RUN] id: {copy_id} | À: {recipient} | Sujet: {msg['Subject']} | PJ: {pdf_name} | Corps: {msg_body_preview}...")
        print(f"Vérification réussie pour {len(messages)} message(s).")
        return

    context = ssl.create_default_context()
    print(f"Création de : smtplib.SMTP({args.smtp_host}, {args.smtp_port}, timeout=30) ...")
    with smtplib.SMTP(args.smtp_host, args.smtp_port, timeout=30) as server:
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()
        server.login(args.smtp_user, args.smtp_password)

        for idx, (copy_id, recipient, msg, _pdf_name) in enumerate(messages):
            server.send_message(msg)
            print(f"[OK] Envoyé à {recipient} (id: {copy_id:02d})")
            if args.delay > 0 and idx < len(messages) - 1:
                time.sleep(args.delay)

    print(f"Terminé : {len(messages)} courriel(s) envoyé(s).")


if __name__ == "__main__":
    main()
