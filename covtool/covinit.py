#!/usr/bin/env python3
"""
covtool init: bereitet ein Projekt (GitHub-URL oder lokaler Ordner) vor.

  python3 covtool.py init https://github.com/MaJerle/lwrb.git
  python3 covtool.py init ~/testprojekte/lwrb --name lwrb

Schritte:
  1. Projekt klonen (bei URL) nach ~/testprojekte/<name>
  2. .c-Dateien einteilen: Bibliothek, Tests/Beispiele, Dateien mit eigenem main
  3. Include-Ordner suchen
  4. jede Bibliotheksdatei mit -fsyntax-only fuer STM32 und AVR pruefen
  5. einen Test mit eigenem main suchen, der ohne Zusatzbibliothek uebersetzbar ist
  6. Rezepte schreiben:
       projects/<name>.json         eigene Tests als Treiber (falls einer passt),
                                    sonst die Vorlage
       projects/<name>_manual.json  leere Treiber-Vorlage zum Ausfuellen
       examples/<name>/driver.c     Vorlage, examples/<name>/test_driver.c Rahmen
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

SKIP_DIRS = {"test", "tests", "testing", "unittest", "unittests", "example",
             "examples", "demo", "demos", "sample", "samples", "bench",
             "benchmark", "benchmarks", "fuzz", "fuzzing", "doc", "docs",
             "tools", "scripts", "contrib", "build", "cmake"}
TEST_FILE = re.compile(r"^(test|tests)[_.]|_tests?\.c$", re.I)
MAIN_RE = re.compile(r"\bmain\s*\(")
MAIN_NOARGS_RE = re.compile(r"\bmain\s*\(\s*(void)?\s*\)")
TARGETS = {
    "stm32": ("arm-none-eabi-gcc", ["-mcpu=cortex-m4", "-mthumb", "-DSTM32F411xE"]),
    "avr": ("avr-gcc", ["-mmcu=atmega2560", "-DF_CPU=16000000UL"]),
}
PROTO = re.compile(r"^\s*(?:extern\s+)?[A-Za-z_][\w\s\*]*?\b[A-Za-z_]\w*\s*\([^;{}]*\)\s*;\s*$")
NOT_PROTO = re.compile(r"^(return|if|while|for|switch|else|case|do|typedef)\b")
INC_RE = re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', re.M)

UART_BLOCK = r'''#ifdef __AVR__
static int uart_put(char c, FILE *f)
{
    (void)f;
    cov_platform_putc(c);
    return 0;
}
static FILE uartout = FDEV_SETUP_STREAM(uart_put, NULL, _FDEV_SETUP_WRITE);
#else
int _write(int fd, char *buf, int len)
{
    int i;
    (void)fd;
    for (i = 0; i < len; i++) {
        cov_platform_putc(buf[i]);
    }
    return len;
}
#endif
'''

STDOUT_SETUP = r'''#ifdef __AVR__
    stdout = &uartout;
    stderr = &uartout;
#else
    setvbuf(stdout, NULL, _IONBF, 0);
#endif
'''

DRIVER = r'''/* Treiber fuer @NAME@ (Vorlage von "covtool init").
   Rufe hier die Funktionen des Projekts auf und pruefe die Ergebnisse.
   Je mehr Pfade der Treiber durchlaeuft, desto hoeher die Abdeckung. */
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "coverage.h"
/* TODO: Header des Projekts einbinden, zum Beispiel #include "xyz.h" */

/* Funktionen aus den Headern (automatisch gelesen, unvollstaendig):
@PROTOS@
 */

static int checks = 0;
static int fails = 0;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL line %d\n", __LINE__); } } while (0)

static void run_tests(void)
{
    /* TODO: zum Beispiel CHECK(meine_funktion(1, 2) == 3); */
}

@UART@
int main(void)
{
    cov_platform_init();
    cov_init();
@STDOUT@    run_tests();
    printf("@NAME@: checks=%d fails=%d\n", checks, fails);
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}
'''

TEST_DRIVER = r'''/* Rahmen fuer die eigenen Tests von @NAME@ (von "covtool init" erzeugt).
   Das main der Tests wird mit -D main=@IDENT@_test_main umbenannt,
   hier holen wir main fuer den Rahmen zurueck. */
#undef main
#include <stdio.h>
#include <stdint.h>
#include "coverage.h"

int @IDENT@_test_main(@PARAMS@);

/* Tests, die sich mit exit() beenden (zum Beispiel nach einem fehlgeschlagenen
   CHECK), sollen trotzdem einen Bericht liefern. Diese exit() ersetzt die der
   Bibliothek: Sie meldet den Code und wartet auf das Ende der Messung. */
#include <stdlib.h>
void exit(int code)
{
    printf("# exit(%d)\r\n", code);
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}

@UART@
int main(void)
{
@ARGV@    cov_platform_init();
    cov_init();
@STDOUT@    @IDENT@_test_main(@CALLARGS@);
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}
'''


def name_from(src):
    n = src.rstrip("/").split("/")[-1]
    return n[:-4] if n.endswith(".git") else n


def get_project(src, name, dest):
    p = Path(src).expanduser()
    if p.exists():
        return p.resolve()
    if "://" not in src and not src.startswith("git@"):
        sys.exit(f"Fehler: {src} ist weder ein Ordner noch eine URL")
    target = Path(dest).expanduser() / name
    if target.exists():
        print(f"Ordner {target} gibt es schon, wird benutzt (kein neuer Download)")
        return target.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"Klone {src} nach {target}")
    r = subprocess.run(["git", "clone", "--depth", "1", src, str(target)])
    if r.returncode != 0:
        sys.exit("Fehler: git clone ist fehlgeschlagen")
    return target.resolve()


def classify(root):
    libs, tests, mains, test_mains, skip_dirs = [], [], [], [], set()
    for f in sorted(root.rglob("*.c")):
        rel = f.relative_to(root)
        parts = rel.parts[:-1]
        if ".git" in parts:
            continue
        try:
            text = f.read_text(errors="replace")
        except OSError:
            text = ""
        has_main = bool(MAIN_RE.search(text))
        bad = [i for i, d in enumerate(parts) if d.lower() in SKIP_DIRS]
        if bad or TEST_FILE.search(f.name):
            if bad:
                skip_dirs.add("/".join(parts[:bad[0] + 1]))
            tests.append(rel.as_posix())
            if has_main:
                test_mains.append(rel.as_posix())
            continue
        if has_main:
            mains.append(rel.as_posix())
            continue
        libs.append(rel.as_posix())
    return libs, tests, mains, test_mains, sorted(skip_dirs)


def header_dirs(root, skip_dirs):
    """Include-Ordner: alle Ordner mit Headern, dazu die Ordner, die aus
    #include-Zeilen wie "lwrb/lwrb.h" folgen (Pfad vor lwrb/lwrb.h)."""
    def skipped(rel):
        return ".git" in rel.parts or any(
            rel.as_posix().startswith(d + "/") for d in skip_dirs)

    headers = [h for h in root.rglob("*.h") if not skipped(h.relative_to(root))]
    dirs = {h.parent for h in headers}
    wanted = set()
    sources = [f for f in root.rglob("*.c") if not skipped(f.relative_to(root))]
    for f in sources + headers:
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        for m in INC_RE.finditer(text):
            w = m.group(1)
            if "/" in w and not w.startswith("."):
                wanted.add(w)
    for w in wanted:
        for h in headers:
            hs = h.as_posix()
            if hs.endswith("/" + w):
                dirs.add(Path(hs[:-len(w) - 1]))
    return sorted(dirs)


