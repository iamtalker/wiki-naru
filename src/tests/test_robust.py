"""이상한 입력에도 죽거나 멈추거나 원본을 망치지 않는지: python src/tests/test_robust.py"""
import os
import sqlite3
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bulk  # noqa: E402
import cli  # noqa: E402
import editor  # noqa: E402
import preview  # noqa: E402
import wikiconv  # noqa: E402


def full(text, src):
    doc = wikiconv.parse(text, src, "t")
    preview.layout(doc)
    for dst in wikiconv.FORMATS:
        wikiconv.render(doc, dst, "t")


def test_deep_nesting():
    n = 1000
    for src, text in [("namumark", "{{{#!wiki\n" * n + "x\n" + "}}}\n" * n), ("namumark", "{{{+1 " * n + "x" + "}}}" * n),
                      ("namumark", "[* " * n + "x" + "]" * n), ("namumark", ">" * n + " x"),
                      ("markdown", ">" * n + " x"), ("markdown", "<details>\n" * n + "x\n" + "</details>\n" * n),
                      ("markdown", "".join(" " * i + "- x\n" for i in range(n))), ("dokuwiki", "> " * n + "x"),
                      ("mediawiki", "".join("*" * i + " x\n" for i in range(1, n)))]:
        full(text, src)


def test_huge_span():
    t0 = time.time()
    big = "9" * 5000
    for src, text in [("namumark", "||<-999999999> a ||"), ("namumark", f"||<-{big}><|{big}> a ||"),
                      ("mediawiki", '{|\n| colspan="999999999" | a\n|}'),
                      ("markdown", '<table><tr><td colspan="999999999">a</td></tr></table>'),
                      ("markdown", "| {.cs999999999} a |\n|---|\n| b |")]:
        full(text, src)
    assert time.time() - t0 < 30


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


def test_bulk(tmp):
    out = os.path.join(tmp, "out.zip")
    # cp949 마크다운
    bulk.convert_archive(make_zip(os.path.join(tmp, "cp.zip"), {"a.md": "한글 본문".encode("cp949")}), "markdown", "dokuwiki", out)
    with zipfile.ZipFile(out) as z:
        assert "한글 본문" in z.read("data/pages/a.txt").decode("utf-8")
    # 저장 위치가 원본이면 거절하고 원본은 그대로
    src = make_zip(os.path.join(tmp, "same.zip"), {"a.md": "x"})
    before = open(src, "rb").read()
    try:
        bulk.convert_archive(src, "markdown", "dokuwiki", src)
        raise AssertionError("원본에 덮어썼다")
    except ValueError:
        pass
    assert open(src, "rb").read() == before
    # 이상한 제목 표
    bulk.convert_archive(make_zip(os.path.join(tmp, "t.zip"), {"data/pages/a.txt": "x", "anywiki_titles.json": "[1]"}),
                         "dokuwiki", "markdown", out)
    # 빈 값이 있는 DB, 제목의 제어 문자
    dbp = os.path.join(tmp, "data.db")
    db = sqlite3.connect(dbp)
    db.execute("create table data(title text, data text)")
    db.execute("create table history(id text, title text, date text, ip text, send text)")
    db.executemany("insert into data values(?, ?)", [("a\x01b", "x"), (None, None)])
    db.execute("insert into history values('1', ?, NULL, NULL, NULL)", ("a\x01b",))
    db.commit()
    db.close()
    assert bulk.convert_archive(dbp, "opennamu", "mediawiki", out).pages == 1
    with zipfile.ZipFile(out) as z:
        ET.fromstring(z.read("mediawiki-import.xml"))
    # 깨진 XML: 오류 문구로 끝나고 임시 파일이 남지 않는다
    bad = os.path.join(tmp, "bad.xml")
    with open(bad, "w") as f:
        f.write("<mediawiki><page>")
    assert cli.main(["bulk", bad, "--from", "mediawiki", "--to", "markdown", "--out", out]) == 1
    try:
        bulk.convert_archive(bad, "mediawiki", "dokuwiki", out)
    except ET.ParseError:
        pass
    try:
        bulk.write_mediawiki((1 / 0 for _ in [1]), [], os.path.join(tmp, "m.zip"))
    except ZeroDivisionError:
        pass
    assert not [f for f in os.listdir(tmp) if "part" in f]


def test_files(tmp):
    for data in (b"a\r\nb", b"a\nb","한글".encode("cp949"), "한글\r\n".encode("utf-16")):
        text, enc, nl = editor.decode_file(data)
        assert editor.encode_file(text, enc, nl) == data and not editor.is_lossy(data, text), data
    data = b"\x81\x00\xff\xff abc"
    assert editor.is_lossy(data, editor.decode_file(data)[0])
    assert not editor.is_lossy("a�".encode("utf-8"), "a�")
    p = os.path.join(tmp, "w.txt")
    editor.write_file(p, b"old")
    editor.write_file(p, b"new")
    assert open(p, "rb").read() == b"new" and not os.path.exists(p + ".wikinaru-tmp")
    old = editor.SETTINGS_PATH
    editor.SETTINGS_PATH = os.path.join(tmp, "s.json")
    try:
        editor.save_settings({"size": "abc", "left": ["x"], "right": {}, "view": 3})
        assert editor.load_settings() == {"size": 11}
    finally:
        editor.SETTINGS_PATH = old


def main():
    test_deep_nesting()
    test_huge_span()
    with tempfile.TemporaryDirectory() as tmp:
        test_bulk(tmp)
        test_files(tmp)
    print("test_robust: 통과")


if __name__ == "__main__":
    main()
