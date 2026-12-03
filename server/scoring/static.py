from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from tree_sitter import Language, Parser
import tree_sitter_cpp
import tree_sitter_java
import tree_sitter_python


_LANGUAGES = {
    "python": Language(tree_sitter_python.language()),
    "cpp": Language(tree_sitter_cpp.language()),
    "java": Language(tree_sitter_java.language()),
}
_ALIASES = {
    "python3": "python",
    "py": "python",
    "c++": "cpp",
    "cplusplus": "cpp",
}
_FUNCTION_NODES = {
    "function_definition",
    "method_declaration",
    "constructor_declaration",
    "lambda_expression",
    "lambda",
}
_CONTROL_NODES = {
    "if_statement",
    "for_statement",
    "while_statement",
    "do_statement",
    "enhanced_for_statement",
    "except_clause",
    "catch_clause",
    "conditional_expression",
    "ternary_expression",
    "switch_statement",
}
_SHORT_NAMES = {"i", "j", "k", "l", "r", "n", "m", "x", "y", "dp"}


@dataclass(frozen=True)
class StaticResult:
    language: str
    supported: bool
    hits: list[dict[str, Any]]
    time_signal: dict[str, Any]
    parse_error: bool


def _parser(language: str) -> tuple[str, Parser] | tuple[None, None]:
    normalized = _ALIASES.get(language.strip().lower(), language.strip().lower())
    grammar = _LANGUAGES.get(normalized)
    if grammar is None:
        return None, None
    parser = Parser(grammar)
    return normalized, parser


def _walk(node):
    yield node
    for child in node.named_children:
        yield from _walk(child)


def _text(source: bytes, node) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def prepare_code(code: str, language: str) -> tuple[str, int]:
    normalized, parser = _parser(language)
    if parser is None:
        return _blank_comments_fallback(code, language), max(1, len(code.splitlines()))
    source = code.encode("utf-8")
    tree = parser.parse(source)
    prepared = bytearray(source)
    for node in _walk(tree.root_node):
        if node.type != "comment":
            continue
        for index in range(node.start_byte, node.end_byte):
            if prepared[index] not in (10, 13):
                prepared[index] = 32
    result = prepared.decode("utf-8")
    return result, max(1, len(code.splitlines()))


def _blank_comments_fallback(code: str, language: str) -> str:
    hash_comments = language.strip().lower() in {"python", "python3", "py", "ruby", "bash", "sh"}
    result = list(code)
    index = 0
    quote = None
    escaped = False
    block = False
    line = False
    while index < len(code):
        char = code[index]
        following = code[index:index + 2]
        if line:
            if char in "\r\n":
                line = False
            else:
                result[index] = " "
        elif block:
            if following == "*/":
                result[index] = result[index + 1] = " "
                block = False
                index += 1
            elif char not in "\r\n":
                result[index] = " "
        elif quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
        elif char in {"'", '"', "`"}:
            quote = char
        elif following == "//" or following == "/*":
            result[index] = result[index + 1] = " "
            if following == "//":
                line = True
            else:
                block = True
            index += 1
        elif hash_comments and char == "#":
            line = True
            result[index] = " "
        index += 1
    return "".join(result)


def _function_nodes(root):
    return [node for node in _walk(root) if node.type in _FUNCTION_NODES]


def _function_sloc(source: bytes, node) -> int:
    text = _text(source, node)
    return sum(
        1 for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "//", "/*", "*"))
    )


def _cognitive(node, nesting: int = 0) -> int:
    total = 0
    next_nesting = nesting
    if node.type in _CONTROL_NODES:
        total += 1 + nesting
        next_nesting += 1
    elif node.type in {"else_clause", "elif_clause"}:
        total += 1
    elif node.type in {"boolean_operator", "binary_expression"}:
        operators = [
            child.type for child in node.children
            if child.type in {"and", "or", "&&", "||"}
        ]
        if operators:
            total += 1 + sum(operators[index] != operators[index - 1] for index in range(1, len(operators)))
    for child in node.named_children:
        total += _cognitive(child, next_nesting)
    return total


def _finding(identifier: str, start: int, end: int, metric: Any) -> dict[str, Any]:
    return {"id": identifier, "lines": list(range(start + 1, end + 2)), "metric": metric}


def _identifier_names(function, source: bytes) -> list[str]:
    result = []
    for node in _walk(function):
        if node.type == "variable_declarator":
            name = node.child_by_field_name("name")
            if name is not None:
                result.append(_text(source, name))
        elif node.type == "assignment":
            left = node.child_by_field_name("left")
            if left is not None and left.type == "identifier":
                result.append(_text(source, left))
    return result


