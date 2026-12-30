#!/usr/bin/env python3
"""
covtool Parser: setzt cov_mark(id) in fremden C-Code.

Aufruf:
  python3 instrument.py <datei_oder_ordner> --mode statement --out build
  python3 instrument.py projekt --mode statement --out build/p --exclude "test*" --exclude "example*"
  python3 instrument.py projekt --mode function --hooks baremetal --out build/p

Modi:
  function   ein Marker am Anfang jeder Funktion
  statement  ein Marker vor jeder Anweisung
  loop       ein Marker am Anfang jedes Schleifenkörpers (for, while, do)

Hooks (optional):
  baremetal  cov_init() am Anfang von main, cov_poll() in der ersten Endlosschleife
  freertos   nur cov_init() in main, cov_poll() läuft über den Idle-Hook

Ergebnis im Ausgabeordner:
  die instrumentierten .c-Dateien (Rest vom Projekt wird mitkopiert)
  probe_map.csv   ID, Datei, Zeile, Funktion, Art
  cov_config.h    COV_NUM_PROBES (Gesamtzahl der Marker)
"""
import argparse
import fnmatch
import os
import subprocess
import re
import csv
import shutil
import sys
from pathlib import Path

import tree_sitter_c
from tree_sitter import Language, Parser

C_LANGUAGE = Language(tree_sitter_c.language())
parser = Parser(C_LANGUAGE)

MODES = ["function", "statement", "loop"]

# FreeRTOS schreibt Task-Funktionen mit Makros, die der Parser nicht kennt:
#   static portTASK_FUNCTION( vName, pvParameters )
# Nur fuer die Kopie, die der Parser sieht, wird daraus normales C:
#   void vName(void *pvParameters)
# Die Kopie ist gleich lang, damit alle Positionen und Zeilen stimmen.
TASK_MACRO = re.compile(
    rb"\b(portTASK_FUNCTION_PROTO|portTASK_FUNCTION)[ \t]*\([ \t]*(\w+)[ \t]*,[ \t]*(\w+)[ \t]*\)")


# Makros, die wie eine Schleife benutzt werden (Option --loop-macro), z.B.
# cJSON_ArrayForEach. Der Parser kennt Makros nicht. Darum wird NAME(...) in der
# Kopie fuer den Parser durch while(x) ersetzt (gleiche Laenge, Zeilenumbrueche
# bleiben erhalten).
LOOP_MACROS = []


def mask_loop_macros(src, names):
    out = bytearray(src)
    for name in names:
        pat = re.compile(rb"\b" + re.escape(name.encode()) + rb"\s*\(")
        for m in pat.finditer(src):
            start = m.start()
            line_start = src.rfind(b"\n", 0, start) + 1
            if src[line_start:start].strip().startswith(b"#"):
                continue          # #define-Zeile nicht anfassen
            depth = 0
            end = None
            i = m.end() - 1
            while i < len(src):
                c = src[i:i + 1]
                if c == b"(":
                    depth += 1
                elif c == b")":
                    depth -= 1
                    if depth == 0:
                        end = i + 1
                        break
                i += 1
            if end is None or end - start < 8:
                continue
            if b"\n" in src[start:start + 8]:
                continue
            for k in range(start, end):
                if src[k:k + 1] != b"\n":
                    out[k] = 32
            out[start:start + 8] = b"while(x)"
    return bytes(out)


def mask_macros(src):
    def repl(m):
        new = b"void " + m.group(2) + b"(void *" + m.group(3) + b")"
        return new + b" " * (len(m.group(0)) - len(new))
    src = TASK_MACRO.sub(repl, src)
    return mask_loop_macros(src, LOOP_MACROS)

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


KINDS = None   # None = alle Arten, sonst Menge der erlaubten Arten
ALL_KINDS = ["if", "switch", "for", "while", "do", "return", "jump",
             "decl", "call", "assign", "expr"]


def statement_kind(node):
    """Art einer Anweisung fuer den Bericht: if, switch, for, while, do,
    return, jump, decl, call, assign, expr."""
    t = node.type
    simple = {"if_statement": "if", "switch_statement": "switch",
              "for_statement": "for", "while_statement": "while",
              "do_statement": "do", "return_statement": "return",
              "break_statement": "jump", "continue_statement": "jump",
              "goto_statement": "jump", "declaration": "decl"}
    if t in simple:
        return simple[t]
    if t == "expression_statement":
        for c in node.children:
            if c.is_named:
                if c.type == "call_expression":
                    return "call"
                if c.type in ("assignment_expression", "update_expression"):
                    return "assign"
                break
    return "expr"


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
            kind_ok = KINDS is None or statement_kind(node) in KINDS
            if not kind_ok:
                ok = wrap = False
            if ok:
                probes.append({"pos": node.start_byte, "line": line,
                               "func": func, "kind": statement_kind(node),
                               "inserts": [(node.start_byte, "cov_mark(@ID@); ")]})
            elif wrap:
                # Anweisung ohne Klammern: Klammern ergänzen
                probes.append({"pos": node.start_byte, "line": line,
                               "func": func, "kind": statement_kind(node),
                               "inserts": [(node.start_byte, "{ cov_mark(@ID@); "),
                                           (node.end_byte, " }")]})
            elif kind_ok and t in SIMPLE_TYPES and ptype in UNBRACED_PARENTS:
                skipped += 1

        for child in node.children:
            stack.append((child, func))
    return probes, skipped


