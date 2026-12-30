"""Check official reports and publish JSON only, while Pages uses gh-pages."""
import base64
from datetime import datetime
import json
from pathlib import Path
import subprocess
import tempfile
import time

from sync import CHINA, check, save, update

REPO = "rosazhangxu-maker/flu-weekly-pwa"
FILES = {"main": "web/weeks.json", "gh-pages": "weeks.json"}


def github(resource, payload=None):
    command = ["gh", "api", "--hostname", "github.com", "repos/" + REPO + "/" + resource]
    if payload is not None:
        command += ["--method", "PUT", "--input", "-"]
    for attempt in range(3):
        try:
            result = subprocess.run(command, input=json.dumps(payload) if payload else None,
                                    text=True, check=True, stdout=subprocess.PIPE, timeout=90)
            return json.loads(result.stdout)
        except (subprocess.SubprocessError, json.JSONDecodeError):
            if payload is not None or attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def snapshot(branch):
    response = github("contents/" + FILES[branch] + "?ref=" + branch)
    rows = json.loads(base64.b64decode(response["content"]))
    check(rows)
    return rows, response["sha"]


def publish(branch, rows, prior, sha):
    check(rows)
    if rows == prior:
        return
    # The default and publishing branches may differ after an interrupted release.
    # Never drop or change a previously verified report.
    new = {r["end"]: r for r in rows}
    for old in prior:
        if old["end"] not in new or (old["proof"] != "archive" and old != new[old["end"]]):
            raise ValueError("已发布历史有差异，停止写入")
    with tempfile.TemporaryDirectory() as directory:
        data = Path(directory) / "weeks.json"
        save(rows, data)
        payload = dict(branch=branch, sha=sha, content=base64.b64encode(data.read_bytes()).decode(),
                       message="同步流感监测周报至 " + rows[-1]["end"],
                       committer={"name": REPO.split("/")[0],
                                  "email": REPO.split("/")[0] + "@users.noreply.github.com"})
    payload["author"] = payload["committer"]
    result = github("contents/" + FILES[branch], payload)
    print(branch, result["commit"]["sha"])


def main():
    print(datetime.now(CHINA).isoformat(), "开始核对已发布数据", flush=True)
    pages = github("pages")
    if pages.get("build_type") == "workflow":
        print("已切换为云端发布，跳过本地更新")
        return
    if (pages.get("source") or {}).get("branch") != "gh-pages":
        raise ValueError("发布分支有变，停止同步")
    rows, sha = snapshot("main")
    live, live_sha = snapshot("gh-pages")
    if live[-1]["end"] > rows[-1]["end"]:
        raise ValueError("线上数据较新，请检查来源")
    updated = update(rows, verify_latest=True)
    publish("main", updated, rows, sha)
    publish("gh-pages", updated, live, live_sha)
    print(datetime.now(CHINA).isoformat(), len(updated), "期，已同步至", updated[-1]["end"])


if __name__ == "__main__":
    main()
