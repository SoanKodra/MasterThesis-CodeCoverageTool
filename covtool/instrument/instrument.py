#!/usr/bin/env python3
"""
covtool Parser: setzt cov_mark(id) in fremden C-Code.

Aufruf:
  python3 instrument.py <datei_oder_ordner> --mode statement --out build
  python3 instrument.py projekt --mode statement --out build/p --exclude "test*" --exclude "example*"

Modi:
  function   ein Marker am Anfang jeder Funktion
  statement  ein Marker vor jeder Anweisung
  loop       ein Marker am Anfang jedes Schleifenkörpers (for, while, do)

Ergebnis im Ausgabeordner:
  die instrumentierten .c-Dateien (Rest vom Projekt wird mitkopiert)
  probe_map.csv   ID, Datei, Zeile, Funktion, Art
  cov_config.h    COV_NUM_PROBES (Gesamtzahl der Marker)
"""
import argparse
import fnmatch
import csv
import shutil
import sys
from pathlib import Path

import tree_sitter_c
from tree_sitter import Language, Parser

C_LANGUAGE = Language(tree_sitter_c.language())
parser = Parser(C_LANGUAGE)

MODES = ["function", "statement", "loop"]

LOOP_TYPES = {"for_statement", "while_statement", "do_statement"}
SIMPLE_TYPES = {"expression_statement", "return_statement", "break_statement",
                "continue_statement", "goto_statement"}
STATEMENT_TYPES = SIMPLE_TYPES | LOOP_TYPES | {
    "if_statement", "switch_statement", "declaration"}

# Marker vor einer Anweisung ist nur sicher, wenn sie in einem Block steht.
SAFE_PARENTS = {"compound_statement", "case_statement"}
# Anweisungen ohne Klammern, hier würde ein Marker das Programm verändern.
UNBRACED_PARENTS = {"if_statement", "else_clause", "for_statement",
                    "while_statement", "do_statement", "labeled_statement"}


