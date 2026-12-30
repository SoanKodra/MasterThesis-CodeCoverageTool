#!/usr/bin/env python3
"""
covtool: ein Befehl von fremdem C-Code bis zum Coverage-Report.

Ablauf: instrument -> build -> flash -> report

Beispiele:
  python3 covtool.py examples/rtos_demo --platform stm32 --mode function \\
      --rtos freertos --config-dir examples/rtos_demo/stm32
  python3 covtool.py ~/testprojekte/tinyexpr --platform avr --mode statement \\
      --skip smoke.c --skip "example*" --skip benchmark.c --skip repl.c \\
      --no-hooks --extra examples/tinyexpr/board_main.c --max-ms 15000
  python3 covtool.py examples/hooks --platform stm32 --dry-run
"""
import argparse
import fnmatch
import json
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent

PLATFORMS = {
    "stm32": {"port": "/dev/ttyACM0", "baud": 115200,
              "kernel": REPO / "m1-stm32" / "freertos_kernel"},
    "avr": {"port": "/dev/ttyUSB0", "baud": 9600,
            "kernel": REPO / "m5-rtos-avr" / "freertos_kernel"},
}
STEPS = ["instrument", "build", "flash", "report"]


def run(cmd, dry, quiet=False):
    """Führt einen Befehl aus. quiet: Ausgabe nur zeigen, wenn er scheitert."""
    print("$ " + " ".join(shlex.quote(str(c)) for c in cmd))
    if dry:
        return
    cmd = [str(c) for c in cmd]
    if quiet:
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            sys.stdout.write(r.stdout)
            sys.stdout.write(r.stderr)
            sys.exit(f"Fehler: Befehl endete mit Code {r.returncode}")
    else:
        r = subprocess.run(cmd)
        if r.returncode != 0:
            sys.exit(f"Fehler: Befehl endete mit Code {r.returncode}")


def matches(rel, name, patterns):
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(name, p)
               for p in patterns)


CONFIG_NAME = "covtool.json"
PATH_KEYS = {"config_dir", "kernel", "cmsis", "out", "project"}
PATH_LIST_KEYS = {"includes", "extra"}
KEY_ALIASES = {"include": "includes", "define": "defines"}


