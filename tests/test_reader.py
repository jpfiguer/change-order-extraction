import io
from pathlib import Path

import pytest
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from co_extract import reader

SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "synthetic"


def pdf(path, pages, form=False):
    c = canvas.Canvas(str(path), pagesize=letter)
    for lines in pages:
        y = 740
        for line in lines:
            c.drawString(72, y, line)
            y -= 16
        if form:
            c.acroForm.textfield(name="amount", value="$12,345.67", x=130, y=674, width=120, height=18, forceBorder=True)
            c.acroForm.checkbox(name="deduct", checked=True, x=72, y=650, size=12)
        c.showPage()
    c.save()
    return str(path)


def on_stdin(monkeypatch, data: bytes):
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(data)))


def test_text_file_and_stdin(tmp_path, monkeypatch):
    p = tmp_path / "co.txt"
    p.write_text("CHANGE ORDER No. 3\n")
    doc = reader.load(str(p))
    assert (doc.kind, doc.text, doc.text_is_exact, doc.scanned) == ("text", "CHANGE ORDER No. 3\n", True, False)
    # pasted text arrives in whatever encoding the clipboard had: bad bytes are replaced, not fatal
    on_stdin(monkeypatch, b"pasted change order \xff caf\xc3\xa9")
    assert reader.load("-").text == "pasted change order \ufffd caf\u00e9"
    p.write_bytes(b"CHANGE ORDER\r\nNo. 3\r\n")  # windows line ends read the same from both
    on_stdin(monkeypatch, p.read_bytes())
    assert reader.load("-") == reader.load(str(p)) and reader.load(str(p)).text == "CHANGE ORDER\nNo. 3\n"


def test_a_pdf_is_read_as_a_pdf_whatever_it_is_called(tmp_path, monkeypatch):
    sample = SAMPLES / "A01_form.pdf"
    named = reader.load(str(sample))
    assert named.kind == "pdf" and "--- page 1 ---" in named.text
    for name in ("no_extension", "co.txt", "co.download"):
        (tmp_path / name).write_bytes(sample.read_bytes())
        doc = reader.load(str(tmp_path / name))
        assert doc == named and doc.images() == named.images()
    on_stdin(monkeypatch, sample.read_bytes())
    assert reader.load("-") == named


def test_what_we_do_not_read(tmp_path):
    (tmp_path / "co.docx").write_bytes(b"PK")
    with pytest.raises(reader.Unsupported):
        reader.load(str(tmp_path / "co.docx"))
    with pytest.raises(FileNotFoundError):
        reader.load(str(tmp_path / "missing.pdf"))


def test_a_broken_pdf_is_a_problem_not_a_crash(tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"%PDF-1.7 this is not really a pdf")
    doc = reader.load(str(tmp_path / "bad.pdf"))
    assert doc.pages == [] and "could not open pdf" in doc.problem and doc.text == ""


def test_typed_pdf(tmp_path):
    doc = reader.load(pdf(tmp_path / "a.pdf", [["CHANGE ORDER", "Change Order No.: 003"]]))
    assert [p.kind for p in doc.pages] == ["digital"]
    assert "Change Order No.: 003" in doc.text and doc.text.startswith("--- page 1 ---")
    assert doc.text_is_exact and not doc.scanned


def test_page_kinds_on_scans():
    image_only = reader.load(str(SAMPLES / "A03_form.pdf"))
    assert [p.kind for p in image_only.pages] == ["image"] and image_only.text == "" and image_only.scanned
    with_layer = reader.load(str(SAMPLES / "B08_letter.pdf"))
    assert [p.kind for p in with_layer.pages] == ["ocr_layer"]
    assert "Change Order" in with_layer.text and not with_layer.text_is_exact


def test_typed_pages_behind_a_scanned_form_do_not_make_the_text_exact(tmp_path):
    # seen on a county change order: page one is a scan with no text layer, the code chart behind it is typed
    Image.new("RGB", (850, 1100), "white").save(tmp_path / "scan.png")
    c = canvas.Canvas(str(tmp_path / "mixed.pdf"), pagesize=letter)
    c.drawImage(str(tmp_path / "scan.png"), 0, 0, width=612, height=792)
    c.showPage()
    c.drawString(72, 740, "CHANGE ORDER REASON CODES")
    c.showPage()
    c.save()
    doc = reader.load(str(tmp_path / "mixed.pdf"))
    assert [p.kind for p in doc.pages] == ["image", "digital"]
    assert doc.scanned and not doc.text_is_exact and "REASON CODES" in doc.text


def test_filled_in_form_fields_reach_the_text(tmp_path):
    doc = reader.load(pdf(tmp_path / "f.pdf", [["Amount:"]], form=True))
    assert doc.form == {"amount": "$12,345.67", "deduct": "checked"}
    assert "--- form fields ---\namount: $12,345.67\ndeduct: checked" in doc.text


def test_filled_in_form_fields_are_drawn_in_the_page_image(tmp_path):
    # without pdfium's init_forms() the field renders as an empty box and a vision model sees no amount
    (mime, data), = reader.load(pdf(tmp_path / "f.pdf", [["Amount:"]], form=True)).images()
    assert mime == "image/png"
    img = Image.open(io.BytesIO(data)).convert("L")
    box = img.crop((270, 205, 520, 250))
    dark = sum(1 for v in box.tobytes() if v < 128)
    assert dark > 900


def test_scans_go_out_as_jpeg():
    (mime, data), = reader.load(str(SAMPLES / "A03_form.pdf")).images()
    assert mime == "image/jpeg" and data[:2] == b"\xff\xd8"


def test_long_files_send_the_cover_and_the_pages_that_talk_like_a_change_order(tmp_path):
    pages = [["CHANGE ORDER No. 3"]] + [[f"backup sheet {i}"] for i in range(2, 9)] + [["contract sum", "signature of owner"]]
    doc = reader.load(pdf(tmp_path / "long.pdf", pages))
    picked = [p.number for p in doc.picked()]
    assert len(doc.pages) == 9 and len(picked) == reader.MAX_PAGES
    assert picked[0] == 1 and 9 in picked and picked == sorted(picked)
    assert "backup sheet 8" not in doc.text


def test_the_page_limit_can_be_lowered_for_a_small_model(monkeypatch):
    doc = reader.Doc("pdf", [reader.Page(i, f"page {i} change order" if i in (1, 4) else "backup", "digital") for i in range(1, 6)])
    assert [p.number for p in doc.picked()] == [1, 2, 3, 4, 5]
    monkeypatch.setenv("LLM_MAX_PAGES", "2")
    assert [p.number for p in doc.picked()] == [1, 4]  # page one, then the one that talks most like a change order
    monkeypatch.setenv("LLM_MAX_PAGES", "lots")
    assert len(doc.picked()) == 5