INFINITE_CONDS = {"1", "true", "TRUE"}


def is_infinite_loop(node, src):
    t = node.type
    if t in ("while_statement", "do_statement"):
        cond = node.child_by_field_name("condition")
        if cond is None:
            return False
        c = text(cond, src).strip().strip("()").strip()
        return c in INFINITE_CONDS
    if t == "for_statement":
        return all(node.child_by_field_name(f) is None
                   for f in ("initializer", "condition", "update"))
    return False


def find_hooks(root, src, hooks):
    """Sucht main() und die erste Endlosschleife darin.
    Gibt (edits, info) zurück. edits = Liste aus (Position, Text),
    info = Beschreibung für die Konsole, oder None wenn kein main."""
    main_def = None
    stack = [root]
    while stack:
        n = stack.pop()
        if n.type == "function_definition" and function_name(n, src) == "main":
            main_def = n
            break
        if n.type != "ERROR":
            stack.extend(n.children)
    if main_def is None:
        return [], None
    body = main_def.child_by_field_name("body")
    if body is None or body.type != "compound_statement":
        return [], None

    edits = [(body.start_byte + 1, " cov_platform_init(); cov_init();")]
    info = {"main_line": main_def.start_point[0] + 1, "loop_line": None}
    if hooks == "baremetal":
        loops = []
        stack = [body]
        while stack:
            n = stack.pop()
            if n.type in ("while_statement", "do_statement", "for_statement") \
                    and is_infinite_loop(n, src):
                loops.append(n)
            if n.type != "ERROR":
                stack.extend(n.children)
        if loops:
            loop = min(loops, key=lambda n: n.start_byte)
            lb = loop.child_by_field_name("body")
            if lb is not None:
                if lb.type == "compound_statement":
                    edits.append((lb.start_byte + 1, " cov_poll();"))
                else:
                    edits.append((lb.start_byte, "{ cov_poll(); "))
                    edits.append((lb.end_byte, " }"))
                info["loop_line"] = loop.start_point[0] + 1
    return edits, info


# Zeilen, die nach dem Praeprozessor uebrig bleiben (Option --cpp).
# CPP = [Compiler, Argumente ...]; leer = Funktion aus.
CPP = []
LINEMARK = re.compile(r'^# (\d+) "(.*?)"')