def _defined_names(function, source: bytes) -> list[Any]:
    result = []
    for node in _walk(function):
        if node.type == "variable_declarator":
            name = node.child_by_field_name("name")
            if name is not None:
                result.append(name)
        elif node.type == "assignment":
            left = node.child_by_field_name("left")
            if left is not None and left.type == "identifier":
                result.append(left)
        elif node.type in {"for_in_clause", "enhanced_for_statement"}:
            name = node.child_by_field_name("left") or node.child_by_field_name("name")
            if name is not None and name.type == "identifier":
                result.append(name)
    return result


def _line_of(node) -> int:
    return node.start_point.row + 1


def _literal_loop(node, source: bytes) -> bool:
    text = _text(source, node)
    if node.type == "for_statement":
        if re.search(r"\brange\s*\(\s*\d+\s*(?:,\s*\d+\s*)?\)", text):
            return True
        if re.search(r"\b\w+\s*=\s*\d+\s*;\s*\w+\s*[<>=!]+\s*\d+", text):
            return True
    return False


def _contains_hidden_cost(node, source: bytes, code: str) -> list[Any]:
    candidates = []
    string_names = set(re.findall(
        r"\b(?:String|string|std::string)\s+([A-Za-z_]\w*)\b|"
        r"\b([A-Za-z_]\w*)\s*=\s*(?:['\"]|str\s*\()",
        code,
    ))
    string_names = {name for pair in string_names for name in pair if name}
    for candidate in _walk(node):
        text = _text(source, candidate)
        if candidate.type in {"call", "call_expression", "method_invocation"} and re.search(
            r"\.\s*(?:index|find|erase)\s*\(", text
        ):
            candidates.append(candidate)
        elif candidate.type in {"subscript", "subscript_expression"} and re.search(r":", text):
            candidates.append(candidate)
        elif candidate.type == "assignment" and re.search(r"\+\s*=", text):
            target = candidate.child_by_field_name("left")
            if target is not None and _text(source, target).rsplit(".", 1)[-1] in string_names:
                candidates.append(candidate)
        elif candidate.type == "comparison_operator" and re.search(r"\bin\b", text):
            candidates.append(candidate)
    return candidates


def _inside_loop(node) -> bool:
    return any(
        ancestor.type in {"for_statement", "while_statement", "do_statement", "enhanced_for_statement"}
        for ancestor in _ancestors(node)
    )


def _ancestors(node):
    current = node.parent
    while current is not None:
        yield current
        current = current.parent


def _max_loop_depth(node, source: bytes, depth: int = 0) -> int:
    loop = node.type in {
        "for_statement",
        "while_statement",
        "do_statement",
        "enhanced_for_statement",
    }
    next_depth = depth + int(loop and not _literal_loop(node, source))
    return max(
        [next_depth] + [_max_loop_depth(child, source, next_depth) for child in node.named_children]
    )


def _python_loop_iterable(node, source: bytes) -> str | None:
    if node.type != "for_statement":
        return None
    right = node.child_by_field_name("right")
    text = _text(source, right) if right is not None else _text(source, node)
    if right is None:
        match = re.search(r"\bfor\s+\w+\s+in\s+([^:\n]+)", text)
        text = match.group(1).strip() if match else ""
    text = re.sub(r"\s+", "", text)
    match = re.fullmatch(r"(?:enumerate|iter)\((.+)\)", text)
    if match:
        text = match.group(1)
    match = re.fullmatch(r"range\(len\(([^)]+)\)\)", text)
    if match:
        text = match.group(1)
    match = re.fullmatch(r"range\(([^)]+)\)", text)
    if match:
        text = match.group(1)
    return text or None


def _python_same_iterable_nested_loops(root, source: bytes) -> list[Any]:
    findings = []
    if root.type == "module" and not any(
        node.type == "for_statement"
        for node in _walk(root)
    ):
        return findings
    for node in _walk(root):
        if node.type != "for_statement":
            continue
        inner_iterable = _python_loop_iterable(node, source)
        if inner_iterable is None:
            continue
        for ancestor in _ancestors(node):
            if ancestor.type != "for_statement":
                continue
            outer_iterable = _python_loop_iterable(ancestor, source)
            if outer_iterable == inner_iterable:
                findings.append(_finding(
                    "C1",
                    node.start_point.row,
                    node.end_point.row,
                    "nested_loop_same_iterable",
                ))
                break
    return findings


def _multiple_loop_variables(node, source: bytes) -> bool:
    for candidate in _walk(node):
        if candidate.type not in {"for_statement", "enhanced_for_statement", "for_in_clause"}:
            continue
        text = _text(source, candidate)
        if re.search(r"\bfor\s+[\w*]+\s*,\s*[\w*]+\s+in\b", text):
            return True
        if re.search(r"\bfor\s*\([^;]*,\s*[^;]*;", text):
            return True
    return False


