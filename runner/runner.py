#!/usr/bin/env python3
"""ANNA Local Runner MVP.

轮询 GitHub 上带指定标签的 Issue，自动调用本地 Codex 执行，
然后提交分支并创建 PR。设计原则：
- 只处理 config.json 白名单仓库 + 指定标签的任务
- Codex 只改代码，不提交、不推送；提交与 PR 由 Runner 负责
- 沙盒固定 workspace-write，禁止 danger-full-access
- 每个任务独立克隆目录，互不污染
- 在运行目录放一个 STOP 文件即可一键停机
"""
import argparse
import json
import logging
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
STATE_PATH = HERE / "state.json"
STOP_PATH = HERE / "STOP"
LOG_PATH = HERE / "runner.log"

log = logging.getLogger("anna-runner")


def setup_logging():
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    log.setLevel(logging.INFO)
    for handler in (logging.StreamHandler(sys.stdout),
                    logging.FileHandler(LOG_PATH, encoding="utf-8")):
        handler.setFormatter(fmt)
        log.addHandler(handler)


def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def run(cmd, cwd=None, timeout=None, check=True):
    """运行命令，返回 CompletedProcess。Windows 下 .cmd/.bat 自动经 cmd /c。"""
    exe = shutil.which(cmd[0]) or cmd[0]
    argv = [exe] + list(cmd[1:])
    if sys.platform == "win32" and exe.lower().endswith((".cmd", ".bat")):
        argv = ["cmd", "/c"] + argv
    log.info("$ %s", " ".join(str(a) for a in argv))
    proc = subprocess.run(argv, cwd=cwd, timeout=timeout,
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if cmd[0] == sys.executable and proc.returncode == 0 and proc.stderr.strip():
        log.info("%s", proc.stderr.strip()[-4000:])
    if proc.stdout.strip():
        log.info(proc.stdout.strip()[-4000:])
    if proc.returncode != 0:
        log.error("命令失败 (%s): %s", proc.returncode,
                  (proc.stderr or "").strip()[-4000:])
        if check:
            raise RuntimeError(f"command failed: {argv[0]} rc={proc.returncode}")
    return proc


def gh_json(args):
    proc = run(["gh"] + args)
    return json.loads(proc.stdout or "null")


def slugify(text, limit=30):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:limit].strip("-") or "task"