def active_lines(path):
    """Gibt (Menge der aktiven Originalzeilen, Fehlertext) zurueck.
    Bei einem Fehler im Praeprozessor (None, Text)."""
    try:
        r = subprocess.run(CPP + ["-E", str(path)], capture_output=True,
                           text=True, errors="replace", timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        return None, str(e)
    if r.returncode != 0:
        msg = r.stderr.strip().splitlines()
        return None, (msg[0] if msg else "Fehler im Praeprozessor")
    target = os.path.realpath(str(path))
    here = False
    lineno = 0
    active = set()
    for ln in r.stdout.splitlines():
        m = LINEMARK.match(ln)
        if m:
            lineno = int(m.group(1))
            here = os.path.realpath(m.group(2)) == target
            continue
        if here:
            if ln.strip():
                active.add(lineno)
            lineno += 1
    return active, None


def instrument_file(path, root, mode, next_id, rows, hooks="none"):
    orig = path.read_bytes()
    src = mask_macros(orig)   # gleich lange Kopie fuer den Parser
    tree = parser.parse(src)
    if tree.root_node.has_error:
        lines = error_lines(tree.root_node)
        shown = ", ".join(str(n) for n in lines[:15])
        more = " ..." if len(lines) > 15 else ""
        print(f"  Warnung: {path.name}: Parse-Fehler in {len(lines)} Stelle(n), "
              f"Zeilen {shown}{more}. Dort wird nichts instrumentiert.")
    probes, skipped = collect_probes(tree.root_node, src, mode)
    if CPP:
        act, err = active_lines(path)
        if act is None:
            print(f"  Warnung: {path.name}: Praeprozessor-Lauf fehlgeschlagen "
                  f"({err}). Alle Zeilen werden wie bisher behandelt.")
        else:
            kept = [p for p in probes if p["line"] in act]
            if len(kept) != len(probes):
                print(f"  Info: {path.name}: {len(probes) - len(kept)} Marker in "
                      f"vom Praeprozessor abgeschalteten Zeilen weggelassen")
            probes = kept
    probes.sort(key=lambda p: p["pos"])

    src_lines = orig.decode("utf-8", errors="replace").splitlines()
    rel = path.relative_to(root).as_posix()
    edits = []
    seq = 0
    hook_info = None
    if hooks != "none":
        hook_edits, hook_info = find_hooks(tree.root_node, src, hooks)
        # negative Reihenfolge: Hooks stehen an gleicher Stelle vor den Markern,
        # sonst würde cov_init() einen davor gesetzten Marker wieder löschen
        for i, (pos, txt) in enumerate(hook_edits):
            edits.append((pos, i - len(hook_edits) - 1, txt))
    for p in probes:
        pid = next_id
        next_id += 1
        ln = p["line"]
        txt = " ".join(src_lines[ln - 1].split())[:70] if 0 < ln <= len(src_lines) else ""
        rows.append([pid, rel, ln, p["func"], p["kind"], txt])
        for pos, txt in p["inserts"]:
            edits.append((pos, seq, txt.replace("@ID@", str(pid))))
            seq += 1

    # von hinten nach vorne einfügen, damit Positionen davor gültig bleiben
    out = bytearray(orig)
    for pos, _, txt in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        out[pos:pos] = txt.encode("utf-8")

    # #line 1 sorgt dafür, dass Zeilennummern wie im Original bleiben
    header = b'#include "coverage.h"\n#line 1\n'
    return header + bytes(out), next_id, len(probes), skipped, hook_info


def main():
    ap = argparse.ArgumentParser(description="covtool Parser")
    ap.add_argument("input", help="C-Datei oder Projektordner")
    ap.add_argument("--mode", choices=MODES, default="statement")
    ap.add_argument("--out", default="build", help="Ausgabeordner")
    ap.add_argument("--exclude", action="append", default=[], metavar="MUSTER",
                    help="Dateien nicht instrumentieren (z.B. 'test*'), "
                         "mehrfach möglich. Muster gilt für Pfad und Dateiname")
    ap.add_argument("--hooks", choices=["none", "baremetal", "freertos"],
                    default="none",
                    help="cov_init()/cov_poll() automatisch einfügen. "
                         "baremetal: Init am Anfang von main, Poll in der ersten "
                         "Endlosschleife. freertos: nur Init (Poll über den "
                         "Idle-Hook)")
    ap.add_argument("--loop-macro", action="append", default=[], metavar="NAME",
                    help="Makro, das wie eine Schleife benutzt wird, (z.B. cJSON_ArrayForEach)")
    ap.add_argument("--cpp", metavar="COMPILER",
                    help="Compiler fuer gcc -E: Marker in abgeschalteten "
                         "Zeilen (#if) werden weggelassen")
    ap.add_argument("--cpp-arg", action="append", default=[], metavar="ARG",
                    help="Option fuer den Praeprozessor, als --cpp-arg=-DNAME")
    ap.add_argument("--kinds", metavar="ARTEN",
                    help="nur diese Anweisungsarten markieren, mit Komma "
                         "getrennt: " + ",".join(ALL_KINDS))
    ap.add_argument("--force", action="store_true",
                    help="Ausgabeordner überschreiben, falls er existiert")
    args = ap.parse_args()
    LOOP_MACROS.extend(args.loop_macro)
    if args.kinds:
        global KINDS
        KINDS = set(k.strip() for k in args.kinds.split(",") if k.strip())
        falsch = KINDS - set(ALL_KINDS)
        if falsch:
            ap.error("unbekannte Art: " + ",".join(sorted(falsch))
                     + " (erlaubt: " + ",".join(ALL_KINDS) + ")")
    if args.cpp:
        CPP.extend([args.cpp] + args.cpp_arg)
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
    hook_found = None
    for f in files:
        data, next_id, n, skipped, hook_info = instrument_file(
            f, root, args.mode, next_id, rows, args.hooks)
        total_skipped += skipped
        (out / f.relative_to(root)).write_bytes(data)
        print(f"  {f.relative_to(root)}: {n} Marker")
        if hook_info is not None:
            hook_found = (f.relative_to(root), hook_info)
            print(f"    main() in Zeile {hook_info['main_line']}: "
                  f"cov_platform_init() und cov_init() eingefügt")
            if args.hooks == "baremetal":
                if hook_info["loop_line"]:
                    print(f"    Endlosschleife in Zeile {hook_info['loop_line']}: "
                          f"cov_poll() eingefügt")
                else:
                    print("    WARNUNG: keine Endlosschleife in main() gefunden. "
                          "cov_poll() selbst in die Hauptschleife setzen.")
            else:
                print("    FreeRTOS: cov_poll() muss im Idle-Hook laufen "
                      "(runtime/cov_freertos.c).")

    with open(out / "probe_map.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "file", "line", "function", "kind", "text"])
        w.writerows(rows)

    (out / "cov_config.h").write_text(
        "#ifndef COV_CONFIG_H\n#define COV_CONFIG_H\n"
        f"#define COV_NUM_PROBES {next_id}\n#endif\n")

    if args.hooks != "none" and hook_found is None:
        print("\nWARNUNG: kein main() gefunden. cov_platform_init(), cov_init() "
              "und cov_poll() selbst einfügen.")
    for f in skipped_files:
        print(f"  {f.relative_to(root)}: ausgeschlossen")
    print(f"\nModus {args.mode}: {next_id} Marker in {len(files)} Datei(en)")
    if total_skipped:
        print(f"Übersprungen (Anweisung ohne Klammern, nicht umwickelbar): {total_skipped}")
    print(f"Ausgabe: {out}")


if __name__ == "__main__":
    main()
