"""Docling engine — the ONE DocumentConverter for the worker process.

WHY a separate module with a lazy singleton: the converter loads Docling's
AI models at construction (layout/table/OCR models — seconds + RAM). The
backend API imports worker task modules to reach .delay(); if the converter
were built at import time (or per task), the API process would pay that cost
and tasks would re-load models constantly. A lazy process-level singleton
means: API imports stay cheap, workers load models exactly once.

Configuration (docling 2.158.0, verified by runtime introspection):
  * do_ocr — on by default; scanned pages get OCR'd (spec 05 step 2).
  * do_table_structure — on by default; tables become real grids (spec FR2).
  * generate_picture_images — ON (default off): without it PictureItem has
    no image bytes and the figures table stays empty (spec 05 step 3).
"""

from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption

_converter: DocumentConverter | None = None


def get_converter() -> DocumentConverter:
    """Return the process-wide converter, building it on first use."""
    global _converter
    if _converter is None:
        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = True                     # scanned-page fallback (spec 05)
        pipeline_options.do_table_structure = True         # grid extraction (spec FR2)
        pipeline_options.generate_picture_images = True    # bytes for the figures table

        _converter = DocumentConverter(
            format_options={"pdf": PdfFormatOption(pipeline_options=pipeline_options)}
        )
    return _converter
