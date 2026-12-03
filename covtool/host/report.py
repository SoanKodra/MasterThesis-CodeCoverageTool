#!/usr/bin/env python3
"""
covtool Host-Report: verbindet den Dump vom Board mit probe_map.csv.

Vom Board lesen:
  python3 host/report.py --map build/demo_statement/probe_map.csv --port /dev/ttyACM0 --baud 115200
Aus einer Textdatei lesen (zum Testen ohne Board):
  python3 host/report.py --map build/demo_statement/probe_map.csv --file dump.txt
"""
import argparse
import csv
import sys
from collections import defaultdict

START = "=== coverage dump start ==="
END = "=== coverage dump end ==="


def read_map(path):
    probes = {}
    with open(path, newline="") as fh:
        for row in csv.DictReader(fh):
            probes[int(row["id"])] = {
                "file": row["file"], "line": int(row["line"]),
                "function": row["function"], "kind": row["kind"]}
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
            yield raw.decode("ascii", errors="replace")


def main():
    ap = argparse.ArgumentParser(description="covtool Host-Report")
    ap.add_argument("--map", required=True, help="probe_map.csv vom Parser")
    ap.add_argument("--port", help="serieller Port, z.B. /dev/ttyACM0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--file", help="Dump aus Textdatei statt vom Board")
    ap.add_argument("--timeout", type=int, default=120,
                    help="Sekunden ohne Daten, bis abgebrochen wird")
    ap.add_argument("--all", action="store_true",
                    help="auch abgedeckte Marker einzeln auflisten")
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
    for pid, p in probes.items():
        per_file[p["file"]][1] += 1
        if pid in covered:
            per_file[p["file"]][0] += 1
    print("\nPro Datei:")
    for f in sorted(per_file):
        c, t = per_file[f]
        print(f"  {f}: {c}/{t} ({100.0 * c / t:.1f}%)")

    print("\nNicht abgedeckt:")
    missing = [i for i in sorted(probes) if i not in covered]
    if not missing:
        print("  (keine)")
    for i in missing:
        p = probes[i]
        print(f"  id={i}  {p['file']}:{p['line']}  ({p['function']}, {p['kind']})")

    if args.all:
        print("\nAbgedeckt:")
        for i in sorted(covered):
            p = probes[i]
            print(f"  id={i}  {p['file']}:{p['line']}  ({p['function']}, {p['kind']})")


if __name__ == "__main__":
    main()
