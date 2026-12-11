"""Actualiza los precios, regenera la web y la publica en GitHub Pages (rama gh-pages).
Lo ejecuta una tarea programada de Windows. Registro en publicar.log."""
import datetime as dt
import os
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).parent
LOG = RAIZ / "publicar.log"


def run(cmd, cwd=RAIZ):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log(f"$ {' '.join(cmd)} -> {r.returncode}\n{r.stdout}{r.stderr}".strip())
    if r.returncode:
        raise RuntimeError(cmd)
    return r.stdout


def log(msg):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"[{dt.datetime.now():%Y-%m-%d %H:%M}] {msg}\n")


def main():
    env = os.environ.copy()
    env.setdefault("SITE_URL", "https://enjalamu7.github.io/cuantogasta")
    r = subprocess.run([sys.executable, "generar.py"], cwd=RAIZ, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log(f"generar.py -> {r.returncode}\n{r.stdout[-500:]}{r.stderr[-1500:]}")
    if r.returncode:
        return
    run(["git", "add", "data/historico"])
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=RAIZ).returncode:
        run(["git", "commit", "-m", f"Precios {dt.date.today()}"])
    run(["git", "push", "-q", "origin", "main"])
    remoto = run(["git", "remote", "get-url", "origin"]).strip()
    dist = RAIZ / "dist"
    shutil.rmtree(dist / ".git", ignore_errors=True)
    run(["git", "init", "-q", "-b", "gh-pages"], cwd=dist)
    run(["git", "-c", "user.name=cuantogasta-bot", "-c", "user.email=enjalamu7@users.noreply.github.com", "add", "-A"], cwd=dist)
    run(["git", "-c", "user.name=cuantogasta-bot", "-c", "user.email=enjalamu7@users.noreply.github.com", "commit", "-q", "-m", f"Web {dt.datetime.now():%Y-%m-%d %H:%M}"], cwd=dist)
    run(["git", "push", "-q", "-f", remoto, "gh-pages"], cwd=dist)
    log("Publicado OK")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"ERROR: {e}")
        raise
