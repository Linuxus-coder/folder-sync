#!/usr/bin/env python3
"""Vergleicht zwei Ordner (inkl. Unterordner) und gleicht sie auf Wunsch an.

Laeuft direkt in Spyder (F5) mit den Einstellungen im KONFIGURATION-Block unten,
oder klassisch per Kommandozeile, z.B.:
    python folder_sync.py /pfad/quelle /pfad/ziel            # nur Vergleich (Trockenlauf)
    python folder_sync.py quelle ziel --apply                # Unterschiede angleichen
    python folder_sync.py quelle ziel --apply --delete       # Ziel exakt an Quelle anpassen (Spiegel)
    python folder_sync.py quelle ziel --hash                 # Vergleich per SHA-256 statt Groesse+Zeit
"""

import argparse
import filecmp
import hashlib
import os
import shutil
import sys
from pathlib import Path

# =========================================================================
# KONFIGURATION für Spyder (F5) — hier deine Pfade eintragen:
# =========================================================================
QUELLE = r"C:\Users\DeinName\Quellordner"   # Referenz-Ordner (bleibt unverändert)
ZIEL = r"D:\Backup\Zielordner"              # wird an QUELLE angeglichen

APPLY = False   # True = Änderungen wirklich durchführen (False = nur Vorschau)
DELETE = False  # True = Dateien/Ordner, die nur im ZIEL existieren, löschen (Spiegel-Modus)
HASH = False    # True = Inhalt per SHA-256 vergleichen statt über Größe + Änderungszeit
IGNORE = []     # z.B. ["*.pyc", ".git", "Thumbs.db"]


def iter_files(root: Path, ignore):
    files = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not ignore(d)]
        for name in filenames:
            if ignore(name):
                continue
            p = Path(dirpath) / name
            files[p.relative_to(root).as_posix()] = p
    return files


def make_ignore(patterns):
    if not patterns:
        return lambda name: False
    import fnmatch
    pats = list(patterns)
    return lambda name: any(fnmatch.fnmatch(name, p) for p in pats)


def files_differ(a: Path, b: Path, use_hash: bool) -> bool:
    if a.stat().st_size != b.stat().st_size:
        return True
    if use_hash:
        return sha256(a) != sha256(b)
    cmp = filecmp.cmp(a, b, shallow=False)
    if cmp:
        return False
    same_mtime = abs(a.stat().st_mtime - b.stat().st_mtime) < 2
    return not (same_mtime and filecmp.cmp(a, b, shallow=True))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if len(sys.argv) > 1:
        parser = argparse.ArgumentParser(
            description="Zwei Ordner inkl. Unterordner vergleichen und bei Bedarf angleichen."
        )
        parser.add_argument("quelle", type=Path, help="Quellordner (Referenz)")
        parser.add_argument("ziel", type=Path, help="Zielordner (wird angeglichen)")
        parser.add_argument("--apply", action="store_true",
                            help="Aenderungen wirklich durchfuehren (ohne dieses Flag: nur Vorschau)")
        parser.add_argument("--delete", action="store_true",
                            help="Dateien/Ordner, die nur im Ziel existieren, loeschen (Spiegel-Modus)")
        parser.add_argument("--hash", action="store_true",
                            help="Inhalte per SHA-256 vergleichen statt ueber Groesse und Aenderungszeit")
        parser.add_argument("--ignore", nargs="*", default=[],
                            help="Muster zum Ausblenden, z.B. --ignore '*.pyc' '.git'")
        args = parser.parse_args()
        src, dst = args.quelle, args.ziel
        apply_changes, delete_extra, use_hash = args.apply, args.delete, args.hash
        ignore_patterns = args.ignore
    else:
        src, dst = Path(QUELLE), Path(ZIEL)
        apply_changes, delete_extra, use_hash = APPLY, DELETE, HASH
        ignore_patterns = list(IGNORE)
        print("Keine Argumente uebergeben — verwende die KONFIGURATION am Dateianfang.\n")
    if not src.is_dir():
        print(f"Fehler: Quellordner nicht gefunden: {src}")
        return
    if apply_changes and not dst.is_dir():
        print(f"Zielordner fehlt und wird angelegt: {dst}")
        dst.mkdir(parents=True)
    elif not dst.is_dir():
        print(f"Fehler: Zielordner nicht gefunden: {dst}")
        return

    ignore = make_ignore(ignore_patterns)
    src_files = iter_files(src, ignore)
    dst_files = iter_files(dst, ignore)

    to_copy, changed, ok = [], [], []
    for rel, sp in sorted(src_files.items()):
        dp = dst_files.get(rel)
        if dp is None:
            to_copy.append(rel)
        elif files_differ(sp, dp, use_hash):
            changed.append(rel)
        else:
            ok.append(rel)

    only_dst = sorted(set(dst_files) - set(src_files))
    src_dirs = {rel.rsplit("/", 1)[0] for rel in src_files if "/" in rel}
    extra_dirs = sorted(
        d.relative_to(dst).as_posix()
        for d in dst.rglob("*")
        if d.is_dir() and d.relative_to(dst).as_posix() not in src_dirs
    )

    print(f"Vergleiche: {src}  ->  {dst}")
    print(f"  identische Dateien : {len(ok)}")
    print(f"  neue in Quelle     : {len(to_copy)}")
    print(f"  geaenderte         : {len(changed)}")
    print(f"  nur im Ziel        : {len(only_dst)}{' (wird geloescht)' if apply_changes and delete_extra else ''}")
    for rel in to_copy:
        print(f"  [neu]      {rel}")
    for rel in changed:
        print(f"  [geaendert]{rel}")
    for rel in only_dst:
        print(f"  [nur Ziel] {rel}")
    for rel in extra_dirs:
        print(f"  [nur Ziel] {rel}/")

    if not apply_changes:
        print("\nTrockenlauf: es wurde nichts geaendert. Fuer echtes Angleichen APPLY = True setzen (bzw. --apply).")
        return

    for rel in to_copy + changed:
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, target)
        print(f"  kopiert: {rel}")
    if delete_extra:
        for rel in only_dst:
            (dst / rel).unlink()
            print(f"  geloescht: {rel}")
        for rel in reversed(extra_dirs):
            d = dst / rel
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                print(f"  geloescht: {rel}/")
    print("\nFertig.")


if __name__ == "__main__":
    main()
