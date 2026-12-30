# ANNA Local Runner

在你的 Windows 电脑上后台运行的小程序：轮询 GitHub 上带 `anna-task` 标签的 Issue，
自动调用本地 Codex（ChatGPT 订阅）执行，完成后提交分支并创建 PR，等待 ANNA 验收。

## 工作方式

1. ANNA 在白名单仓库建 Issue 并打 `anna-task` 标签（派工）
2. Runner 领取任务，评论告知，标签换为 `anna-running`
3. Runner 克隆仓库到独立目录、建分支 `codex/issue-<编号>-<slug>`
4. 调用 `codex exec --sandbox workspace-write` 执行（Codex 只改代码，不提交）
5. Runner 跑本地测试、提交、推送、创建 PR 并在 Issue 评论 PR 链接
6. 失败时评论报错、打 `anna-failed` 标签，工作目录保留待排查

## 安装

前置：Python 3.10+（含 Windows 启动器 `py`）、Git、GitHub CLI（已 `gh auth login`）、Codex（已登录订阅）。

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1            # 基础安装
powershell -ExecutionPolicy Bypass -File .\install.ps1 -InstallTask  # + 登录自启
```

安装到 `%USERPROFILE%\anna-runner`，配置在该目录 `config.json`。

## 运行与停机

- 启动：双击 `start-runner.bat`，或 `py -u runner.py`
- 只跑一轮：`py -u runner.py --once`
- 只看队列：`py -u runner.py --dry-run`
- 停机：在安装目录新建名为 `STOP` 的空文件，或关掉窗口
- 日志：安装目录 `runner.log`

## 安全边界

- 只处理 `config.json` 白名单仓库、带 `anna-task` 标签的 Issue
- Codex 沙盒固定 `workspace-write`，不使用 `danger-full-access`
- 禁止直推 main，所有交付走 PR，合并需人工批准
- 每个任务独立克隆目录，状态记录在 `state.json`，不会重复执行