REPO = ROOT.parent

RTOS_DRIVER = r"""/* @NAME@: Treiber-Vorlage fuer FreeRTOS, von 'covtool init' erzeugt.
 * Die Tasks des Projekts unten anlegen und seine Funktionen aufrufen.
 * Funktionen des Projekts (Hilfe):
@PROTOS@
 */
#include <stdint.h>
#include "FreeRTOS.h"
#include "task.h"
#include "coverage.h"

/* 32 Bit rechnen, sonst laeuft die Umrechnung bei 16 Bit Ticks (AVR) ueber */
#define MS_TO_TICKS(ms) ((TickType_t)(((uint32_t)(ms) * configTICK_RATE_HZ) / 1000UL))

static void vTestTask(void *pvParameters)
{
    (void)pvParameters;
    /* TODO: hier die Funktionen des Projekts aufrufen */
    for (;;) {
        vTaskDelay(MS_TO_TICKS(1000));
    }
}

int main(void)
{
    cov_platform_init();
    cov_init();
    xTaskCreate(vTestTask, "test", configMINIMAL_STACK_SIZE * 2, NULL,
                tskIDLE_PRIORITY + 1, NULL);
    vTaskStartScheduler();
    for (;;) { }
}
"""
RTOS_KERNEL = {"stm32": REPO / "m1-stm32" / "freertos_kernel",
               "avr": REPO / "m5-rtos-avr" / "freertos_kernel"}
