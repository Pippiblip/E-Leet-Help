from server.scoring.static import analyze_static, prepare_code


def test_prepare_blanks_comments_without_changing_line_count():
    code = "def solve(): # secret comment\n    return 1\n"

    prepared, line_count = prepare_code(code, "python3")

    assert "secret comment" not in prepared
    assert prepared.count("\n") == code.count("\n")
    assert line_count == 2


def test_python_static_finds_debug_calls_and_loop_hidden_costs():
    code = """def solve(nums):
    for i in range(len(nums)):
        if nums[i] in nums[i + 1:]:
            print(nums[i])
"""

    result = analyze_static(code, "python")

    assert result.supported
    assert {hit["id"] for hit in result.hits} >= {"Q6", "C2"}
    assert result.time_signal["ub"] is None


def test_static_complexity_ignores_literal_bound_loop_depth():
    result = analyze_static(
        "def f():\n    for i in range(10):\n        for j in range(5):\n            pass\n",
        "python",
    )

    assert result.time_signal["depth"] == 0
    assert result.time_signal["ub"] == "n"


def test_python_nested_loops_over_same_iterable_are_corroborated():
    code = """def solve(nums):
    for i in nums:
        for j in nums:
            pass
"""
    result = analyze_static(code, "python")

    assert result.time_signal["same_iterable_nested_loops"]
    assert any(hit["metric"] == "nested_loop_same_iterable" for hit in result.hits)


def test_python_range_nested_loops_over_same_list_are_corroborated():
    code = """def solve(nums):
    for i in range(len(nums)):
        for j in range(len(nums)):
            pass
"""
    result = analyze_static(code, "python")

    assert result.time_signal["same_iterable_nested_loops"]


def test_python_nested_loops_over_different_iterables_are_not_corroborated():
    code = """def solve(nums, others):
    for i in nums:
        for j in others:
            pass
"""
    result = analyze_static(code, "python")

    assert not result.time_signal["same_iterable_nested_loops"]


def test_cpp_and_java_are_parsed_and_other_languages_are_provisional():
    cpp = analyze_static("class Solution { int f(int n) { return n; } };", "cpp")
    java = analyze_static("class Solution { int f(int n) { return n; } }", "java")
    js = analyze_static("function f() {}", "javascript")

    assert cpp.supported and not cpp.parse_error
    assert java.supported and not java.parse_error
    assert not js.supported
    assert js.time_signal["language"] == "na"


def test_python_mutable_default_and_long_function_static_hits():
    code = "def f(value=[]):\n" + "".join(f"    x{index} = {index}\n" for index in range(52))

    result = analyze_static(code, "python")

    assert {"Q10", "R8"} <= {hit["id"] for hit in result.hits}


def test_static_reports_cognitive_complexity_and_mutable_module_state():
    nested = "def f(value):\n" + "".join(
        "    " * depth + f"if value == {depth}:\n"
        for depth in range(1, 17)
    ) + "    " * 17 + "return value\n"
    code = "cache = []\n" + nested

    result = analyze_static(code, "python")

    assert any(hit["id"] == "R3" and hit["metric"] > 25 for hit in result.hits)
    assert any(hit["id"] == "Q7" for hit in result.hits)


def test_unsupported_language_comment_stripper_preserves_string_literals():
    code = 'const url = "https://example.test/a"; // private comment\n'

    prepared, line_count = prepare_code(code, "javascript")

    assert "https://example.test/a" in prepared
    assert "private comment" not in prepared
    assert line_count == 1