def text(node, src):
    return src[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def function_name(func_node, src):
    d = func_node.child_by_field_name("declarator")
    while d is not None and d.type != "identifier":
        d = d.child_by_field_name("declarator")
    return text(d, src) if d is not None else "?"


def is_unbraced_body(node):
    """True, wenn node der Körper eines if/else/for/while/do ohne Klammern ist."""
    p = node.parent
    if p is None:
        return False
    if p.type == "else_clause":
        return True
    for field in ("consequence", "body"):
        c = p.child_by_field_name(field)
        if c is not None and c.start_byte == node.start_byte \
                and c.end_byte == node.end_byte and c.type == node.type:
            return p.type in UNBRACED_PARENTS
    return False


def error_lines(root):
    """Zeilennummern aller Parse-Fehler (ERROR und fehlende Knoten)."""
    lines = []
    stack = [root]
    while stack:
        n = stack.pop()
        if n.type == "ERROR" or n.is_missing:
            lines.append(n.start_point[0] + 1)
            if n.type == "ERROR":
                continue
        if n.has_error or n.is_missing:
            stack.extend(n.children)
    return sorted(set(lines))


def collect_probes(root, src, mode):
    """Gibt (probes, skipped) zurück. Jeder Probe hat pos, line, func, kind
    und inserts = Liste aus (Byte-Position, Text mit Platzhalter @ID@)."""
    probes = []
    skipped = 0
    stack = [(root, None)]
    while stack:
        node, func = stack.pop()
        t = node.type
        if t == "ERROR":
            continue
        line = node.start_point[0] + 1

        if t == "function_definition":
            func = function_name(node, src)
            if mode == "function":
                body = node.child_by_field_name("body")
                if body is not None and body.type == "compound_statement":
                    probes.append({
                        "pos": body.start_byte, "line": line, "func": func,
                        "kind": "function",
                        "inserts": [(body.start_byte + 1, " cov_mark(@ID@);")]})

        elif mode == "loop" and t in LOOP_TYPES:
            body = node.child_by_field_name("body")
            if body is not None:
                if body.type == "compound_statement":
                    inserts = [(body.start_byte + 1, " cov_mark(@ID@);")]
                else:
                    # Körper ohne Klammern: Klammern ergänzen
                    inserts = [(body.start_byte, "{ cov_mark(@ID@); "),
                               (body.end_byte, " }")]
                probes.append({"pos": body.start_byte, "line": line,
                               "func": func, "kind": "loop",
                               "inserts": inserts})

        elif mode == "statement" and t in STATEMENT_TYPES:
            parent = node.parent
            ptype = parent.type if parent is not None else ""
            own_call = (t == "expression_statement"
                        and text(node, src).lstrip().startswith("cov_"))
            if t == "declaration":
                has_init = any(c.type == "init_declarator" for c in node.children)
                ok = has_init and ptype == "compound_statement"
                wrap = False
            else:
                ok = ptype in SAFE_PARENTS or ptype == "labeled_statement"
                wrap = (not ok) and is_unbraced_body(node)
            if own_call:
                ok = wrap = False
            if ok:
                probes.append({"pos": node.start_byte, "line": line,
                               "func": func, "kind": "statement",
                               "inserts": [(node.start_byte, "cov_mark(@ID@); ")]})
            elif wrap:
                # Anweisung ohne Klammern: Klammern ergänzen
                probes.append({"pos": node.start_byte, "line": line,
                               "func": func, "kind": "statement",
                               "inserts": [(node.start_byte, "{ cov_mark(@ID@); "),
                                           (node.end_byte, " }")]})
            elif t in SIMPLE_TYPES and ptype in UNBRACED_PARENTS:
                skipped += 1

        for child in node.children:
            stack.append((child, func))
    return probes, skipped


def instrument_file(path, root, mode, next_id, rows):
    src = path.read_bytes()
    tree = parser.parse(src)
    if tree.root_node.has_error:
        lines = error_lines(tree.root_node)
        shown = ", ".join(str(n) for n in lines[:15])
        more = " ..." if len(lines) > 15 else ""
        print(f"  Warnung: {path.name}: Parse-Fehler in {len(lines)} Stelle(n), "
              f"Zeilen {shown}{more}. Dort wird nichts instrumentiert.")
    probes, skipped = collect_probes(tree.root_node, src, mode)
    probes.sort(key=lambda p: p["pos"])

    rel = path.relative_to(root).as_posix()
    edits = []
    seq = 0
    for p in probes:
        pid = next_id
        next_id += 1
        rows.append([pid, rel, p["line"], p["func"], p["kind"]])
        for pos, txt in p["inserts"]:
            edits.append((pos, seq, txt.replace("@ID@", str(pid))))
            seq += 1

    # von hinten nach vorne einfügen, damit Positionen davor gültig bleiben
    out = bytearray(src)
    for pos, _, txt in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        out[pos:pos] = txt.encode("utf-8")

    # #line 1 sorgt dafür, dass Zeilennummern wie im Original bleiben
    header = b'#include "coverage.h"\n#line 1\n'
    return header + bytes(out), next_id, len(probes), skipped


def main():
    ap = argparse.ArgumentParser(description="covtool Parser")
    ap.add_argument("input", help="C-Datei oder Projektordner")
    ap.add_argument("--mode", choices=MODES, default="statement")
    ap.add_argument("--out", default="build", help="Ausgabeordner")
    ap.add_argument("--exclude", action="append", default=[], metavar="MUSTER",
                    help="Dateien nicht instrumentieren (z.B. 'test*'), "
                         "mehrfach möglich. Muster gilt für Pfad und Dateiname")
    ap.add_argument("--force", action="store_true",
                    help="Ausgabeordner überschreiben, falls er existiert")
    args = ap.parse_args()

    inp = Path(args.input).resolve()
    out = Path(args.out).resolve()
    if not inp.exists():
        sys.exit(f"Fehler: {inp} gibt es nicht")

    if inp.is_file():
        root, files = inp.parent, [inp]
    else:
        root, files = inp, sorted(inp.rglob("*.c"))

    def excluded(f):
        rel = f.relative_to(root).as_posix()
        return any(fnmatch.fnmatch(rel, m) or fnmatch.fnmatch(f.name, m)
                   for m in args.exclude)

    skipped_files = [f for f in files if excluded(f)]
    files = [f for f in files if not excluded(f)]

    # Sicherheit: nie den Eingabeordner löschen oder überschreiben
    if out == root or root in out.parents or out in root.parents:
        sys.exit("Fehler: Ausgabeordner und Eingabeordner dürfen sich nicht "
                 "überschneiden")
    if out.exists():
        if not args.force:
            sys.exit(f"Fehler: {out} existiert schon. Anderen Namen wählen "
                     f"oder --force benutzen")
        shutil.rmtree(out)

    if inp.is_dir():
        shutil.copytree(root, out)
    else:
        out.mkdir(parents=True)

    rows = []
    next_id = 0
    total_skipped = 0
    for f in files:
        data, next_id, n, skipped = instrument_file(f, root, args.mode,
                                                    next_id, rows)
        total_skipped += skipped
        (out / f.relative_to(root)).write_bytes(data)
        print(f"  {f.relative_to(root)}: {n} Marker")

    with open(out / "probe_map.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "file", "line", "function", "kind"])
        w.writerows(rows)

    (out / "cov_config.h").write_text(
        "#ifndef COV_CONFIG_H\n#define COV_CONFIG_H\n"
        f"#define COV_NUM_PROBES {next_id}\n#endif\n")

    for f in skipped_files:
        print(f"  {f.relative_to(root)}: ausgeschlossen")
    print(f"\nModus {args.mode}: {next_id} Marker in {len(files)} Datei(en)")
    if total_skipped:
        print(f"Übersprungen (Anweisung ohne Klammern, nicht umwickelbar): {total_skipped}")
    print(f"Ausgabe: {out}")


if __name__ == "__main__":
    main()
