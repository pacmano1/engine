"""Puts the branch's engine into an engine installed by the 4.7.0 installer (test branch only).

Every top-level entry of the branch's staged server/setup replaces the installed one, as an upgrade replaces the
program files. Entries only the installer makes (its bundled Java, install4j's runtime, native launchers,
uninstaller) stay. The installed launchers and their .vmoptions stay too, so the service runs as installed.
appdata is removed, so the branch's engine starts on a new database. The test engine gets no password rules and
the initial admin password admin.

Usage: overlay.py <engine home> <staged server/setup>
       overlay.py <engine home> --settings-only   (only the test settings, for the 4.7.0 control)
"""
import pathlib
import re
import shutil
import sys

KEEP_INSTALLED = {"oieserver", "oieserver.vmoptions", "oieservice.vmoptions"}

home = pathlib.Path(sys.argv[1])
settings_only = sys.argv[2] == "--settings-only"
staged = None if settings_only else pathlib.Path(sys.argv[2])
print("installed:", sorted(p.name for p in home.iterdir()), flush=True)
for entry in [] if settings_only else sorted(staged.iterdir()):
    if entry.name in KEEP_INSTALLED:
        continue
    target = home / entry.name
    if target.is_dir():
        shutil.rmtree(target)
    elif target.exists():
        target.unlink()
    if entry.is_dir():
        shutil.copytree(entry, target, symlinks=True)
    else:
        shutil.copy2(entry, target)
if not settings_only and (home / "appdata").exists():
    shutil.rmtree(home / "appdata")
print("after overlay:", sorted(p.name for p in home.iterdir()), flush=True)
print("Derby jars left:", sorted(str(p.relative_to(home)) for p in home.rglob("derby*.jar")), flush=True)

for name in [] if settings_only else sorted(KEEP_INSTALLED):
    installed, branch = home / name, staged / name
    if installed.is_file() and branch.is_file():
        same = installed.read_bytes().replace(b"\r\n", b"\n") == branch.read_bytes().replace(b"\r\n", b"\n")
        print(f"{name}: installed copy kept, {'same as' if same else 'DIFFERS from'} the branch's (line endings aside)", flush=True)

properties = home / "conf" / "mirth.properties"
text = properties.read_text(encoding="utf-8")
text = re.sub(r"(?m)^(password\.[a-z]+)\s*=.*$", r"\1 = 0", text)
text = re.sub(r"(?m)^server\.initialadminpassword\s*=.*$", "server.initialadminpassword = admin", text)
properties.write_text(text, encoding="utf-8")
print("\n".join(l for l in text.splitlines() if re.match(r"^(database|database\.url|server\.initialadminpassword|password\.minlength)\s*=", l)), flush=True)
