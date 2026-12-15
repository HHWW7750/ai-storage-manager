---
name: ai-storage-manager
description: 检查 Windows 上 ChatGPT、Codex、Grok Bot、豆包、Kimi、Claude、WorkBuddy、OpenClaw、QClaw 等 AI 应用和 Agent 的磁盘占用。用于 C 盘清理建议、缓存迁移到 D/E 盘、联接验证、回滚、释放已验证备份和定期复查。仅处理本机存储，排除云端聊天删除、账号搬家和跨电脑迁移。
---

# AI 存储管家

用用户的语言汇报，默认中文。依据当前机器上的实际结果排序。不要读取聊天内容、密钥或账号配置，不把扫描结果上传到仓库。

## 先只读诊断

在本 Skill 目录使用 Windows CPython 3.12+。脚本只需要标准库、Windows PowerShell 5.1 和 Robocopy。以下命令也可以用脚本的绝对路径执行。

```powershell
python -B -X utf8 scripts/storage.py scan
```

- 展示各盘可用空间、最大的几个用户目录、可预演的缓存 ID 及预计收益。按实际盘符分组。除以 2 的 30 次方换算 GiB。
- `roots` 是已知路径统计，`cache_subset` 和 `backups` 分别展示缓存与保留的备份，各组有重叠，不能相加。逻辑字节数不等于可释放空间。报告跳过的重解析点和访问错误，不能把缺失目录解释为零占用。
- 如怀疑商店版程序占用，另用 `Get-AppxPackage *OpenAI*` 查询安装位置并核对真实卷。系统托管包只能通过系统支持的方式处理。不要手动迁移 WindowsApps、WpSystem、Packages、虚拟磁盘或整份用户配置。
- 对于清理请求，区分应用内可清理的下载、日志、临时数据与需要保留的数据。优先使用应用自带的存储设置。保护聊天记录、登录态、插件、模型、工作区及 Agent 记忆。扫描到的更新包、模型和运行环境不可直接判定为垃圾。
- 只做检查或定期复查时到此为止。定时任务需用户要求，任务仅扫描。不要擅自创建后台任务或开启自动清理。

## 按目录迁移

只选择 `cache_subset` 中实际存在的 ID。下例将 Grok Bot 缓存迁到 D 盘。按用户选择替换 ID 和盘符。默认目标为目标盘根目录下的 `AI-Storage\<id>`。

```powershell
python -B -X utf8 scripts/storage.py move grok-cache --drive D:
```

先说明源、目标、大小、备份路径、应用退出要求和联接兼容风险。必须有覆盖本次操作及具体路径的用户授权才能为写操作追加 `--apply`。迁移授权不包含释放备份。不要强制结束进程。脚本只识别部分进程名，另检查相关后台服务、子进程与正在使用的运行环境。若当前 Codex 会话依赖该目录，留给应用退出后的独立终端执行。不要绕开进程检查。

确认目标父目录受用户控制，其他普通用户不能替换它，且目标盘会持续在线。仅支持本地固定 NTFS 盘，使用另一盘符。若应用有官方迁移入口，优先用它。无法确认数据用途或兼容性时保留原状。

```powershell
python -B -X utf8 scripts/storage.py move grok-cache --drive D: --apply
python -B -X utf8 scripts/storage.py verify grok-cache --drive D:
```

脚本逐文件校验主数据流 SHA-256，保留源目录为同级 `.ai-storage-original` 备份。新目录仅授予当前账户访问权限，不适合共享数据或由其他账号运行的服务。校验不覆盖备用数据流、完整 ACL 或应用行为。验证联接后检查应用启动、读写和新文件的落盘位置。**保留源备份时，原盘空间尚未释放。**

## 释放备份或回滚

以下命令默认仅预演。执行前关闭应用，确认具体动作的授权，再给选中的一条追加 `--apply`。

```powershell
python -B -X utf8 scripts/storage.py release grok-cache --drive D:
python -B -X utf8 scripts/storage.py rollback grok-cache --drive D:
```

- `release` 永久删除指定源备份和对应的本地迁移记录。先核对上次迁移结果，确保应用已验证且用户明确要求释放。脚本检查原始摘要和目录标识。若预演显示 `cache_changed=true`，解释新旧差异并默认保留。仅在确认目标是正常更新的非空缓存，且用户明确同意舍弃旧版时才可同时使用 `--apply --accept-cache-changes`。原始备份有变或迁移记录缺失时停止。
- `rollback` 把目标的当前内容复制回源盘并恢复普通目录。保留目标和仍存在的历史备份，避免丢失迁移后的新增文件。检查可用空间。
- 失败时停止重复写入。只读核对原路径、目标、备份和 `.ai-storage-restore` 临时目录。若断电造成原路径缺失，先核对每份数据及最新写入，再决定恢复哪份。严禁递归删除联接、覆盖现有目标、接管系统目录权限或直接删除残留副本。
- 最后复测磁盘空间，汇报实际变化、仍保留的位置、跳过项和未完成的应用验证。
