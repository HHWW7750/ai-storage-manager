# AI 存储管家 · ai-storage-manager

一个面向 Windows 的中文 Codex Skill。查看 AI 工具占用了哪个盘、哪些缓存可以迁移，以及迁移后如何恢复。脚本在本机运行，无联网、常驻进程或定时任务。扫描结果可能包含本机用户名和路径，分享前请脱敏。

## 安装

在 Codex 中输入

> 请用 skill-installer 安装 https://github.com/HHWW7750/ai-storage-manager/tree/main/skills/ai-storage-manager

也可把 [skills/ai-storage-manager](skills/ai-storage-manager) 目录复制到 `$CODEX_HOME/skills/`（默认 `%USERPROFILE%\.codex\skills\`）。运行环境为 Windows、CPython 3.12+、Windows PowerShell 5.1 和 Robocopy，使用普通用户账户即可。建议使用独立安装的 Python。测试环境为 CPython 3.13，联接依赖 CPython 的 Windows 内部接口。

## 试一试

> 用 $ai-storage-manager 扫描 C 盘，列出最大的 AI 目录和可迁移的缓存，先别改动。

> 预演把 Grok Bot 的 Code Cache 移到 D 盘，说明要关闭哪些程序，以及怎么撤销。

| 范围 | 支持程度 |
| --- | --- |
| ChatGPT、Codex、Grok Bot、豆包、Kimi、QClaw、Claude、WorkBuddy | 检查已知目录，按实际存在的缓存 ID 预演迁移 |
| OpenClaw、Gemini、Cursor、Trae、Ollama、Hugging Face 等 | 检查常见目录并给出建议 |
| 账号、聊天、Agent 记忆、工作区、应用安装包和整份配置 | 不提供整目录自动搬迁 |
| 清理 | 评估占用并指导应用内清理，仅提供本工具迁移备份的删除命令 |

## 在终端只读试用

从仓库根目录运行。所有写操作均需要完整的 `--apply` 参数。

```powershell
python -B -X utf8 skills/ai-storage-manager/scripts/storage.py scan
python -B -X utf8 skills/ai-storage-manager/scripts/storage.py move grok-code --drive D:
```

迁移使用本地固定 NTFS 卷，目标形如 `D:\AI-Storage\grok-code`。先关闭使用该目录的程序，确保目标父目录可信且磁盘长期在线。工具复制并比对相对路径、文件大小及主数据流 SHA-256，保留原目录备份，再建立目录联接。重启应用验证读写后单独处理备份，**保留备份期间原盘空间尚未释放**。回滚会复制目标的最新内容，保留目标副本。

不同版本的应用可能改变路径、重建目录或拒绝联接。进程名检查无法识别全部后台写入者。新目录权限仅授予当前用户。不要用于多用户共享、服务账号、敏感数据或不可信目录。工具不会验证备用数据流或完整权限。发生中断请保留源、目标和备份，勿覆盖重试。详见 [操作与恢复说明](skills/ai-storage-manager/SKILL.md)。

## 测试

在本机 NTFS 工作目录运行 `python -B test_storage.py -v`。测试使用临时样本，覆盖实际联接、内容校验、回滚、占用检查及失败保护。测试未对真实应用进行跨盘操作。