FREERTOS_INC = re.compile(r'#\s*include\s*[<"]FreeRTOS\.h[>"]')


def uses_freertos(root):
    """True, wenn eine Quelldatei FreeRTOS.h einbindet."""
    for f in list(root.rglob("*.c")) + list(root.rglob("*.h")):
        if ".git" in f.parts:
            continue
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        if FREERTOS_INC.search(text):
            return True
    return False


def rtos_incs(plat):
    """Include-Ordner unseres Kernels und unserer Config, wie in covtool.py."""
    k = RTOS_KERNEL[plat]
    cfg = ROOT / "examples" / "freertos_minimal" / plat
    if plat == "stm32":
        return [k / "include", k / "portable", cfg]
    return [k / "include", k, cfg]


def syntax_check(root, files, incs, plats=None, rtos=False):
    result = {}
    for plat, (cc, flags) in TARGETS.items():
        if plats and plat not in plats:
            continue
        bad = {}
        all_incs = list(incs) + (rtos_incs(plat) if rtos else [])
        for rel in files:
            cmd = [cc] + flags + [f"-I{d}" for d in all_incs] + ["-fsyntax-only", str(root / rel)]
            try:
                r = subprocess.run(cmd, capture_output=True, text=True,
                                   errors="replace", timeout=90)
            except (OSError, subprocess.SubprocessError) as e:
                bad[rel] = str(e)
                continue
            if r.returncode != 0:
                errs = [ln for ln in r.stderr.splitlines() if "error" in ln]
                bad[rel] = errs[0] if errs else r.stderr.strip()[:200]
        result[plat] = bad
    return result


def pick_test_driver(root, test_mains, hdirs, rtos=False):
    """Waehlt einen Test mit main, der samt den Dateien seines Ordners fuer den
    STM32 uebersetzbar ist. Gibt (Ergebnis oder None, abgelehnte Kandidaten) zurueck."""
    def pref(m):
        return (0 if re.search(r"(^|/)tests?(/|$)", m.lower()) else 1, len(m))

    rejected = []
    for m in sorted(test_mains, key=pref):
        d = Path(m).parent
        if str(d) == ".":
            files = [m]
        else:
            all_c = sorted(f.relative_to(root).as_posix() for f in (root / d).rglob("*.c"))
            andere = [f for f in all_c if f != m
                      and MAIN_RE.search((root / f).read_text(errors="replace"))]
            files = [f for f in all_c if f not in andere]
        incs = list(hdirs) + [root / d]
        bad = syntax_check(root, files, incs, plats=["stm32"], rtos=rtos)["stm32"]
        if bad:
            first = next(iter(bad.items()))
            rejected.append((m, f"{first[0]}: {first[1][:120]}"))
            continue
        text = (root / m).read_text(errors="replace")
        return ({"main": m, "dir": d.as_posix(), "files": files,
                 "noargs": bool(MAIN_NOARGS_RE.search(text))}, rejected)
    return None, rejected


