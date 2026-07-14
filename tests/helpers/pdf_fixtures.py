"""Helpers to build minimal text PDFs for tests (no extra PDF-writer dependency)."""

from __future__ import annotations

from pathlib import Path


def write_minimal_text_pdf(path: Path, text: str, *, title: str | None = None) -> Path:
    """Write a one-page PDF containing ``text`` using a Type1 Helvetica font."""
    # Escape PDF string special characters.
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    # Simple single-line content stream; multi-line via multiple Tj ops is unnecessary for tests.
    content = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET"
    content_bytes = content.encode("latin-1", errors="replace")

    objects: list[bytes] = []
    objects.append(b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n")
    objects.append(b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n")
    objects.append(
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources<< /Font<< /F1 5 0 R >> >> >>endobj\n"
    )
    objects.append(
        f"4 0 obj<< /Length {len(content_bytes)} >>stream\n".encode("ascii")
        + content_bytes
        + b"\nendstream\nendobj\n"
    )
    objects.append(b"5 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\n")

    info_obj_num = 6
    if title:
        safe_title = title.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        objects.append(f"{info_obj_num} 0 obj<< /Title ({safe_title}) >>endobj\n".encode("latin-1"))

    # Assemble with xref
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        out.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    trailer = f"trailer<< /Size {len(offsets)} /Root 1 0 R"
    if title:
        trailer += f" /Info {info_obj_num} 0 R"
    trailer += f" >>\nstartxref\n{xref_pos}\n%%EOF\n"
    out.extend(trailer.encode("ascii"))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(out))
    return path
