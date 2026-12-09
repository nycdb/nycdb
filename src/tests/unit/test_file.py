import nycdb
from nycdb.file import csv_starts_like_csv, safe_int

import time
import http.server
import os
import multiprocessing

mp = multiprocessing.get_context('fork')

def test_file_constructor_with_dest():
    file_dict = { 'url': 'http://example.com', 'dest': 'example.csv' }
    f = nycdb.File(file_dict)
    assert f.url == 'http://example.com'
    assert f.dest == os.path.abspath('./data/example.csv')


def test_file_constructor_without_dest():
    file_dict = { 'url': 'http://example.com/test.csv' }
    f = nycdb.File(file_dict)
    assert f.dest == os.path.abspath('./data/test.csv')


def server_process(directory):
    def run():
        os.chdir(directory)
        httpd = http.server.HTTPServer( ('', 6789), http.server.SimpleHTTPRequestHandler)
        httpd.serve_forever()

    p = mp.Process(target=run)
    p.start()
    time.sleep(0.1)
    return p

def test_download_file(tmpdir):
    f = tmpdir.mkdir("www").join("file.txt")
    f.write('i am a file')
    dest = tmpdir.join('data/saved_filed.txt')
    p = server_process(tmpdir.strpath)
    assert dest.check() is False
    nycdb.file.download_file('http://127.0.0.1:6789/www/file.txt', dest.strpath)
    p.terminate()
    assert dest.check() is True
    assert tmpdir.join('data').check() is True
    assert dest.read() == 'i am a file'
    # This should return True and not attempt to download the file again:
    assert nycdb.file.download_file('http://localhost:6789/www/file.txt', dest.strpath)


def test_csv_starts_like_csv(tmpdir):
    good = tmpdir.join("good.csv")
    good.write('"Exempt Code","SDEA Code"\n')
    assert csv_starts_like_csv(good.strpath) is True

    bad = tmpdir.join("bad.csv")
    bad.write('{\n  "error": true\n')
    assert csv_starts_like_csv(bad.strpath) is False

    empty = tmpdir.join("empty.csv")
    empty.write("")
    assert csv_starts_like_csv(empty.strpath) is False


def test_download_skips_invalid_cached_csv(tmpdir):
    dest = tmpdir.join("dof_exemption_classification_codes.csv")
    dest.write("{\n")
    received = []

    class FakeResponse:
        headers = {"content-length": "3"}

        def iter_content(self, chunk_size):
            received.append(True)
            yield b"a,b\n"

    import nycdb.file as file_mod

    orig_get = file_mod.requests.get

    def fake_get(url, stream=True):
        return FakeResponse()

    file_mod.requests.get = fake_get
    try:
        file_mod.download_file("http://example.com/x.csv", dest.strpath)
    finally:
        file_mod.requests.get = orig_get

    assert received == [True]
    assert dest.read() == "a,b\n"


def test_safe_int():
    assert safe_int(None) is None
    assert safe_int('') is None
    assert safe_int('blaah') is None
    assert safe_int('15') == 15