def prototypes(hdirs, limit=40):
    out = []
    for d in hdirs:
        for h in sorted(d.glob("*.h")):
            text = h.read_text(errors="replace")
            text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
            text = re.sub(r"//[^\n]*", "", text)
            for line in text.splitlines():
                s = " ".join(line.split())
                if not s or s.startswith("#") or NOT_PROTO.match(s):
                    continue
                if PROTO.match(line):
                    out.append(s.replace("*/", "* /"))
    return out[:limit]


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def init_main(argv):
    ap = argparse.ArgumentParser(
        prog="covtool.py init",
        description="Projekt von GitHub oder lokal fuer covtool vorbereiten")
    ap.add_argument("source", help="GitHub-URL oder lokaler Ordner")
    ap.add_argument("--name", help="Projektname (Standard: aus der URL)")
    ap.add_argument("--dest", default="~/testprojekte",
                    help="Ordner fuer den Klon (Standard: ~/testprojekte)")
    ap.add_argument("--test", help="Test mit main waehlen (Pfad im Projekt)")
    ap.add_argument("--force", action="store_true",
                    help="vorhandene Rezepte und Treiber ueberschreiben")
    a = ap.parse_args(argv)

    name = re.sub(r"[^A-Za-z0-9_.-]", "_", a.name or name_from(a.source))
    ident = re.sub(r"[^A-Za-z0-9_]", "_", name)
    recipe_path = ROOT / "projects" / f"{name}.json"
    manual_path = ROOT / "projects" / f"{name}_manual.json"
    driver_path = ROOT / "examples" / name / "driver.c"
    tdriver_path = ROOT / "examples" / name / "test_driver.c"
    if any(p.exists() for p in (recipe_path, manual_path, driver_path)) and not a.force:
        sys.exit(f"Fehler: Rezept oder Treiber fuer {name} gibt es schon "
                 f"(--force zum Ueberschreiben)")

    root = get_project(a.source, name, a.dest)
    libs, tests, mains, test_mains, skip_dirs = classify(root)
    hdirs = header_dirs(root, skip_dirs)
    rtos = uses_freertos(root)
    kernel_files, own_config = [], []
    if rtos:
        kdirs = {Path(f).parent for f in libs
                 if Path(f).name == "tasks.c" and (root / Path(f).parent / "list.c").exists()}
        kernel_files = [f for f in libs
                        if Path(f).parent in kdirs or "portable" in Path(f).parts]
        libs = [f for f in libs if f not in kernel_files]
        hdirs = [d for d in hdirs if not (d / "FreeRTOS.h").exists()
                 and "portable" not in d.relative_to(root).parts]
        own_config = [str(d) for d in hdirs if (d / "FreeRTOSConfig.h").exists()]
    print("Pruefe Dateien mit dem Compiler (-fsyntax-only) ...")
    check = syntax_check(root, libs, hdirs, rtos=rtos)
    both_bad = sorted(set(check["stm32"]) & set(check["avr"]))
    tm = [a.test] if a.test else test_mains
    chosen, rejected = pick_test_driver(root, tm, hdirs, rtos=rtos)

    def braucht_rtos(files):
        for f in files:
            try:
                t = (root / f).read_text(errors="replace")
            except OSError:
                continue
            if FREERTOS_INC.search(t):
                return True
        return False
    rtos_needed = rtos and braucht_rtos(
        [f for f in libs if f not in both_bad] + (chosen["files"] if chosen else []))

    base_notes = []
    if rtos:
        base_notes.append(
            f"FreeRTOS erkannt: {len(kernel_files)} Kernel-Dateien des Projekts werden "
            "uebersprungen, es gilt unser Kernel. Die FreeRTOSConfig.h des Projekts wird "
            "nicht benutzt, es gilt unsere (examples/freertos_minimal/<Board>). "
            + ("Die gewaehlten Dateien brauchen FreeRTOS: Rezept mit rtos."
               if rtos_needed else
               "Die gewaehlten Dateien brauchen FreeRTOS nicht: Rezept ohne rtos."))
        if own_config:
            base_notes.append(
                "Das Projekt hat eine eigene FreeRTOSConfig.h in " + ", ".join(own_config)
                + ". Der Ordner steht in include und kann unsere Config ueberdecken. "
                  "Bei Fehlern aus include entfernen.")
    if both_bad:
        base_notes.append("Auf beiden Boards nicht uebersetzbar und deshalb in skip: "
                          + ", ".join(both_bad))

    # Rezept mit Treiber-Vorlage (zum Ausfuellen)
    skip_manual = [f"{d}/*" for d in skip_dirs]
    skip_manual += [t for t in tests if not any(t.startswith(d + "/") for d in skip_dirs)]
    skip_manual += mains + both_bad + kernel_files
    manual = {
        "_comment": f"{name}: von 'covtool init' erzeugt (Treiber-Vorlage). Pruefen und anpassen.",
        "_quelle": a.source,
        "_hinweise": base_notes + [
            f"Der Treiber muss die Funktionen des Projekts aufrufen (examples/{name}/driver.c ausfuellen)."],
        "project": str(root),
        "skip": skip_manual,
        "include": [str(d) for d in hdirs],
        "extra": [f"../examples/{name}/driver.c"],
        "threshold": 0, "quiet_ms": 3000, "max_ms": 100000,
    }
    if rtos_needed:
        manual["rtos"] = "freertos"
        manual["config_dir"] = "../examples/freertos_minimal"
    protos = prototypes(hdirs)
    body = "\n".join(" *   " + p for p in protos) if protos else " *   (keine gefunden)"
    driver_path.parent.mkdir(parents=True, exist_ok=True)
    driver_path.write_text(
        (RTOS_DRIVER if rtos_needed else DRIVER).replace("@NAME@", name).replace("@PROTOS@", body)
              .replace("@UART@", UART_BLOCK).replace("@STDOUT@", STDOUT_SETUP),
        encoding="utf-8")

    if chosen:
        tfiles = set(chosen["files"])
        tdir = chosen["dir"]
        other_dirs = [d for d in skip_dirs if not (tdir == d or tdir.startswith(d + "/"))]
        skip_t = [f"{d}/*" for d in other_dirs]
        skip_t += [t for t in tests if t not in tfiles
                   and not any(t.startswith(d + "/") for d in other_dirs)]
        skip_t += mains + both_bad
        notes = base_notes + [
            f"Eigene Tests als Treiber: {chosen['main']} (Ordner {tdir}, "
            f"{len(tfiles)} Dateien, werden gebaut aber nicht instrumentiert)."]
        andere_tests = [t for t in test_mains if t != chosen["main"]]
        if andere_tests:
            notes.append("Weitere Tests mit eigener main, nicht gewaehlt (jeder ist ein "
                         "eigenes Programm, Auswahl mit init --test): " + ", ".join(andere_tests))
        tests_recipe = {
            "_comment": f"{name}: von 'covtool init' erzeugt (eigene Tests als Treiber).",
            "_quelle": a.source,
            "_hinweise": notes,
            "project": str(root),
            "exclude": sorted(tfiles),
            "skip": skip_t,
            "include": [str(d) for d in hdirs] + [str(root / tdir)],
            "extra": [f"../examples/{name}/test_driver.c"],
            "define": [f"main={ident}_test_main"],
            "threshold": 0, "quiet_ms": 3000, "max_ms": 100000,
        }
        if rtos_needed:
            tests_recipe["rtos"] = "freertos"
            tests_recipe["config_dir"] = "../examples/freertos_minimal"
        write_json(recipe_path, tests_recipe)
        write_json(manual_path, manual)
        tdriver_path.write_text(
            TEST_DRIVER.replace("@NAME@", name).replace("@IDENT@", ident)
                       .replace("@PARAMS@", "void" if chosen["noargs"] else "int argc, char **argv")
                       .replace("@CALLARGS@", "" if chosen["noargs"] else "1, argv")
                       .replace("@ARGV@", "" if chosen["noargs"] else '    char *argv[2] = { "test", 0 };\n')
                       .replace("@UART@", UART_BLOCK).replace("@STDOUT@", STDOUT_SETUP),
            encoding="utf-8")
    else:
        write_json(recipe_path, manual)

    print(f"\nProjekt: {name}  ({root})")
    print(f"  .c-Dateien: {len(libs)} Bibliothek, {len(tests)} Tests/Beispiele, "
          f"{len(mains)} mit eigenem main")
    for m in mains:
        print(f"    main in: {m}")
    for m in test_mains:
        print(f"    Test mit main: {m}")
    print(f"  Include-Ordner: {len(hdirs)}")
    if rtos:
        print(f"  FreeRTOS erkannt: {len(kernel_files)} Kernel-Dateien des Projekts uebersprungen")
    for plat in TARGETS:
        bad = check[plat]
        print(f"  Pruefung {plat}: {len(libs) - len(bad)}/{len(libs)} Dateien uebersetzbar")
        for rel, msg in bad.items():
            print(f"    {rel}: {msg[:150]}")
    for m, why in rejected:
        print(f"  Test {m} nicht als Treiber geeignet: {why}")
    if chosen:
        print(f"  Eigene Tests als Treiber: {chosen['main']} "
              f"(Ordner {chosen['dir']}, {len(chosen['files'])} Dateien)")
        print(f"\nRezept (eigene Tests):  {recipe_path}")
        print(f"Rezept (Vorlage):       {manual_path}  ({len(protos)} Funktionen als Hilfe in {driver_path})")
    else:
        print("  Kein Test mit main gefunden, der ohne Zusatzbibliothek uebersetzbar ist.")
        print(f"\nRezept (Vorlage): {recipe_path}  ({len(protos)} Funktionen als Hilfe in {driver_path})")
        print("Treiber ausfuellen, dann starten.")
    print("\nStarten:")
    print(f"  python3 covtool.py --config projects/{recipe_path.name} --platform stm32")
    return 0