def load_config(path, ap):
    """Liest eine Projektdatei (JSON) und gibt ein dict fuer set_defaults zurueck.
    Relative Pfade zaehlen ab dem Ordner der Datei."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(f"Fehler: Projektdatei {path} nicht lesbar: {e}")
    if not isinstance(data, dict):
        sys.exit(f"Fehler: {path} muss ein JSON-Objekt sein")
    actions = {a.dest: a for a in ap._actions}
    allowed = set(actions) - {"help", "config"}
    base = path.parent

    def absolute(v):
        q = Path(str(v)).expanduser()
        return str(q if q.is_absolute() else (base / q).resolve())

    cfg = {}
    for key, val in data.items():
        if key.startswith("_"):          # Kommentar
            continue
        dest = KEY_ALIASES.get(key, key).replace("-", "_")
        if dest not in allowed:
            sys.exit(f"Fehler: unbekannter Schluessel '{key}' in {path}")
        if isinstance(actions[dest].default, list):
            if not isinstance(val, list):
                val = [val]
            val = [str(v) for v in val]
            if dest in PATH_LIST_KEYS:
                val = [absolute(v) for v in val]
        elif dest in PATH_KEYS:
            val = absolute(val)
        cfg[dest] = val
    return cfg


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "init":
        from covinit import init_main
        sys.exit(init_main(sys.argv[2:]))
    ap = argparse.ArgumentParser(description="covtool: instrumentieren, bauen, "
                                 "flashen, Report")
    ap.add_argument("project", nargs="?",
                    help="C-Datei oder Projektordner (oder 'project' in der Projektdatei)")
    ap.add_argument("--platform", choices=list(PLATFORMS))
    ap.add_argument("--mode", choices=["function", "statement", "loop"],
                    default="statement")
    ap.add_argument("--rtos", choices=["none", "freertos"], default="none")
    ap.add_argument("--config-dir", help="Ordner mit FreeRTOSConfig.h (bei --rtos)")
    ap.add_argument("--kernel", help="FreeRTOS-Kernel-Ordner (Standard je Plattform)")
    ap.add_argument("--cmsis", help="CMSIS-Ordner für STM32 (Standard: m1-stm32/cmsis)")
    ap.add_argument("--exclude", action="append", default=[], metavar="MUSTER",
                    help="Datei nicht instrumentieren, aber mitbauen")
    ap.add_argument("--skip", action="append", default=[], metavar="MUSTER",
                    help="Datei weder instrumentieren noch bauen")
    ap.add_argument("--extra", action="append", default=[], metavar="DATEI",
                    help="zusätzliche .c-Datei mitbauen (z.B. eigenes main)")
    ap.add_argument("-I", dest="includes", action="append", default=[],
                    metavar="ORDNER", help="zusätzlicher Include-Ordner")
    ap.add_argument("-D", dest="defines", action="append", default=[],
                    metavar="NAME[=WERT]",
                    help="Compiler-Definition, z.B. -D HEATSHRINK_DYNAMIC_ALLOC=0")
    ap.add_argument("--kinds", metavar="ARTEN",
                    help="nur diese Anweisungsarten markieren (Komma getrennt): "
                         "if,switch,for,while,do,return,jump,decl,call,assign,expr")
    ap.add_argument("--loop-macro", action="append", default=[], metavar="NAME",
                    help="Makro, das wie eine Schleife benutzt wird (z.B. cJSON_ArrayForEach)")
    ap.add_argument("--no-active-lines", action="store_true",
                    help="Marker in vom Praeprozessor abgeschaltetem Code (#if) "
                         "trotzdem setzen (Standard: weglassen, per gcc -E)")
    ap.add_argument("--active-lines", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-hooks", action="store_true",
                    help="cov_init()/cov_poll() nicht automatisch einfügen")
    ap.add_argument("--threshold", type=int, help="Schwelle in Prozent (60)")
    ap.add_argument("--quiet-ms", type=int, help="Ruhe-Fenster in ms (60000)")
    ap.add_argument("--max-ms", type=int, default=300000,
                    help="Notausstieg in ms, 0 = aus (Standard 300000)")
    ap.add_argument("--port", help="serieller Port (Standard je Plattform)")
    ap.add_argument("--baud", type=int, help="Baudrate (Standard je Plattform)")
    ap.add_argument("--steps", default=",".join(STEPS),
                    help="Schritte, kommagetrennt (Standard: alle)")
    ap.add_argument("--out", help="Ausgabeordner (Standard: build/<projekt>_<modus>)")
    ap.add_argument("--all", action="store_true",
                    help="im Report auch abgedeckte Marker auflisten")
    ap.add_argument("--verbose", action="store_true",
                    help="Compiler-Ausgabe immer zeigen")
    ap.add_argument("--dry-run", action="store_true",
                    help="Befehle nur anzeigen, nichts ausführen")
    ap.add_argument("--config", metavar="DATEI",
                    help="Projektdatei (JSON). Standard: <projekt>/covtool.json, "
                         "falls vorhanden. Kommandozeile gewinnt, Listen werden ergaenzt")
    known, _ = ap.parse_known_args()
    cfg_file = None
    if known.config:
        cfg_file = Path(known.config).expanduser().resolve()
    elif known.project:
        cand = Path(known.project).expanduser().resolve() / CONFIG_NAME
        if cand.is_file():
            cfg_file = cand
    if cfg_file is not None:
        if not cfg_file.is_file():
            sys.exit(f"Fehler: Projektdatei {cfg_file} gibt es nicht")
        ap.set_defaults(**load_config(cfg_file, ap))
        print(f"Projektdatei: {cfg_file}")
    args = ap.parse_args()
    if args.project is None:
        ap.error("Projekt fehlt (auf der Kommandozeile oder als 'project' in der Projektdatei)")
    if args.platform is None:
        ap.error("--platform fehlt (auf der Kommandozeile oder in der Projektdatei)")

    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    for s in steps:
        if s not in STEPS:
            sys.exit(f"Fehler: unbekannter Schritt '{s}' (erlaubt: {', '.join(STEPS)})")
    if args.rtos == "freertos" and not args.config_dir:
        sys.exit("Fehler: bei --rtos freertos muss --config-dir angegeben werden "
                 "(Ordner mit FreeRTOSConfig.h, configUSE_IDLE_HOOK=1)")

    if args.config_dir:
        cd = Path(args.config_dir).expanduser()
        sub = cd / args.platform
        if not (cd / "FreeRTOSConfig.h").exists() and (sub / "FreeRTOSConfig.h").exists():
            args.config_dir = str(sub)

    plat = PLATFORMS[args.platform]
    project = Path(args.project).expanduser().resolve()
    if not project.exists():
        sys.exit(f"Fehler: {project} gibt es nicht")
    name = project.stem if project.is_file() else project.name
    out = Path(args.out).resolve() if args.out else ROOT / "build" / f"{name}_{args.mode}"
    elf = out.parent / f"{out.name}_{args.platform}.elf"
    port = args.port or plat["port"]
    baud = args.baud or plat["baud"]
    dry = args.dry_run
    rtos = args.rtos == "freertos"

    # Quelldateien: alle .c im Projekt außer --skip, Pfade zeigen in den Ausgabeordner
    if project.is_file():
        base, found = project.parent, [project]
    else:
        base, found = project, sorted(project.rglob("*.c"))
    sources = []
    for f in found:
        rel = f.relative_to(base).as_posix()
        if not matches(rel, f.name, args.skip):
            sources.append(out / rel)

    # 1. Instrumentieren
    if "instrument" in steps:
        cmd = [sys.executable, ROOT / "instrument" / "instrument.py", project,
               "--mode", args.mode, "--out", out, "--force"]
        for p in args.exclude + args.skip:
            cmd += ["--exclude", p]
        for nm in args.loop_macro:
            cmd += ["--loop-macro", nm]
        if args.kinds:
            cmd += ["--kinds", args.kinds]
        if not args.no_active_lines:
            if args.platform == "stm32":
                cc = "arm-none-eabi-gcc"
                flags = ["-mcpu=cortex-m4", "-mthumb", "-DSTM32F411xE"]
                if rtos:
                    flags += ["-mfpu=fpv4-sp-d16", "-mfloat-abi=hard"]
            else:
                cc = "avr-gcc"
                flags = ["-mmcu=atmega2560", "-DF_CPU=16000000UL"]
                if rtos:
                    flags.append("-DCOV_FREERTOS")
            flags += [f"-D{d}" for d in args.defines]
            incl = [base] + [Path(i).expanduser().resolve() for i in args.includes]
            if args.config_dir:
                incl.append(Path(args.config_dir).expanduser().resolve())
            if rtos:
                kern = Path(args.kernel).expanduser().resolve() if args.kernel \
                    else plat["kernel"]
                incl.append(kern / "include")
                incl.append(kern / "portable" if args.platform == "stm32" else kern)
            if args.platform == "stm32":
                cm = Path(args.cmsis).expanduser().resolve() if args.cmsis \
                    else REPO / "m1-stm32" / "cmsis"
                incl.append(cm / "include")
            cmd += ["--cpp", cc]
            cmd += [f"--cpp-arg={x}" for x in flags]
            cmd += [f"--cpp-arg=-I{d}" for d in incl]
        if not args.no_hooks:
            cmd += ["--hooks", "freertos" if rtos else "baremetal"]
        run(cmd, dry)
        if not dry:
            with open(out / "probe_map.csv", encoding="utf-8") as fh:
                n_marker = sum(1 for _ in fh) - 1
            if n_marker <= 0:
                sys.exit(
                    "Fehler: Es gibt keinen einzigen Marker, also nichts zu messen. "
                    "Moegliche Gruende: alle Dateien stehen in skip oder exclude, "
                    "keine Datei ist uebersetzbar (Warnungen oben, fehlende Header "
                    "mit -I angeben), oder alles liegt in vom Praeprozessor "
                    "abgeschalteten Zeilen (Schalter mit -D setzen). "
                    "Es wird nicht gebaut und nicht geflasht.")

    # 2. Bauen
    if "build" in steps:
        defs = [f"-D{d}" for d in args.defines]
        if args.threshold is not None:
            defs.append(f"-DCOV_THRESHOLD_PERCENT={args.threshold}")
        if args.quiet_ms is not None:
            defs.append(f"-DCOV_QUIET_MS={args.quiet_ms}UL")
        if args.max_ms is not None:
            defs.append(f"-DCOV_MAX_MS={args.max_ms}UL")
        kernel = Path(args.kernel).expanduser().resolve() if args.kernel else plat["kernel"]
        incs = [Path(i).expanduser().resolve() for i in args.includes]
        extras = [Path(e).expanduser().resolve() for e in args.extra]
        cov_src = [ROOT / "runtime" / "coverage.c",
                   ROOT / "platform" / args.platform / "cov_platform.c"]
        if rtos:
            cov_src.append(ROOT / "runtime" / "cov_freertos.c")
        config = [Path(args.config_dir).expanduser().resolve()] if rtos else []
        quiet = not args.verbose

        if args.platform == "stm32":
            cm = Path(args.cmsis).expanduser().resolve() if args.cmsis \
                else REPO / "m1-stm32" / "cmsis"
            cmd = ["arm-none-eabi-gcc", "-mcpu=cortex-m4", "-mthumb",
                   "-DSTM32F411xE", "-Os", "-g"]
            if rtos:
                cmd += ["-mfpu=fpv4-sp-d16", "-mfloat-abi=hard"]
            cmd += defs
            for d in config + [out, ROOT / "runtime", cm / "include"] + incs:
                cmd += ["-I", d]
            if rtos:
                cmd += ["-I", kernel / "include", "-I", kernel / "portable"]
            cmd += ["-T", cm / "stm32f411re.ld", "-Wl,--gc-sections",
                    "-nostartfiles", "--specs=nosys.specs", "-o", elf]
            cmd += sources + extras + cov_src
            if rtos:
                cmd += [kernel / k for k in ("tasks.c", "list.c", "queue.c",
                        "timers.c", "heap_1.c", "portable/port.c")]
            startup = "startup_stm32f411xe_rtos.s" if rtos else "startup_stm32f411xe.s"
            cmd += [cm / "system_stm32f4xx.c", cm / startup, "-lm"]
            run(cmd, dry, quiet)
            run(["arm-none-eabi-size", elf], dry)
        else:
            cmd = ["avr-gcc", "-mmcu=atmega2560", "-DF_CPU=16000000UL",
                   "-Os", "-g", "-ffunction-sections", "-fdata-sections",
                   "-Wl,--gc-sections"]
            if rtos:
                cmd.append("-DCOV_FREERTOS")
            cmd += defs
            for d in config + [out, ROOT / "runtime"] + incs:
                cmd += ["-I", d]
            if rtos:
                cmd += ["-I", kernel / "include", "-I", kernel]
            cmd += ["-o", elf]
            cmd += sources + extras + cov_src
            if rtos:
                cmd += [kernel / k for k in ("tasks.c", "list.c", "queue.c",
                        "heap_1.c", "port.c")]
            cmd.append("-lm")
            run(cmd, dry, quiet)
            run(["avr-objcopy", "-O", "ihex", "-R", ".eeprom", elf,
                 elf.with_suffix(".hex")], dry)
            run(["avr-size", elf], dry)

    # 3. Flashen
    if "flash" in steps:
        if args.platform == "stm32":
            run(["openocd", "-f", "interface/stlink.cfg", "-f", "target/stm32f4x.cfg",
                 "-c", f"program {elf} verify reset exit"], dry, quiet=True)
        else:
            run(["avrdude", "-p", "m2560", "-c", "wiring", "-P", port, "-b", "115200",
                 "-D", "-U", f"flash:w:{elf.with_suffix('.hex')}:i"], dry, quiet=True)
        if not dry:
            print("Geflasht.")

    # 4. Report
    if "report" in steps:
        cmd = [sys.executable, ROOT / "host" / "report.py",
               "--map", out / "probe_map.csv", "--port", port, "--baud", baud]
        if args.all:
            cmd.append("--all")
        # Der Host wartet laenger als das Board: max-ms plus 30 s
        warte = args.max_ms // 1000 + 30 if args.max_ms else 3600
        cmd += ["--timeout", str(warte)]
        run(cmd, dry)


if __name__ == "__main__":
    main()
