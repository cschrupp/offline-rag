from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pytest

from offline_rag.ingestion.docling_parser import read_pdf_outline_metadata


class _Outline:
    def __init__(self, entries):
        self._entries = entries

    def iterate(self):
        return iter(self._entries)


class _FakeParser:
    def __init__(self, *, scheduled_pages: int = 0, entries=()) -> None:
        self.scheduled_pages = scheduled_pages
        self.entries = entries
        self.loaded_data = None
        self.page_numbers = None
        self.unloaded = False

    def load(self, data, *, page_numbers):
        self.loaded_data = data.read()
        self.page_numbers = page_numbers
        return "document-key"

    def page_count(self, _key):
        return 12

    def scheduled_page_count(self, _key):
        return self.scheduled_pages

    def get_annotations(self, _key):
        return SimpleNamespace(table_of_contents=_Outline(self.entries))

    def unload(self, _key):
        self.unloaded = True


def _install_parser(
    monkeypatch: pytest.MonkeyPatch,
    parser: _FakeParser,
) -> None:
    parse_package = ModuleType("docling_parse")
    parser_module = ModuleType("docling_parse.pdf_parser")
    parser_module.DoclingThreadedPdfParser = lambda _config: parser
    parser_module.ThreadedPdfParserConfig = lambda *, threads: threads
    parse_package.pdf_parser = parser_module
    monkeypatch.setitem(sys.modules, "docling_parse", parse_package)
    monkeypatch.setitem(sys.modules, "docling_parse.pdf_parser", parser_module)


def test_outline_reader_uses_metadata_only_and_preserves_authored_hierarchy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entries = [
        (
            0,
            SimpleNamespace(
                text="1 Scope",
                orig="Scope",
                marker="1",
                destination=SimpleNamespace(
                    page_no=2,
                    point=SimpleNamespace(x=12.0, y=30.0),
                    kind=SimpleNamespace(value="XYZ"),
                ),
            ),
        ),
        (
            1,
            SimpleNamespace(
                text="1.1 Coverage",
                orig=None,
                marker=None,
                destination=None,
            ),
        ),
    ]
    parser = _FakeParser(entries=entries)
    _install_parser(monkeypatch, parser)

    result = read_pdf_outline_metadata(b"private source bytes")

    assert result.page_count == 12
    assert parser.loaded_data == b"private source bytes"
    assert parser.page_numbers == []
    assert [entry.parent_ordinal for entry in result.entries] == [None, 0]
    assert result.entries[0].physical_page_number == 2
    assert result.entries[0].destination_x == 12.0
    assert result.entries[1].physical_page_number is None
    assert parser.unloaded


def test_outline_reader_fails_if_parser_schedules_page_decoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parser = _FakeParser(scheduled_pages=1)
    _install_parser(monkeypatch, parser)

    with pytest.raises(RuntimeError, match="scheduled page decoding"):
        read_pdf_outline_metadata(b"private source bytes")

    assert parser.unloaded