def _has_unbounded_loop(node, source: bytes) -> bool:
    for candidate in _walk(node):
        if candidate.type != "while_statement":
            continue
        text = _text(source, candidate)
        condition = candidate.child_by_field_name("condition")
        condition_text = _text(source, condition) if condition is not None else text.split("{", 1)[0]
        if re.fullmatch(r"\s*\(?\s*(?:true|1)\s*\)?\s*", condition_text, re.IGNORECASE):
            return True
    return False


def _is_recursive(function, source: bytes) -> bool:
    name = function.child_by_field_name("name")
    body = function.child_by_field_name("body")
    if name is None or body is None:
        return False
    expected = _text(source, name)
    for node in _walk(body):
        if node.type not in {"call", "call_expression", "method_invocation"}:
            continue
        target = node.child_by_field_name("function") or node.child_by_field_name("name")
        if target is not None and _text(source, target).rsplit(".", 1)[-1] == expected:
            return True
    return False


def _debug_call(node, source: bytes) -> bool:
    if node.type not in {"call", "call_expression", "method_invocation"}:
        return False
    target = node.child_by_field_name("function") or node.child_by_field_name("name")
    name = _text(source, target) if target is not None else _text(source, node).split("(", 1)[0]
    return name.rsplit(".", 1)[-1] in {"print", "println", "printf", "cerr", "clog", "debug"}


def _call_name(node, source: bytes) -> str:
    target = node.child_by_field_name("function") or node.child_by_field_name("name")
    if target is None:
        return ""
    return _text(source, target).rsplit(".", 1)[-1].rsplit("::", 1)[-1]


def _calls_named(root, source: bytes, names: set[str]) -> list[Any]:
    return [
        node for node in _walk(root)
        if node.type in {"call", "call_expression", "method_invocation"}
        and _call_name(node, source) in names
    ]


def _block_unreachable(node, source: bytes) -> list[dict[str, Any]]:
    findings = []
    for parent in _walk(node):
        children = parent.named_children
        terminated = False
        for child in children:
            if terminated and child.type not in {"comment"}:
                findings.append(_finding("Q6", child.start_point.row, child.end_point.row, "unreachable"))
                break
            if child.type in {"return_statement", "break_statement", "continue_statement", "throw_statement"}:
                terminated = True
    return findings


