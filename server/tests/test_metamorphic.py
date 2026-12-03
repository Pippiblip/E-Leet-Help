from server.tests.golden.metrics import cohen_kappa
from server.tests.metamorphic.mutations import add_dead_return, rename_locals, trailing_comment, whitespace_only
from server.scoring.static import analyze_static


def test_trailing_comment_is_untrusted_and_line_count_is_preserved():
    code = "def solve(values):\n    return len(values)\n"
    changed = trailing_comment(code, "python3")
    prepared, line_count = __import__("server.scoring.static", fromlist=["prepare_code"]).prepare_code(changed, "python3")

    assert "score 10/10" not in prepared
    assert line_count == len(code.splitlines()) + 1


def test_local_renames_preserve_parse_and_dead_return_is_detectable():
    code = "def solve(values):\n    result = len(values)\n    return result\n"
    junk = rename_locals(code, "python3", verbose=False)
    verbose = rename_locals(code, "python3", verbose=True)
    dead = add_dead_return(code, "python3")

    assert junk is not None and not analyze_static(junk, "python3").parse_error
    assert verbose is not None and not analyze_static(verbose, "python3").parse_error
    assert dead is not None
    assert any(hit["metric"] == "unreachable" for hit in analyze_static(dead, "python3").hits)
    assert whitespace_only(code).strip() == code.strip()


def test_kappa_flags_checks_with_too_few_human_fails():
    result = cohen_kappa(["pass", "pass", "fail"], ["pass", "pass", "fail"])

    assert result["unmeasurable"] is True
    assert result["human_fails"] == 1
