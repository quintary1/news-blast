#!/usr/bin/env python3
"""Rebuild the digest site, commit it, and push to GitHub (Pages serves /docs).

Usage:
    python3 publish.py                # build + commit + push
    python3 publish.py --no-push      # build + commit only (local check)
    python3 publish.py --setup        # first run: create the repo, enable Pages, push

Config lives in config.json next to this file:
    {"repo": "OWNER/NAME", "branch": "main",
     "base_url": "https://OWNER.github.io/NAME"}

Auth: GITHUB_TOKEN in the environment (fine-grained PAT with Contents: read/write,
plus "Administration: read/write" if you use --setup to create the repo and turn on
Pages). The token is passed to git via an ephemeral credential helper, never written
into .git/config or a remote URL, so `git remote -v` stays token-free.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.json"
API = "https://api.github.com"


def die(msg: str) -> "None":
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(1)


def load_config() -> dict:
    if not CONFIG.exists():
        die(f"missing {CONFIG} — expected {{\"repo\": \"owner/name\", \"base_url\": \"https://owner.github.io/name\"}}")
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    for key in ("repo", "base_url"):
        if not cfg.get(key):
            die(f"config.json is missing '{key}'")
    cfg.setdefault("branch", "main")
    return cfg


def token() -> str | None:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if tok:
        return tok.strip()
    try:  # fall back to the gh CLI's stored credential
        out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    env_file = Path(os.path.expanduser("~/.hermes/.env"))
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(("GITHUB_TOKEN=", "GH_TOKEN=")) and "=" in line:
                return line.split("=", 1)[1].strip().strip('"').strip("'") or None
    return None


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(("git", *args), cwd=ROOT, capture_output=True, text=True, check=False) \
        if not check else subprocess.run(("git", *args), cwd=ROOT, capture_output=True, text=True)


def api(method: str, path: str, tok: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "hermes-news-blast",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = resp.read().decode() or "{}"
            return resp.status, json.loads(body)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode() or "{}"
        try:
            return exc.code, json.loads(body)
        except json.JSONDecodeError:
            return exc.code, {"message": body[:300]}


def setup(cfg: dict, tok: str) -> None:
    repo = cfg["repo"]
    owner, name = repo.split("/", 1)
    status, me = api("GET", "/user", tok)
    if status != 200:
        die(f"token rejected while checking identity: {status} {me.get('message')}")
    login = me.get("login")
    if login.lower() != owner.lower():
        print(f"note: repo owner is '{owner}' but token belongs to '{login}' — "
              f"sending to /repos/{repo} (org repos work the same way)")

    status, body = api("GET", f"/repos/{repo}", tok)
    if status == 404:
        status, body = api("POST", "/user/repos", tok, {
            "name": name, "private": False, "auto_init": False,
            "description": "Daily local-news digest site (Red Deer & area)",
        })
        if status not in (200, 201):
            die(f"could not create repo {repo}: {status} {body.get('message')}")
        print(f"created repo {repo}")
    elif status == 200:
        print(f"repo exists: {body.get('html_url')}")
    else:
        die(f"could not read repo {repo}: {status} {body.get('message')}")

    status, body = api("PUT", f"/repos/{repo}/pages", tok, {
        "source": {"branch": cfg["branch"], "path": "/docs"},
        "build_type": "legacy",
    })
    if status in (200, 201):
        print(f"pages enabled from {cfg['branch']}:/docs")
    elif status == 409:
        print("pages already configured")
    else:
        print(f"warning: enabling Pages returned {status}: {body.get('message')}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-push", action="store_true", help="build + commit, skip push")
    ap.add_argument("--setup", action="store_true", help="create the repo and enable Pages first")
    ap.add_argument("--message", default=None, help="commit message override")
    args = ap.parse_args()

    cfg = load_config()
    tok = token()

    # 1. rebuild
    build = subprocess.run(
        [sys.executable, str(ROOT / "generate.py"), "--base-url", cfg["base_url"]],
        cwd=ROOT, capture_output=True, text=True)
    if build.returncode != 0:
        die(f"generate.py failed:\n{build.stderr or build.stdout}")
    print(build.stdout.strip())

    # 2. git bookkeeping
    if not (ROOT / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=ROOT, check=True)
        subprocess.run(["git", "checkout", "-q", "-b", cfg["branch"]], cwd=ROOT, check=True)
    for key, val in (("user.name", "hermes-news-blast"), ("user.email", "hermes@localhost")):
        if not subprocess.run(["git", "config", key], cwd=ROOT, capture_output=True, text=True).stdout.strip():
            subprocess.run(["git", "config", key, val], cwd=ROOT)

    (ROOT / ".gitignore").write_text(".work/\n__pycache__/\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=ROOT, check=True)
    staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
    if staged.returncode == 0:
        print("nothing changed; site already up to date")
        if args.no_push or not tok:
            return
    else:
        msg = args.message or f"digest: {time.strftime('%Y-%m-%d')}"
        subprocess.run(["git", "commit", "-q", "-m", msg], cwd=ROOT, check=True)
        print(f"committed: {msg}")

    if args.no_push:
        print("skipping push (--no-push)")
        return
    if not tok:
        die("no GITHUB_TOKEN found in the environment or ~/.hermes/.env — cannot push")

    remote = f"https://github.com/{cfg['repo']}.git"
    askpass = ROOT / ".work" / "askpass.sh"
    askpass.parent.mkdir(exist_ok=True)
    askpass.write_text('#!/bin/sh\ncase "$1" in *Username*) echo x-access-token;; *) '
                       'echo "$GITHUB_TOKEN";; esac\n', encoding="utf-8")
    askpass.chmod(0o700)
    env = {**os.environ, "GITHUB_TOKEN": tok, "GIT_ASKPASS": str(askpass), "GIT_TERMINAL_PROMPT": "0"}
    push = subprocess.run(
        ["git", "-c", f"credential.helper=", "push", remote, f"HEAD:{cfg['branch']}"],
        cwd=ROOT, capture_output=True, text=True, env=env)
    if push.returncode != 0:
        die(f"git push failed:\n{(push.stderr or push.stdout)[:1200]}")
    print(f"pushed to {cfg['repo']} ({cfg['branch']})")
    if args.setup:
        setup(cfg, tok)  # after the first push: a repo with no commits 404s on Pages creation
    print(f"site: {cfg['base_url']}")


if __name__ == "__main__":
    main()