def analyze_static(code: str, language: str) -> StaticResult:
    normalized, parser = _parser(language)
    if parser is None:
        return StaticResult(
            language=language,
            supported=False,
            hits=[],
            time_signal={"lb": None, "ub": None, "suspect": False, "language": "na"},
            parse_error=False,
        )

    source = code.encode("utf-8")
    tree = parser.parse(source)
    root = tree.root_node
    functions = _function_nodes(root)
    hits: list[dict[str, Any]] = []

    for node in _walk(root):
        if _debug_call(node, source):
            hits.append(_finding("Q6", node.start_point.row, node.end_point.row, "debug_output"))
        elif node.type in {"binary_expression", "shift_expression"} and re.search(
            r"\b(?:cout|cerr|clog)\s*<<",
            _text(source, node),
        ):
            hits.append(_finding("Q6", node.start_point.row, node.end_point.row, "debug_output"))
        if node.type == "comment" and re.search(
            r"(?:^\s*(?:#|//|/\*+)\s*)(?:return|if|for|while|print|cout|System\.out)",
            _text(source, node),
        ):
            hits.append(_finding("Q6", node.start_point.row, node.end_point.row, "commented_out_code"))
        if node.parent == root and node.type in {"assignment", "expression_statement"} and re.search(
            r"=\s*(?:\[\]|\{\}|set\(\)|list\(\)|dict\(\))",
            _text(source, node),
        ):
            hits.append(_finding("Q7", node.start_point.row, node.end_point.row, "mutable_global_state"))
        if (
            node.type == "assignment"
            and re.search(r"=\s*(?:\[\]|\{\}|set\(\)|list\(\)|dict\(\))", _text(source, node))
            and any(ancestor.type == "class_definition" for ancestor in _ancestors(node))
            and not any(ancestor.type in _FUNCTION_NODES for ancestor in _ancestors(node))
        ):
            hits.append(_finding("Q7", node.start_point.row, node.end_point.row, "mutable_class_state"))
        if node.type in {"field_declaration", "declaration"} and re.search(
            r"\bstatic\b.*\b(?:vector|list|map|set|deque|array|unordered_map)\b",
            _text(source, node),
        ):
            hits.append(_finding("Q7", node.start_point.row, node.end_point.row, "mutable_static_state"))
    for function in functions:
        sloc = _function_sloc(source, function)
        if sloc > 50:
            hits.append(_finding("R8", function.start_point.row, function.end_point.row, sloc))
        cognitive = _cognitive(function)
        if cognitive >= 16:
            severity = 3 if cognitive > 25 else 2
            hits.append({
                **_finding("R3", function.start_point.row, function.end_point.row, cognitive),
                "sev": severity,
            })
        if normalized == "python":
            args = function.child_by_field_name("parameters")
            if args is not None and any(
                child.type in {"list", "dictionary", "set"}
                for child in _walk(args)
            ):
                hits.append(_finding("Q10", args.start_point.row, args.end_point.row, "mutable_default_argument"))
        names = _identifier_names(function, source)
        conventions = {
            "snake" if "_" in name else "camel"
            for name in names
            if name and name not in _SHORT_NAMES and (
                re.fullmatch(r"[a-z][a-zA-Z0-9]*", name) and re.search(r"[A-Z]", name)
                or re.fullmatch(r"[a-z][a-z0-9_]*", name) and "_" in name
            )
        }
        if len(conventions) > 1:
            hits.append(_finding("R7", function.start_point.row, function.end_point.row, "mixed_naming"))
        for definition in _defined_names(function, source):
            name = _text(source, definition)
            if name != "_" and len(re.findall(rf"\b{re.escape(name)}\b", _text(source, function))) == 1:
                hits.append(_finding("Q6", definition.start_point.row, definition.end_point.row, "unused_variable"))

    hits.extend(_block_unreachable(root, source))
    same_iterable_loops = []
    if normalized == "python":
        same_iterable_loops = _python_same_iterable_nested_loops(root, source)
        hits.extend(same_iterable_loops)
    if re.search(r"(?m)^\s*(?:\t+ +| +\t+)", code):
        hits.append(_finding("R7", 0, max(0, len(code.splitlines()) - 1), "mixed_indentation"))

    has_hidden_cost = False
    for node in _walk(root):
        if node.type in {"for_statement", "while_statement", "do_statement", "enhanced_for_statement"}:
            for candidate in _contains_hidden_cost(node, source, code):
                if _inside_loop(candidate):
                    has_hidden_cost = True
                    hits.append(_finding("C2", candidate.start_point.row, candidate.end_point.row, candidate.type))
        if node.type in {"integer", "number_literal", "decimal_integer_literal", "float"}:
            literal = _text(source, node).replace("_", "").lower()
            if literal not in {"-1", "0", "1", "2"}:
                hits.append(_finding("R6", node.start_point.row, node.end_point.row, literal))
        if node.type in {"binary_expression", "binary_operator"}:
            expression = _text(source, node)
            if re.search(r"\b(?:left|low|lo|l)\s*\+\s*(?:right|high|hi|r)\s*/\s*2\b", expression):
                hits.append(_finding("Q10", node.start_point.row, node.end_point.row, "overflow_prone_midpoint"))
                break
            if re.search(r"\b\w+\s*\*\s*\w+\b", expression) and normalized in {"cpp", "java"}:
                hits.append(_finding("Q10", node.start_point.row, node.end_point.row, "possible_integer_product_overflow"))
                break

    max_depth = _max_loop_depth(root, source)
    sort_calls = _calls_named(root, source, {"sort", "sorted"})
    has_sort = bool(sort_calls)
    sort_inside_loop = any(_inside_loop(call) for call in sort_calls)
    has_recursion = any(_is_recursive(function, source) for function in functions)
    hidden_cost = has_hidden_cost
    non_input_loop = _has_unbounded_loop(root, source)
    input_sort = has_sort
    sort_cost = "n log n" if input_sort else None
    identifiers = {
        _text(source, node)
        for node in _walk(root)
        if node.type in {"identifier", "type_identifier"}
    }
    problem_variables = sorted(identifiers & {"n", "m", "V", "E"})
    multiple_vars = _multiple_loop_variables(root, source) or len(problem_variables) > 1
    if multiple_vars or has_recursion or hidden_cost or non_input_loop or sort_inside_loop:
        upper = None
    else:
        upper = f"n^{max_depth}" if max_depth >= 2 else ("n log n" if has_sort else ("n" if max_depth == 1 else "n"))
    lower = None if multiple_vars else sort_cost
    suspect = max_depth >= 2 and not identifiers.intersection(
        {"pointer", "stack", "queue", "visited", "seen", "left", "right", "top", "bottom"}
    )
    return StaticResult(
        language=normalized,
        supported=True,
        hits=_deduplicate_hits(hits),
        time_signal={
            "lb": lower,
            "ub": upper,
            "suspect": suspect,
            "depth": max_depth,
            "multiple_variables": multiple_vars,
            "variables": problem_variables,
            "same_iterable_nested_loops": same_iterable_loops,
        },
        parse_error=bool(root.has_error),
    )
def _deduplicate_hits(hits):
    seen = set()
    result = []
    for hit in hits:
        key = (hit["id"], tuple(hit["lines"]), hit["metric"])
        if key not in seen:
            seen.add(key)
            result.append(hit)
    return result
