import csv
from unittest.mock import MagicMock, patch

import pytest
import smtplib

from send_pdf_summary_by_email import connect_smtp, read_student_rows


def test_read_student_rows_detects_header_and_exports_pdf(tmp_path):
    csv_path = tmp_path / "liste-etudiants.csv"
    csv_path.write_text(
        "\n".join(
            [
                ",,CC :,45 convoqués,Date : ,Vendredi",
                ",,,,",
                ",TD,N° étudiant,Nom,Prénom,,Email,Copie_ID",
                ",1,0,AAAA PROFESSEUR,Correction,,prof@example.test,1",
                ",1,5,ARAGORN,Grandpas,,grandpas@example.test,2",
                ",2,4,ALPHA,beta,,3",
            ]
        ),
        encoding="utf-8",
    )
    pdf_dir = tmp_path / "exports_pdf"
    pdf_dir.mkdir()
    (pdf_dir / "Copie_01.pdf").write_bytes(b"%PDF")
    (pdf_dir / "Copie_02.pdf").write_bytes(b"%PDF")

    students = read_student_rows(csv_path, pdf_dir=pdf_dir)

    assert [(prenom, nom, recipient, copy_id) for prenom, nom, recipient, _, copy_id in students] == [
        ("Correction", "AAAA PROFESSEUR", "prof@example.test", 1),
        ("Grandpas", "ARAGORN", "grandpas@example.test", 2),
    ]
    assert students[0][3].name == "Copie_01.pdf"
    assert students[1][3].name == "Copie_02.pdf"


def test_read_student_rows_accepts_semicolon_csv_and_explicit_pdf(tmp_path):
    csv_path = tmp_path / "liste.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(["Nom", "Prénom", "Email", "pdf_path"])
        writer.writerow(["DUPONT", "Alice", "alice@example.test", "Alice.pdf"])

    (tmp_path / "Alice.pdf").write_bytes(b"%PDF")

    students = read_student_rows(csv_path)

    assert len(students) == 1
    prenom, nom, recipient, pdf_path, copy_id = students[0]
    assert (prenom, nom, recipient, copy_id) == (
        "Alice",
        "DUPONT",
        "alice@example.test",
        1,
    )
    assert pdf_path is not None


@pytest.mark.parametrize(
    ("security", "ssl_expected"),
    [
        ("ssl", True),
        ("starttls", False),
        ("none", False),
    ],
)
def test_connect_smtp_modes(security, ssl_expected):
    server = MagicMock()
    smtp_ssl = patch(
        "send_pdf_summary_by_email.smtplib.SMTP_SSL",
        return_value=server,
    )
    smtp_plain = patch(
        "send_pdf_summary_by_email.smtplib.SMTP",
        return_value=server,
    )

    with smtp_ssl as smtp_ssl_class, smtp_plain as smtp_plain_class:
        result = connect_smtp(
            "smtp.example.test",
            465 if security == "ssl" else 587,
            security,
            "user@example.test",
            "secret",
        )

    assert result is server
    if ssl_expected:
        smtp_ssl_class.assert_called_once()
        smtp_plain_class.assert_not_called()
        server.ehlo.assert_called_once()
    elif security == "starttls":
        smtp_plain_class.assert_called_once()
        assert server.ehlo.call_count == 2
        server.starttls.assert_called_once()
    else:
        smtp_plain_class.assert_called_once()
        server.ehlo.assert_called_once()
        server.starttls.assert_not_called()
    server.login.assert_called_once_with("user@example.test", "secret")


def test_connect_smtp_authentication_error_has_no_password(capsys):
    with patch(
        "send_pdf_summary_by_email.smtplib.SMTP_SSL",
        side_effect=smtplib.SMTPAuthenticationError(535, b"Invalid credentials"),
    ):
        with pytest.raises(SystemExit) as raised:
            connect_smtp(
                "smtp.example.test",
                465,
                "ssl",
                "user@example.test",
                "mot-de-passe-secret",
            )

    assert raised.value.code == 1
    diagnostic = capsys.readouterr().err
    assert "smtp.example.test" in diagnostic
    assert "port=465" in diagnostic
    assert "sécurité=ssl" in diagnostic
    assert "mot-de-passe-secret" not in diagnostic
