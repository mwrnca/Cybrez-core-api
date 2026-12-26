from io import BytesIO

from docx import Document

from app.services.school_integrity_service import extract_submission_text


def make_pdf(text: str) -> bytes:
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        (
            f"<< /Length {len(content)} >>\nstream\n".encode("ascii")
            + content
            + b"\nendstream"
        ),
    ]
    document = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, item in enumerate(objects, start=1):
        offsets.append(len(document))
        document.extend(f"{index} 0 obj\n".encode("ascii"))
        document.extend(item)
        document.extend(b"\nendobj\n")
    xref_offset = len(document)
    document.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    document.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        document.extend(f"{offset:010} 00000 n \n".encode("ascii"))
    document.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(document)


def make_docx(text: str) -> bytes:
    document = Document()
    document.add_paragraph(text)
    result = BytesIO()
    document.save(result)
    return result.getvalue()


def test_integrity_extractor_reads_txt_pdf_and_docx():
    sentence = (
        "Text extraction reads this document and provides words for review."
    )
    txt = extract_submission_text(sentence.encode("utf-8"), ".txt")
    pdf = extract_submission_text(make_pdf(sentence), ".pdf")
    docx = extract_submission_text(make_docx(sentence), ".docx")

    assert sentence in txt.text
    assert sentence in pdf.text
    assert sentence in docx.text
    assert not txt.truncated
    assert not pdf.truncated
    assert not docx.truncated
