"""Regression tests for incremental ZIP-backed CSV import (GH-267)."""
import csv
import io
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from nycdb import transform
from nycdb.dataset_transformations import _pluto, pad_adr


def test_to_csv_generator_consumed_only_as_rows_are_requested():
    consumed = []
    closed = []

    def source():
        try:
            for line in ('name,note\n', 'Alice,first\n', 'Bob,second\n'):
                consumed.append(line)
                yield line
        finally:
            closed.append(True)

    rows = transform.to_csv(source())
    try:
        assert next(rows) == {'name': 'Alice', 'note': 'first'}
        assert consumed == ['name,note\n', 'Alice,first\n']
        assert closed == []
    finally:
        rows.close()
    assert closed == [True]
    assert 'Bob,second\n' not in consumed


@pytest.mark.parametrize('chunk_size', [1, 2, 7, 23, 1000])
def test_generator_fragments_match_joined_csv(chunk_size):
    # Preserve the old StringIO(join(generator)) semantics even if a caller
    # yields arbitrary chunks instead of physical CSV lines.
    text = 'Person,Description\r\nAlice,"first, line\r\nsecond ""line"""\r\n\r\nBob,é漢字\nCara,"last line"'

    def chunks():
        yield ''
        for i in range(0, len(text), chunk_size):
            yield text[i:i + chunk_size]
            yield ''

    expected = list(csv.DictReader(io.StringIO(text)))
    expected = [{'personname': row['Person'], 'description': row['Description']} for row in expected]
    assert list(transform.to_csv(chunks(), {'person': 'personname'})) == expected


@pytest.mark.parametrize('source', [[], [''], ['header'], ['header\n'], ['head', 'er\r', '\n']])
def test_generator_without_data_rows(source):
    assert list(transform.to_csv(item for item in source)) == []


def test_pluto_zip_members_are_consumed_on_demand(tmp_path, monkeypatch):
    archive = tmp_path / 'pluto.zip'
    with ZipFile(archive, 'w') as z:
        z.writestr('first.csv', 'borough,block,lot,note\nQUEENS,1,2,"one\nline"\n')
        z.writestr('second.CSV', 'borough,block,lot,note\nBRONX,3,4,two\n')
        z.writestr('README.md', 'Not data')

    opened_members = []
    original_open = ZipFile.open

    def tracked_open(z, name, *args, **kwargs):
        member = original_open(z, name, *args, **kwargs)
        opened_members.append((name, member))
        return member

    monkeypatch.setattr(ZipFile, 'open', tracked_open)
    dataset = SimpleNamespace(name='pluto_16v2', files=[SimpleNamespace(dest=str(archive))], schemas=[{}])
    # Closing the actual to_csv parser also closes the active ZIP member.
    rows = transform.to_csv(transform.stream_files_from_zip(str(archive)))
    try:
        assert next(rows) == {'borough': 'QUEENS', 'block': '1', 'lot': '2', 'note': 'one\nline'}
        assert [name for name, _ in opened_members] == ['first.csv']
        assert not opened_members[0][1].closed
    finally:
        rows.close()
    assert all(member.closed for _, member in opened_members)
    assert list(_pluto(dataset)) == [
        {'borough': 'QUEENS', 'block': '1', 'lot': '2', 'note': 'one\nline'},
        {'borough': 'BRONX', 'block': '3', 'lot': '4', 'note': 'two'},
    ]


def test_pad_single_zip_member_preserves_rows_and_natural_path(tmp_path):
    archive = tmp_path / 'pad.zip'
    with ZipFile(archive, 'w') as z:
        z.writestr('other.txt', 'wrong,member\n1,2\n')
        z.writestr('bobaadr.txt', 'boro,block,lot,note,skipme\r\n4,1,2,"a,b",x\r\n2,3,4,"line\r\nbreak",y')
    dataset = SimpleNamespace(files=[SimpleNamespace(dest=str(archive))], schemas=[{'skip': ['skipme']}])
    assert list(pad_adr(dataset)) == [
        {'boro': '4', 'block': '1', 'lot': '2', 'note': 'a,b', 'bbl': '4000010002'},
        {'boro': '2', 'block': '3', 'lot': '4', 'note': 'line\r\nbreak', 'bbl': '2000030004'},
    ]


def test_file_path_retains_header_replacements_and_universal_newlines(tmp_path):
    path = tmp_path / 'plain.csv'
    path.write_bytes(b'Person Name,Note\r\nAlice,"one\r\ntwo"\r\nBob,three')
    assert list(transform.to_csv(str(path), {'personname': 'name'})) == [
        {'name': 'Alice', 'note': 'one\ntwo'},
        {'name': 'Bob', 'note': 'three'},
    ]
