"""One small, evidence-bound repair per completed argv program. Recheck every input."""
import ast
import hashlib
import re
import symtable


def diagnose(result, case):
    if (result.returncode == case.exit and not result.stdout and case.output
            and result.stderr.rstrip(b"\r\n") == case.output.encode()):
        return "wrong_stream"
    if result.returncode and b"Traceback (most recent call last)" in result.stderr:
        # Python 3.12+ can append a suggestion to the last traceback line.
        match = re.match(rb"NameError: name '(sys|re|math|argparse|json)' is not defined(?:\.|$)",
                         result.stderr.rstrip().splitlines()[-1])
        if match:
            return "missing_" + match[1].decode("ascii")
        return "exception"
    if result.returncode != case.exit:
        return "exit_status"
    return "unexpected_output"


def propose(text, spec, result):
    errors = result.get("diagnostics", {})
    if not errors or set(errors) != set(result["failed"]) or len(set(errors.values())) != 1:
        return
    cause = next(iter(errors.values()))
    tree = ast.parse(text)
    if cause == "wrong_stream":
        expected = {ex["output"] for i, ex in enumerate(spec["examples"], 1) if f"example {i}" in errors}
        changed = False
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print"
                    and len(node.args) == 1 and isinstance(node.args[0], ast.Constant)
                    and node.args[0].value in expected and len(node.keywords) == 1
                    and node.keywords[0].arg == "file" and ast.unparse(node.keywords[0].value) == "sys.stderr"):
                node.keywords.clear()
                changed = True
        if not changed:
            return
    elif cause in {"missing_sys", "missing_argparse", "missing_math", "missing_json", "missing_re"}:
        name = cause[8:]
        scope = symtable.symtable(text, "<candidate>", "exec")
        if name in scope.get_identifiers():
            symbol = scope.lookup(name)
            if symbol.is_assigned() or symbol.is_imported() or symbol.is_declared_global():
                return
        if not any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == name
                   for n in ast.walk(tree)):
            return
        pos = int(ast.get_docstring(tree) is not None)
        while pos < len(tree.body) and isinstance(tree.body[pos], ast.ImportFrom) and tree.body[pos].module == "__future__":
            pos += 1
        tree.body.insert(pos, ast.Import(names=[ast.alias(name=name)]))
    else:
        return
    proposal = ast.unparse(ast.fix_missing_locations(tree)) + "\n"
    compile(proposal, "<repair>", "exec")
    return proposal, dict(kind=cause, previous_failed=list(errors),
                          source_sha256=hashlib.sha256(text.encode()).hexdigest())


def serialize_mapping(text, spec):
    """Recognize a direct hand-rendered mapping, without inferring the computation."""
    import json

    if spec.get("kind") != "argv" or not re.search(r"\bjson\b", spec["task"], re.I):
        return
    try:
        examples = [json.loads(x["output"]) for x in spec["examples"]]
        if not any(examples) or not all(
            isinstance(value, dict) and not case["exit"] and json.dumps(value) == case["output"]
            for case, value in zip(spec["examples"], examples)
        ):
            return
    except (ValueError, RecursionError):
        return
    if "_modai_json" in text:
        return
    tree = ast.parse(text)
    matches = []
    for node in ast.walk(tree):
        # Only accept a whole unfiltered mapping. Never change the selected
        # keys, value computation, printf conversions or destination stream.
        match node:
            case ast.Call(func=ast.Name(id="print"), keywords=[], args=[
                ast.JoinedStr(values=[
                    ast.Constant(value="{"),
                    ast.FormattedValue(conversion=-1, format_spec=None, value=ast.Call(
                        func=ast.Attribute(value=ast.Constant(value=", "), attr="join"),
                        keywords=[], args=[ast.GeneratorExp(
                            generators=[ast.comprehension(target=ast.Name(id=key),
                                iter=ast.Name(id=mapping), ifs=[], is_async=0)],
                            elt=ast.JoinedStr(values=[
                                ast.Constant(value='"'),
                                ast.FormattedValue(value=ast.Name(id=label), conversion=-1, format_spec=None),
                                ast.Constant(value='": '),
                                ast.FormattedValue(conversion=-1, format_spec=None, value=ast.Subscript(
                                    value=ast.Name(id=source), slice=ast.Name(id=index)))
                            ]))])),
                    ast.Constant(value="}")
                ])]) if key == label == index and mapping == source and key != mapping:
                matches.append((node, mapping))
    if len(matches) != 1:
        return
    call, name = matches[0]
    call.args[0] = ast.Call(func=ast.Attribute(value=ast.Name(id="_modai_json", ctx=ast.Load()),
        attr="dumps", ctx=ast.Load()), args=[ast.Name(id=name, ctx=ast.Load())], keywords=[])
    pos = int(ast.get_docstring(tree) is not None)
    while pos < len(tree.body) and isinstance(tree.body[pos], ast.ImportFrom) and tree.body[pos].module == "__future__":
        pos += 1
    tree.body.insert(pos, ast.Import(names=[ast.alias(name="json", asname="_modai_json")]))
    proposal = ast.unparse(ast.fix_missing_locations(tree)) + "\n"
    compile(proposal, "<serializer>", "exec")
    return proposal, dict(kind="json_mapping", source_sha256=hashlib.sha256(text.encode()).hexdigest())
