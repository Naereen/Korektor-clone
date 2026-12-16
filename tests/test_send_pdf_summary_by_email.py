import csv

from send_pdf_summary_by_email import read_student_rows


def test_read_student_rows_detects_header_and_exports_pdf(tmp_path):
    csv_path = tmp_path / "liste-etudiants.csv"
    csv_path.write_text(
        "\n".join(
            [
                ",,CC :,45 convoqués,Date : ,Vendredi",
                ",,,,",
                ",TD,N° étudiant,Nom,Prénom,,Email",
                ",1,0,AAAA PROFESSEUR,Correction,,prof@example.test",
                ",1,558941,ABRIBAT,Quentin,,quentin@example.test",
                ",2,118850,AUBIN,Maureen,,",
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
        ("Quentin", "ABRIBAT", "quentin@example.test", 2),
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
