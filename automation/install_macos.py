"""Install the user-level calendar job for this application on macOS."""
from pathlib import Path
import os
import plistlib
import shutil
import subprocess
import sys

LABEL = "io.github.flu-weekly-pwa"
ROOT = Path(__file__).resolve().parent.parent
LIBRARY = Path.home() / "Library"
APP = LIBRARY / "Application Support" / "FluWeeklyPWA"
CONFIG = LIBRARY / "LaunchAgents" / (LABEL + ".plist")
DOMAIN = "gui/" + str(os.getuid())


def main():
    import pypdfium2  # ensure the selected interpreter can parse the reports
    gh = shutil.which("gh")
    if sys.platform != "darwin" or not gh:
        raise RuntimeError("需要 macOS 及已登录的 GitHub CLI")
    if CONFIG.exists() or APP.exists():
        raise FileExistsError("已存在本应用的定时任务或目录，不覆盖")
    APP.mkdir(mode=0o700, parents=True)
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    for name in ("reports.py", "sync.py", "publish.py"):
        shutil.copyfile(ROOT / name, APP / name)
    job = dict(Label=LABEL, ProgramArguments=[sys.executable, "-u", str(APP / "publish.py")],
               WorkingDirectory=str(APP),
               EnvironmentVariables={"PATH": str(Path(gh).parent) + ":/usr/bin:/bin", "GH_PROMPT_DISABLED": "1"},
               StartCalendarInterval=[dict(Hour=9, Minute=17),
                                      dict(Weekday=4, Hour=20, Minute=23),
                                      dict(Weekday=5, Hour=20, Minute=23)],
               StandardOutPath=str(APP / "sync.log"), StandardErrorPath=str(APP / "sync.log"),
               ProcessType="Background", RunAtLoad=True)
    with CONFIG.open("xb") as out:
        plistlib.dump(job, out)
    subprocess.run(["/usr/bin/plutil", "-lint", CONFIG], check=True)
    subprocess.run(["/bin/launchctl", "bootstrap", DOMAIN, CONFIG], check=True)
    print("定时任务已注册", LABEL, "日志位于", APP / "sync.log")


if __name__ == "__main__":
    main()