class Runner:
    def __init__(self, config):
        self.cfg = config
        self.label = config.get("label", "anna-task")
        self.poll_seconds = int(config.get("poll_seconds", 60))
        self.codex_timeout = int(config.get("codex_timeout_seconds", 1800))
        self.work_root = Path(
            config.get("work_root") or (HERE / "work")).expanduser()
        self.state = load_json(STATE_PATH, {"done": [], "failed": []})

    # ---------- GitHub 侧 ----------
    def ensure_labels(self, repo):
        for name, color, desc in [
                (self.label, "1d76db", "ANNA 派工：Local Runner 自动执行"),
                ("anna-running", "fbca04", "Local Runner 执行中"),
                ("anna-failed", "d73a4a", "Local Runner 执行失败，待人工处理")]:
            run(["gh", "label", "create", name, "--repo", repo,
                 "--color", color, "--description", desc, "--force"],
                check=False)

    def list_tasks(self, repo):
        return gh_json(["issue", "list", "--repo", repo, "--label", self.label,
                        "--state", "open", "--limit", "20",
                        "--json", "number,title,body,url"]) or []

    def comment(self, repo, number, body):
        run(["gh", "issue", "comment", str(number), "--repo", repo,
             "--body", body], check=False)

    def set_labels(self, repo, number, add=(), remove=()):
        args = ["gh", "issue", "edit", str(number), "--repo", repo]
        for name in add:
            args += ["--add-label", name]
        for name in remove:
            args += ["--remove-label", name]
        run(args, check=False)

    # ---------- 单任务执行 ----------
    def process(self, repo_cfg, issue):
        repo = repo_cfg["repo"]
        number, title = issue["number"], issue["title"]
        key = f"{repo}#{number}"
        branch = f"codex/issue-{number}-{slugify(title)}"
        task_dir = self.work_root / f"{repo.replace('/', '__')}__issue{number}"
        summary_path = self.work_root / f"summary-{repo.replace('/', '__')}-{number}.txt"
        log.info("开始任务 %s %s", key, title)
        self.set_labels(repo, number, add=["anna-running"], remove=[self.label])
        self.comment(repo, number,
                     "🤖 ANNA Local Runner 已领取此任务，正在本地调用 Codex 执行。")
        try:
            if task_dir.exists():
                shutil.rmtree(task_dir)
            task_dir.parent.mkdir(parents=True, exist_ok=True)
            run(["gh", "repo", "clone", repo, str(task_dir), "--",
                 "--depth", "50"])
            run(["git", "checkout", "-b", branch], cwd=task_dir)
            if not run(["git", "config", "--default", "", "--get", "user.email"],
                       cwd=task_dir, check=False).stdout.strip():
                account = gh_json(["api", "user", "--jq", "{id,login}"])
                login = account["login"]
                email = f"{account['id']}+{login}@users.noreply.github.com"
                run(["git", "config", "--local", "user.name", login], cwd=task_dir)
                run(["git", "config", "--local", "user.email", email], cwd=task_dir)
            with (task_dir / ".git/info/exclude").open("a", encoding="utf-8") as f:
                f.write("\n__pycache__/\n*.pyc\n")

            prompt = self.build_prompt(issue)
            # approval_policy=never：无人值守时不等人点审批；
            # 沙盒仍为 workspace-write，写权限只限任务目录。
            run(["codex", "exec", "--sandbox", "workspace-write",
                 "-c", 'approval_policy="never"', "--trust",
                 "-C", str(task_dir), "-o", str(summary_path), prompt],
                 cwd=task_dir, timeout=self.codex_timeout)

            status = run(["git", "status", "--porcelain"], cwd=task_dir).stdout
            if not status.strip():
                raise RuntimeError("Codex 执行后没有任何文件改动")

            test_result = self.run_tests(repo_cfg, task_dir)

            run(["git", "add", "-A"], cwd=task_dir)
            run(["git", "commit", "-m", f"任务 #{number}：{title}"], cwd=task_dir)
            run(["git", "push", "-u", "origin", branch], cwd=task_dir)

            summary = (summary_path.read_text(encoding="utf-8").strip()
                       if summary_path.exists() else "（Codex 未返回总结）")
            pr_body = (f"Closes #{number}\n\n## Codex 总结\n{summary}\n\n"
                       f"## 本地测试\n{test_result}\n\n"
                       "由 ANNA Local Runner 自动交付，等待 ANNA 验收。")
            pr = run(["gh", "pr", "create", "--repo", repo,
                      "--head", branch, "--title", f"任务 #{number}：{title}",
                      "--body", pr_body])
            pr_url = pr.stdout.strip().splitlines()[-1]
            self.comment(repo, number, f"✅ 已交付 PR：{pr_url}\n等待 ANNA 验收。")
            self.set_labels(repo, number, remove=["anna-running"])
            self.state["done"].append(key)
            log.info("任务完成 %s -> %s", key, pr_url)
        except Exception as exc:  # noqa: BLE001 - 失败要汇报到 Issue
            log.exception("任务失败 %s", key)
            self.comment(repo, number,
                         f"❌ Local Runner 执行失败：{exc}\n"
                         f"工作目录保留在 `{task_dir}`，日志见 runner.log。")
            self.set_labels(repo, number, add=["anna-failed"],
                            remove=["anna-running"])
            self.state["failed"].append(key)
        finally:
            save_json(STATE_PATH, self.state)

    def build_prompt(self, issue):
        return (
            "你正在执行 ANNA 派发的任务。先阅读仓库根目录的 AGENTS.md 并严格遵守。\n\n"
            "本机为 Windows，使用 py 启动 Python 3，python3 不可用时用 py 运行同一测试并注明。\n"
            f"# 任务：{issue['title']}\n\n{issue.get('body') or ''}\n\n"
            "要求：\n"
            "1. 只完成任务范围内的改动，不做无关修改。\n"
            "2. 如任务写明测试命令，运行并确保通过；新功能带测试。\n"
            "3. 不要 git commit、不要 push、不要创建 PR，这些由 Runner 负责。\n"
            "4. 完成后用中文简要总结：改了什么、如何验证。"
        )

    def run_tests(self, repo_cfg, task_dir):
        cmd = repo_cfg.get("test_command")
        if cmd:
            proc = run(cmd if isinstance(cmd, list) else cmd.split(),
                       cwd=task_dir, timeout=900, check=False)
            if proc.returncode != 0:
                raise RuntimeError(f"本地测试失败: {cmd}")
            return f"`{cmd}` 通过"
        if list(task_dir.glob("test_*.py")):
            proc = run([sys.executable, "-m", "unittest", "discover", "-v"],
                       cwd=task_dir, timeout=900, check=False)
            if proc.returncode != 0:
                raise RuntimeError("本地 unittest 失败")
            return f"`{Path(sys.executable).name} -m unittest discover -v` 通过\n\n```\n{proc.stderr.strip()[-2000:]}\n```"
        return "未配置本地测试，依赖 CI"

    # ---------- 主循环 ----------
    def poll_once(self, dry_run=False):
        handled = 0
        for repo_cfg in self.cfg["repos"]:
            repo = repo_cfg["repo"]
            if not dry_run and not getattr(self, "_labels_ready", False):
                self.ensure_labels(repo)
            for issue in self.list_tasks(repo):
                key = f"{repo}#{issue['number']}"
                if key in self.state["done"] or key in self.state["failed"]:
                    continue
                if dry_run:
                    log.info("[dry-run] 会处理 %s %s", key, issue["title"])
                    handled += 1
                    continue
                self.process(repo_cfg, issue)
                handled += 1
        if not dry_run:
            self._labels_ready = True
        return handled

    def serve(self):
        log.info("Local Runner 启动，轮询间隔 %ss，白名单仓库 %s",
                 self.poll_seconds, [r["repo"] for r in self.cfg["repos"]])
        while not STOP_PATH.exists():
            try:
                self.poll_once()
            except Exception:  # noqa: BLE001 - 单轮失败不退出
                log.exception("轮询出错，稍后重试")
            for _ in range(self.poll_seconds):
                if STOP_PATH.exists():
                    break
                time.sleep(1)
        log.info("检测到 STOP 文件，Runner 退出")


def main():
    parser = argparse.ArgumentParser(description="ANNA Local Runner")
    parser.add_argument("--once", action="store_true", help="只轮询一轮后退出")
    parser.add_argument("--dry-run", action="store_true",
                        help="只列出待处理任务，不执行")
    args = parser.parse_args()
    setup_logging()
    if not CONFIG_PATH.exists():
        log.error("缺少 config.json，请复制 config.example.json 并修改")
        return 2
    runner = Runner(load_json(CONFIG_PATH, {}))
    if args.once or args.dry_run:
        n = runner.poll_once(dry_run=args.dry_run)
        log.info("本轮处理 %s 个任务", n)
        return 0
    runner.serve()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
