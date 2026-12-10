"""harness.coverage: trace parsing counts multi-word statement verbs (GO TO, EXIT PROGRAM)."""
from harness import coverage


def test_collect_counts_single_and_multi_word_statements(tmp_path):
    src, trc = tmp_path / "src", tmp_path / "trc"
    src.mkdir()
    trc.mkdir()
    (src / "PROG.c").write_text("\n".join([
        "/* Line: 10 : Paragraph MAIN-PARA : PROG.cbl */",
        "/* Line: 11 : MOVE : PROG.cbl */",
        "/* Line: 12 : GO TO : PROG.cbl */",
        "/* Line: 13 : EXIT PROGRAM : PROG.cbl */",
        "/* Line: 14 : DISPLAY : PROG.cbl */",
        "/* Line: 99 : MOVE : COPYBOOK.cpy */",
    ]))
    (trc / "run00000.trc").write_text("\n".join([
        "Program-Id:  PROG             Paragraph:  MAIN-PARA        Line:     10",
        "Program-Id:  PROG             MOVE                         Line:     11",
        "Program-Id:  PROG             GO TO                        Line:     12",
        "Program-Id:  PROG             EXIT PROGRAM                 Line:     13",
    ]))
    r = coverage.collect(src, trc, {"PROG"})["PROG"]
    assert (r["statements"], r["statements_hit"], r["missed_lines"]) == (4, 3, [14])
    assert (r["paragraphs"], r["paragraphs_hit"]) == (1, 1)
