"""Mutateur maison basé sur ``ast`` (déterministe, sans dépendance externe).

Opérateurs :
  ROR  relationnel     <  <-> <=, >  <-> >=, == <-> !=
  AOR  arithmétique    +  <-> -,  *  <-> /
  LCR  logique         and <-> or
  CRP  constante       entier/flottant c -> c+1 et c-1
  RET  return          return expr -> return None

Le mutant est produit en remplaçant UNIQUEMENT le segment source du nœud muté (positions de l'AST),
ce qui conserve la mise en forme et donne un diff lisible d'une ligne.
"""

from __future__ import annotations

import ast
import copy
import difflib
from dataclasses import asdict, dataclass

ROR = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}
AOR = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}
LCR = {ast.And: ast.Or, ast.Or: ast.And}
SYMBOL = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!=",
          ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.And: "and", ast.Or: "or"}


@dataclass
class Mutant:
    id: str
    file: str
    line: int
    operator: str
    original: str
    mutated: str
    diff: str
    source: str  # source complète du module muté

    def public(self) -> dict:
        d = asdict(self)
        d.pop("source")
        return d


def _skip_nodes(tree: ast.AST) -> set[int]:
    """Nœuds à ne pas muter : docstrings, annotations de type, f-strings."""
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.Module):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                skip.add(id(body[0].value))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for a in node.args.args + node.args.kwonlyargs:
                if a.annotation is not None:
                    skip.update(id(n) for n in ast.walk(a.annotation))
            if node.returns is not None:
                skip.update(id(n) for n in ast.walk(node.returns))
        if isinstance(node, ast.AnnAssign):
            skip.update(id(n) for n in ast.walk(node.annotation))
        if isinstance(node, ast.JoinedStr):
            skip.update(id(n) for n in ast.walk(node))
    return skip


def _sites(tree: ast.AST) -> list[tuple[ast.AST, str, object]]:
    """Liste ordonnée (nœud, opérateur, paramètre) des points de mutation."""
    skip = _skip_nodes(tree)
    out: list[tuple[ast.AST, str, object]] = []
    for node in ast.walk(tree):
        if id(node) in skip or not hasattr(node, "lineno"):
            continue
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                if type(op) in ROR:
                    out.append((node, "ROR", i))
        elif isinstance(node, ast.BinOp) and type(node.op) in AOR:
            out.append((node, "AOR", None))
        elif isinstance(node, ast.BoolOp) and type(node.op) in LCR:
            out.append((node, "LCR", None))
        elif (isinstance(node, ast.Constant) and isinstance(node.value, int | float)
              and not isinstance(node.value, bool)):
            if node.value in (float("inf"), float("-inf")):
                continue
            out.append((node, "CRP", +1))
            out.append((node, "CRP", -1))
        elif isinstance(node, ast.Return) and node.value is not None and not (
                isinstance(node.value, ast.Constant) and node.value.value is None):
            out.append((node, "RET", None))
    out.sort(key=lambda s: (s[0].lineno, s[0].col_offset, s[1], str(s[2])))  # type: ignore[attr-defined]
    return out


def _mutate_node(node: ast.AST, op: str, param: object) -> tuple[ast.AST, str]:
    new = copy.deepcopy(node)
    if op == "ROR":
        assert isinstance(new, ast.Compare) and isinstance(param, int)
        old = type(new.ops[param])
        new.ops[param] = ROR[old]()
        return new, f"{SYMBOL[old]} -> {SYMBOL[ROR[old]]}"
    if op == "AOR":
        assert isinstance(new, ast.BinOp)
        old = type(new.op)
        new.op = AOR[old]()
        return new, f"{SYMBOL[old]} -> {SYMBOL[AOR[old]]}"
    if op == "LCR":
        assert isinstance(new, ast.BoolOp)
        old = type(new.op)
        new.op = LCR[old]()
        return new, f"{SYMBOL[old]} -> {SYMBOL[LCR[old]]}"
    if op == "CRP":
        assert isinstance(new, ast.Constant) and isinstance(param, int)
        v = new.value
        new.value = v + param  # type: ignore[operator]
        return new, f"{v!r} -> {new.value!r}"
    if op == "RET":
        assert isinstance(new, ast.Return)
        new.value = ast.Constant(value=None)
        return new, "return <expr> -> return None"
    raise ValueError(op)


def _offset(lines: list[str], lineno: int, col: int) -> int:
    # col_offset de l'AST est en octets UTF-8
    return sum(len(x) for x in lines[: lineno - 1]) + len(lines[lineno - 1].encode("utf-8")[:col].decode("utf-8"))


def generate_mutants(source: str, filename: str) -> list[Mutant]:
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    mutants: list[Mutant] = []
    for k, (node, op, param) in enumerate(_sites(tree), 1):
        start = _offset(lines, node.lineno, node.col_offset)  # type: ignore[attr-defined]
        end = _offset(lines, node.end_lineno, node.end_col_offset)  # type: ignore[attr-defined]
        new_node, label = _mutate_node(node, op, param)
        replacement = ast.unparse(new_node)
        if op == "RET":
            replacement = "return None"
        mutated_src = source[:start] + replacement + source[end:]
        if mutated_src == source:
            continue
        try:
            ast.parse(mutated_src)
        except SyntaxError:
            continue
        diff = "".join(difflib.unified_diff(source.splitlines(keepends=True), mutated_src.splitlines(keepends=True),
                                            fromfile=filename, tofile=f"{filename} (mutant)", n=0))
        orig_line = lines[node.lineno - 1].strip()  # type: ignore[attr-defined]
        mut_line = mutated_src.splitlines()[node.lineno - 1].strip()  # type: ignore[attr-defined]
        mutants.append(Mutant(id=f"{filename}#{k}", file=filename, line=node.lineno,  # type: ignore[attr-defined]
                              operator=f"{op} {label}", original=orig_line, mutated=mut_line, diff=diff,
                              source=mutated_src))
    return mutants
