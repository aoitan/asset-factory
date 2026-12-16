#!/usr/bin/env python
"""staging の工場を、GitHub の staging ブランチに合わせる。5分ごとにタスクから呼ばれる。 使い方は ADMIN.ja.md

取り込むのは、次をすべて満たす版だけ。満たさなければ記録だけ残し、今の版で動き続ける。
1. 今の版から、まっすぐ先に進んだ版である（歴史の書き換えを取らない）
2. staging 宛てのプルリクエストをマージしてできた版である（GitHub に問い合わせる）
3. 部品・起動方法・この仕組み自体（GUARDED）を変えていない。変えた版は人が --accept で入れる
4. 自動テストが通る（通らなければ元の版に戻す）
作業中の依頼があれば、取り込まずに次の回を待つ。
"""
import argparse, json, pathlib, re, subprocess, sys, time, urllib.request as ur
ROOT = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(ROOT))
BRANCH = "staging"
GUARDED = {"requirements.txt", "requirements.lock.txt", "install.ps1", "deploy.py", ".gitignore"}
LOG, STATE = ROOT / "work/deploy.log", ROOT / "work/deploy.json"


def git(*a, check=True): return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, timeout=300, check=check).stdout.strip()


def log(msg):
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a", encoding="utf8") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def merged_by_pr(sha):
    """この版を作ったマージ済みのプルリクエスト（staging 宛て）があれば、その番号"""
    m = re.search(r"github\.com[/:]([^/]+/[^/.]+)", git("remote", "get-url", "origin")); repo = m.group(1)
    q = ur.Request(f"https://api.github.com/repos/{repo}/commits/{sha}/pulls", headers={"Accept": "application/vnd.github+json", "User-Agent": "asset-factory-deploy"})
    with ur.urlopen(q, timeout=30) as r: prs = json.load(r)
    return next((p["number"] for p in prs if p.get("merged_at") and p["base"]["ref"] == BRANCH and p.get("merge_commit_sha") == sha), None)


def busy():
    from factory import core
    return bool(core.pending()) or core._alive(ROOT / "work/worker.lock", "_worker") is not None


def restart(task, port, sha):
    subprocess.run(["powershell", "-NoProfile", "-Command", f"Stop-ScheduledTask {task}; Start-Sleep 2; Start-ScheduledTask {task}"], timeout=120, check=True)
    for _ in range(60):
        try:
            with ur.urlopen(f"http://127.0.0.1:{port}/v1/health", timeout=3) as r:
                if json.load(r).get("commit") == sha: return True
        except OSError: pass
        time.sleep(2)
    return False


def main():
    a = argparse.ArgumentParser(); a.add_argument("--accept", action="store_true", help="人が確かめた後で、3（GUARDED の変更）とプルリクエストの確認を飛ばして入れる"); a.add_argument("--task", default="AssetFactoryStaging"); x = a.parse_args()
    from factory.config import PORT
    st = json.loads(STATE.read_text(encoding="utf8")) if STATE.exists() else {}
    git("fetch", "--quiet", "origin", BRANCH)
    head, new = git("rev-parse", "HEAD"), git("rev-parse", f"origin/{BRANCH}")
    if head == new: return

    def refuse(why):
        if st.get("refused") != new: log(f"refused {new[:10]}: {why}")
        st.update(refused=new, why=why); STATE.write_text(json.dumps(st), encoding="utf8")
        if x.accept: print("refused:", why)

    if git("status", "--porcelain", "--untracked-files=no"): return refuse("this folder has local changes")
    if subprocess.run(["git", "merge-base", "--is-ancestor", head, new], cwd=ROOT).returncode: return refuse("not a fast-forward of the running version")
    if not x.accept:
        try: pr = merged_by_pr(new)
        except OSError as e: return log(f"GitHub not reachable, try later: {e}")
        if not pr: return refuse("not the result of a merged pull request into staging")
        touched = set(git("diff", "--name-only", head, new).splitlines()) & GUARDED
        if touched: return refuse(f"changes {', '.join(sorted(touched))}; a person must check it and run deploy.py --accept")
    else: pr = None
    if busy(): return   # 作業中。次の回に
    git("checkout", "--quiet", "--detach", new)
    t = subprocess.run([sys.executable, "-m", "unittest", "tests.test_core", "tests.test_service"], cwd=ROOT, capture_output=True, text=True, timeout=900)
    if t.returncode:
        git("checkout", "--quiet", "--detach", head); return refuse("unit tests failed: " + (t.stderr or t.stdout)[-300:].replace("\n", " "))
    ok = restart(x.task, PORT, new)
    st.pop("refused", None); st.update(deployed=new, pr=pr, at=time.time()); STATE.write_text(json.dumps(st), encoding="utf8")
    log(f"deployed {new[:10]} (pull request {pr or 'accepted by hand'})" + ("" if ok else "; WARNING: the server did not answer with the new version"))
    if x.accept: print("deployed", new[:10])


if __name__ == "__main__": main()
