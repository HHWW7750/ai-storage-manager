"""Windows AI storage inventory and reversible migration. CPython 3.12+."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

HOME = Path.home()
LOCAL = Path(os.environ["LOCALAPPDATA"])
ROAM = Path(os.environ["APPDATA"])
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"
SHELL = SYSTEM / "WindowsPowerShell/v1.0/powershell.exe"
REPARSE = stat.FILE_ATTRIBUTE_REPARSE_POINT

# Only named caches may be moved. Never accept arbitrary paths from model output.
CACHE = {
    "codex-runtime": (HOME / ".cache/codex-runtimes", "ChatGPT,Codex,codex-code-mode-host"),
    "grok-cache": (ROAM / "Grok Bot/Cache", "Grok Bot,GrokBot,Grok"),
    "grok-code": (ROAM / "Grok Bot/Code Cache", "Grok Bot,GrokBot,Grok"),
    "doubao-cache": (LOCAL / "Doubao/User Data/Default/Cache", "Doubao"),
    "doubao-code": (LOCAL / "Doubao/User Data/Default/Code Cache", "Doubao"),
    "kimi-cache": (ROAM / "kimi-desktop/Cache", "kimi-desktop,Kimi"),
    "qclaw-cache": (ROAM / "QClaw/Cache", "QClaw"),
    "claude-cache": (ROAM / "Claude/Cache", "Claude"),
    "workbuddy-cache": (ROAM / "WorkBuddy/Cache", "WorkBuddy"),
    "chatgpt-cache": (ROAM / "ChatGPT/Cache", "ChatGPT,Codex"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def powershell(code, **extra):
    result = subprocess.run([str(SHELL), "-NoProfile", "-NonInteractive", "-Command",
                             "$ErrorActionPreference='Stop'; " + code],
                            env={**os.environ, **extra}, capture_output=True, timeout=60)
    require(result.returncode == 0, "Windows 检查或权限设置失败，已停止")
    return result.stdout.decode("ascii").strip()


def inventory():
    for base, names in [
        (HOME, ".codex|.cache/codex-runtimes|.grokbot|.openclaw|.qclaw|.claude|.gemini|.workbuddy|.cursor|.trae-cn|.sheetagent|.ollama|.cache/huggingface"),
        (ROAM, "ChatGPT|Grok Bot|Claude|QClaw|WorkBuddy|kimi-desktop|Cursor|Code|Trae CN"),
        (LOCAL, "OpenAI/Codex|Doubao/User Data|kimi-desktop-updater|Programs/kimi-desktop|@genieworkbuddy-desktop-updater|@guanjia-openclawelectron-updater|uv/cache|npm-cache|pip/cache"),
    ]:
        for name in names.split("|"):
            yield base / name
    for pattern in ("OpenAI.*", "*ChatGPT*", "*Grok*"):
        yield from (LOCAL / "Packages").glob(pattern)


def linked(path):
    return bool(path.lstat().st_file_attributes & REPARSE)


def check_path(path):
    require(path.is_absolute() and re.fullmatch("[a-zA-Z]:", path.drive)
            and ".." not in path.parts, "需要本机盘符的绝对路径")
    for part in [*reversed(path.parents), path]:
        try:
            require(not linked(part), f"路径已重定向或含重解析点 {part}")
        except FileNotFoundError:
            break


def size(path, seen):
    total = skipped = errors = 0
    stack = ["\\\\?\\" + str(path)]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for e in entries:
                    try:
                        info = e.stat(follow_symlinks=False)
                        if info.st_file_attributes & REPARSE:
                            skipped += 1
                        elif e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        else:
                            f = os.stat(e.path, follow_symlinks=False)
                            if f.st_nlink == 1:
                                total += f.st_size
                                continue
                            key = (f.st_dev, f.st_ino)
                            if key not in seen:
                                seen.add(key)
                                total += f.st_size
                    except OSError:
                        errors += 1
        except OSError:
            errors += 1
    return dict(bytes=total, skipped_links=skipped, errors=errors)


def scan():
    roots, candidates, backups = [], [], []
    for group, rows in [(dict.fromkeys(inventory()), roots),
                        ({v[0]: k for k, v in CACHE.items()}, candidates),
                        ({v[0].with_name(v[0].name + ".ai-storage-original"): k
                          for k, v in CACHE.items()}, backups)]:
        seen = set()
        for path, key in group.items():
            row = dict(path=str(path), id=key)
            try:
                check_path(path)
                if not path.is_dir():
                    continue
                row.update(size(path, seen))
            except (OSError, ValueError) as exc:
                row["skipped"] = str(exc)
            rows.append(row)
        rows.sort(key=lambda x: -x.get("bytes", 0))
    drives = {d: shutil.disk_usage(d).free for d in os.listdrives()
              if ctypes.windll.kernel32.GetDriveTypeW(d) == 3}
    return dict(free_bytes=drives, roots=roots, cache_subset=candidates, backups=backups)


def snapshot(root):
    """Hash relative paths, empty directories, lengths and all primary data streams."""
    check_path(root)
    require(root.is_dir(), f"找不到真实目录 {root}")
    root = Path("\\\\?\\" + str(root))
    digest = hashlib.sha256()
    stack = [root]
    count = total = 0
    while stack:
        folder = stack.pop()
        for file in sorted(folder.iterdir(), key=lambda p: p.name):
            info = file.lstat()
            require(not info.st_file_attributes & (REPARSE | stat.FILE_ATTRIBUTE_ENCRYPTED
                    | stat.FILE_ATTRIBUTE_OFFLINE | stat.FILE_ATTRIBUTE_SPARSE_FILE),
                    f"不支持链接、加密、离线或稀疏文件 {file}")
            is_dir = stat.S_ISDIR(info.st_mode)
            digest.update(json.dumps([str(file.relative_to(root)), is_dir,
                                      0 if is_dir else info.st_size]).encode())
            if is_dir:
                stack.append(file)
            else:
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                        f"不支持硬链接或特殊文件 {file}")
                with file.open("rb") as stream:
                    digest.update(hashlib.file_digest(stream, "sha256").digest())
                count += 1
                total += info.st_size
    return dict(files=count, bytes=total, sha256=digest.hexdigest())


def idle(names):
    running = powershell("if (Get-Process -Name ($env:ASM_NAMES.Split(',')) "
                         "-ErrorAction SilentlyContinue) { 'busy' }", ASM_NAMES=names)
    require(not running, f"请先退出应用和相关后台进程 {names}")


def volume(root):
    kernel = ctypes.windll.kernel32
    fs = ctypes.create_unicode_buffer(64)
    require(kernel.GetDriveTypeW(root) == 3 and
            kernel.GetVolumeInformationW(root, None, 0, None, None, None, fs, len(fs))
            and fs.value == "NTFS", "仅支持本机固定 NTFS 卷")


def absent(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise ValueError(f"路径已存在，拒绝覆盖 {path}")


def copy_checked(src, dst, expected):
    check_path(dst)
    absent(dst)
    dst.mkdir(parents=True)
    # Restrict the new directory before copying any data.
    powershell(r"""
    $acl = New-Object System.Security.AccessControl.DirectorySecurity
    $acl.SetAccessRuleProtection($true, $false)
    $sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
    $rule = New-Object System.Security.AccessControl.FileSystemAccessRule(
        $sid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
    $acl.AddAccessRule($rule)
    [IO.Directory]::SetAccessControl($env:ASM_PATH, $acl)
    """, ASM_PATH=str(dst))
    check_path(dst)
    result = subprocess.run([str(SYSTEM / "robocopy.exe"), str(src), str(dst),
                             "/E", "/COPY:DAT", "/DCOPY:DAT", "/XJ", "/SL", "/R:1", "/W:1"],
                            stdout=subprocess.DEVNULL)
    require(result.returncode in (0, 1), f"复制异常 {result.returncode}，保留现场")
    require(snapshot(dst) == expected == snapshot(src), "副本校验失败，原路径未切换")


def junction(src, dst):
    import _winapi
    absent(src)
    _winapi.CreateJunction(str(dst), str(src))


def verify(src, dst):
    check_path(src.parent)
    check_path(dst)
    require(src.is_junction() and dst.is_dir() and os.path.samefile(src, dst)
            and src.resolve(strict=True) == dst, "联接与指定目标不符，停止操作")


def run(action, key, drive, apply=False, accept_changes=False):
    src, processes = CACHE[key]
    require(re.fullmatch("[a-zA-Z]:", drive), "请指定目标盘符，如 D:")
    check_path(src.parent)
    require(src.drive.lower() != drive.lower(), "请选择另一块固定磁盘或分区")
    dst = Path(drive.upper() + "\\") / "AI-Storage" / key
    return transition(action, src, dst, processes, apply, accept_changes)


def identity(path):
    info = path.lstat()
    return [info.st_dev, info.st_ino]


def transition(action, src, dst, processes, apply=False, accept_changes=False):
    require(action in {"move", "verify", "rollback", "release"}, "未知的操作")
    check_path(src.parent)
    backup = src.with_name(src.name + ".ai-storage-original")
    receipt = backup.with_suffix(".ai-storage-receipt.json")
    stage = src.with_name(src.name + ".ai-storage-restore")
    check_path(dst)
    volume(src.anchor)
    volume(dst.anchor)
    report = dict(action=action, source=str(src), target=str(dst), backup=str(backup),
                  close_first=processes, changed=False)
    if action == "move":
        absent(dst)
        absent(backup)
        absent(receipt)
        check_path(src)
    else:
        verify(src, dst)
    if apply and action != "verify":
        idle(processes)
    live = src if action == "move" else dst
    data = snapshot(live)
    report.update(data)
    if action == "verify":
        report["backup_exists"] = backup.is_dir()
        return report
    if action == "release":
        check_path(receipt)
        require(receipt.is_file() and receipt.stat().st_size < 4096, "缺少有效迁移记录")
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        old = snapshot(backup)
        require(saved == dict(backup=identity(backup), target=identity(dst), data=old),
                "目录标识或原始备份内容变化，拒绝删除")
        report.update(cache_changed=old != data, backup_bytes=old["bytes"])
        if apply:
            require(data == old or (accept_changes and data["files"] > 0),
                    "现有缓存已变更或为空，保留备份")
            idle(processes)
            verify(src, dst)
            check_path(backup)
            require(identity(backup) == saved["backup"] and identity(dst) == saved["target"],
                    "目录发生变化，停止操作")
            shutil.rmtree(backup)
            receipt.unlink()
            report["changed"] = True
        return report
    out = dst if action == "move" else stage
    absent(out)
    require(shutil.disk_usage(out.anchor).free > data["bytes"] + 256 * 1024**2,
            "目标盘空间不足，请额外保留至少 256 MiB")
    if not apply:
        return report
    copy_checked(live, out, data)
    idle(processes)
    if action == "move":
        absent(backup)
        src.rename(backup)
        try:
            require(snapshot(backup) == data, "切换时源目录发生变化")
            junction(src, dst)
            verify(src, dst)
            with receipt.open("x", encoding="utf-8") as stream:
                json.dump(dict(backup=identity(backup), target=identity(dst), data=data), stream)
        except Exception:
            if src.is_junction():
                verify(src, dst)
                src.rmdir()
            absent(src)
            backup.rename(src)
            raise
    else:
        verify(src, dst)
        src.rmdir()  # Remove only the verified junction, never recurse into its target.
        try:
            stage.rename(src)
        except Exception:
            junction(src, dst)
            raise
        report["retained"] = str(dst)
    report["changed"] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("scan")
    for action in ("move", "verify", "rollback", "release"):
        command = sub.add_parser(action, allow_abbrev=False)
        command.add_argument("key", choices=sorted(CACHE))
        command.add_argument("--drive", default="D:")
        if action != "verify":
            command.add_argument("--apply", action="store_true")
        if action == "release":
            command.add_argument("--accept-cache-changes", action="store_true")
    args = parser.parse_args()
    try:
        result = scan() if args.action in (None, "scan") else run(
            args.action, args.key, args.drive, getattr(args, "apply", False),
            getattr(args, "accept_cache_changes", False))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"停止操作，请检查源目录、目标和备份。{exc}\n")


if __name__ == "__main__":
    main()
