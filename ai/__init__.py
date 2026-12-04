"""WattWise AI helpers for plain-language explanations and optional bill OCR.

Import submodules directly (`from ai.explain import explain`,
`from ai.ocr import extract_bill_data`) or as modules (`import ai.explain`,
`import ai.ocr`). Submodule names are intentionally not shadowed here.
"""

from ai import chatbot as chatbot  # noqa: F401
from ai import explain as explain  # noqa: F401
from ai import ocr as ocr  # noqa: F401

__all__ = ["chatbot", "explain", "ocr"]
