from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

doc = Document("ASSIGNMENT_03_DOCUMENT_PROCESSING_ETL 1.docx")

def iter_block_items(parent):
    from docx.oxml.ns import qn
    body = parent.element.body
    for child in body.iterchildren():
        if child.tag == qn('w:p'):
            yield Paragraph(child, parent)
        elif child.tag == qn('w:tbl'):
            yield Table(child, parent)

for block in iter_block_items(doc):
    if isinstance(block, Paragraph):
        style = block.style.name if block.style else ""
        text = block.text.strip()
        if text:
            prefix = f"[{style}] " if style and style != "Normal" else ""
            print(f"{prefix}{text}")
    elif isinstance(block, Table):
        print("--- TABLE START ---")
        for row in block.rows:
            cells = [c.text.strip().replace("\n", " | ") for c in row.cells]
            print(" || ".join(cells))
        print("--- TABLE END ---")
