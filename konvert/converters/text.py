"""Word document to plain text, without needing Word."""

from __future__ import annotations

from pathlib import Path

import docx
from docx.table import Table

from konvert.engine import ConversionError, register


@register({"docx"}, {"txt"}, chain=False)
def docx_to_text(source: Path, folder: Path, target: str) -> list[Path]:
    try:
        document = docx.Document(str(source))
    except Exception as error:
        raise ConversionError(f"{source.name} is damaged or password protected.") from error
    lines = []
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            lines += ["\t".join(cell.text for cell in row.cells) for row in block.rows]
        else:
            lines.append(block.text)
    output = folder / "text.txt"
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [output]
