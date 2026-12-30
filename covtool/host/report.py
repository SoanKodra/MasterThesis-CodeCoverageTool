#!/usr/bin/env python3
"""
covtool Host-Report: verbindet den Dump vom Board mit probe_map.csv.

Vom Board lesen:
  python3 host/report.py --map build/demo_statement/probe_map.csv --port /dev/ttyACM0 --baud 115200
Aus einer Textdatei lesen (zum Testen ohne Board):
  python3 host/report.py --map build/demo_statement/probe_map.csv --file dump.txt
Nur nicht abgedeckte Marker zeigen: --uncovered
"""
import argparse
import csv
import os
import sys
from collections import defaultdict

START = "=== coverage dump start ==="
END = "=== coverage dump end ==="

GREEN = "\033[32m"
RED = "\033[31m"
RESET = "\033[0m"


def read_map(path):
    probes = {}
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            probes[int(row["id"])] = {
                "file": row["file"], "line": int(row["line"]),
                "function": row["function"], "kind": row["kind"],
                "text": row.get("text", "")}
    return probes


def read_dump_lines(lines):
    """Gibt (IDs, Zeit in ms oder None) zurück. None, wenn kein Dump-Ende kam."""
    ids = set()
    time_ms = None
    inside = False
    for raw in lines:
        line = raw.strip()
        if line == START:
            inside = True
            ids = set()
            time_ms = None
        elif line == END and inside:
            return ids, time_ms
        elif inside and line.startswith("# time_ms="):
            time_ms = int(line.split("=", 1)[1])
        elif inside and line.isdigit():
            ids.add(int(line))
    return None


def zeige_fortschritt(zeile):
    """Zeigt die Fortschrittszeile des Boards: # progress=120/226 t=30000"""
    try:
        teil = zeile.strip()[len("# progress="):]
        zahlen, t = teil.split(" t=")
        c, n = zahlen.split("/")
        c, n, t = int(c), int(n), int(t)
    except ValueError:
        return
    prozent = 100.0 * c / n if n else 0.0
    msg = f"Fortschritt: {c} von {n} Markern ({prozent:.1f} %), {t / 1000:.0f} s"
    if sys.stderr.isatty():
        print("\r" + msg + "   ", end="", file=sys.stderr, flush=True)
    else:
        print(msg, file=sys.stderr, flush=True)


def serial_lines(port, baud, timeout):
    import serial
    with serial.Serial(port, baud, timeout=1) as ser:
        print(f"Warte auf Dump von {port} ({baud} Baud), "
              f"Board ggf. zurücksetzen ...", file=sys.stderr)
        waited = 0
        while waited < timeout:
            raw = ser.readline()
            if not raw:
                waited += 1
                continue
            waited = 0
            text = raw.decode("ascii", errors="replace")
            if text.startswith("# progress="):
                zeige_fortschritt(text)
            elif text.strip() == START and sys.stderr.isatty():
                print(file=sys.stderr)
            yield text


def main():
    ap = argparse.ArgumentParser(description="covtool Host-Report")
    ap.add_argument("--map", required=True, help="probe_map.csv vom Parser")
    ap.add_argument("--port", help="serieller Port, z.B. /dev/ttyACM0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--file", help="Dump aus Textdatei statt vom Board")
    ap.add_argument("--timeout", type=int, default=120,
                    help="Sekunden ohne Daten, bis abgebrochen wird")
    ap.add_argument("--uncovered", action="store_true",
                    help="nur nicht abgedeckte Marker auflisten")
    ap.add_argument("--all", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    if bool(args.port) == bool(args.file):
        sys.exit("Fehler: genau eines von --port oder --file angeben")

    probes = read_map(args.map)
    if args.file:
        with open(args.file) as fh:
            result = read_dump_lines(fh)
    else:
        result = read_dump_lines(serial_lines(args.port, args.baud, args.timeout))
    if result is None:
        sys.exit("Fehler: kein vollständiger Dump empfangen")
    ids, time_ms = result

    color = sys.stdout.isatty() and "NO_COLOR" not in os.environ

    def paint(text, code):
        return f"{code}{text}{RESET}" if color else text

    unknown = sorted(i for i in ids if i not in probes)
    covered = {i for i in ids if i in probes}
    total = len(probes)
    pct = 100.0 * len(covered) / total if total else 0.0

    print(f"Coverage: {len(covered)}/{total} Marker ({pct:.1f}%)")
    if time_ms is not None:
        print(f"Zeit vom Start bis zum Dump (Zeit des Boards): {time_ms / 1000:.2f} s")
    if unknown:
        print(f"Warnung: {len(unknown)} unbekannte IDs im Dump: {unknown[:10]}")

    per_file = defaultdict(lambda: [0, 0])
    per_kind = defaultdict(lambda: [0, 0])
    for pid, p in probes.items():
        per_file[p["file"]][1] += 1
        per_kind[p["kind"]][1] += 1
        if pid in covered:
            per_file[p["file"]][0] += 1
            per_kind[p["kind"]][0] += 1
    print("\nPro Datei:")
    for f in sorted(per_file):
        c, t = per_file[f]
        print(f"  {f}: {c}/{t} ({100.0 * c / t:.1f}%)")
    print("\nPro Art:")
    for k in sorted(per_kind):
        c, t = per_kind[k]
        print(f"  {k}: {c}/{t} ({100.0 * c / t:.1f}%)")

    print("\nNicht abgedeckt:" if args.uncovered else "\nMarker:")
    print(f"    {'Status':<11}  {'id':>4}  {'Zeile':>5}  {'Art':<6} Code")
    shown = 0
    last = None
    for i in sorted(probes):
        if args.uncovered and i in covered:
            continue
        p = probes[i]
        head = (p["file"], p["function"])
        if head != last:
            print(f"\n  {p['file']}  {p['function']}()")
            last = head
        if i in covered:
            status = paint("COVERED    ", GREEN)
        else:
            status = paint("NOT COVERED", RED)
        print(f"    {status}  {i:>4}  {p['line']:>5}  {p['kind']:<6} {p['text'][:60]}")
        shown += 1
    if shown == 0:
        print("  (keine)")


if __name__ == "__main__":
    main()
