# -*- coding: utf-8 -*-
"""重建 Windows 图标缓存（资源管理器会重新生成 iconcache）。

做法：临时关掉 explorer 自动重启 -> 结束 explorer -> 把 iconcache*.db 改名成 .bak
（改名而不是删除，随时可回滚）-> 恢复自动重启 -> 启动 explorer -> 校验。
"""
import ctypes
import ctypes.wintypes as wt
import glob
import os
import time
import winreg

KEY = r"Software\Microsoft\Windows NT\CurrentVersion\Winlogon"
DIR = os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "Windows", "Explorer")
PROCESS_TERMINATE_QUERY = 0x0001 | 0x1000


def set_autorestart(v):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "AutoRestartShell", 0, winreg.REG_DWORD, v)


def get_autorestart():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            return winreg.QueryValueEx(k, "AutoRestartShell")[0]
    except FileNotFoundError:
        return None


def explorer_pids():
    psapi = ctypes.windll.psapi
    k32 = ctypes.windll.kernel32
    arr = (wt.DWORD * 4096)()
    need = wt.DWORD()
    psapi.EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr), ctypes.byref(need))
    n = need.value // ctypes.sizeof(wt.DWORD)
    pids = []
    for i in range(n):
        pid = arr[i]
        if pid == 0:
            continue
        h = k32.OpenProcess(0x1000, False, pid)
        if not h:
            continue
        buf = ctypes.create_unicode_buffer(1024)
        sz = wt.DWORD(1024)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(sz)):
            if buf.value.lower().endswith("\\explorer.exe"):
                pids.append(pid)
        k32.CloseHandle(h)
    return pids


def kill_explorer():
    k32 = ctypes.windll.kernel32
    killed = []
    for pid in explorer_pids():
        h = k32.OpenProcess(PROCESS_TERMINATE_QUERY, False, pid)
        if not h:
            continue
        if k32.TerminateProcess(h, 1):
            killed.append(pid)
        k32.CloseHandle(h)
    return killed


def start_explorer():
    ctypes.windll.shell32.ShellExecuteW(None, "open", "explorer.exe", None, None, 1)


def backup_name(path):
    for suffix in ("", ".2", ".3", ".4", ".5"):
        cand = path + ".bak" + suffix
        if not os.path.exists(cand):
            return cand
    return None


def rebuild(verbose=True):
    """重建图标缓存。返回 {'renamed': n, 'explorer': [...], 'ok': bool}。"""
    orig = get_autorestart()
    renamed = 0
    try:
        set_autorestart(0)
        if verbose:
            print("  orig AutoRestartShell =", orig)
        killed = kill_explorer()
        if verbose:
            print("  killed explorer:", killed)
        time.sleep(2.5)
        # 先清掉上一次留下的 .bak，避免缓存文件越积越大
        for old in glob.glob(os.path.join(DIR, "iconcache*.db.bak*")):
            try:
                os.remove(old)
            except Exception:
                pass
        for f in sorted(glob.glob(os.path.join(DIR, "iconcache*.db"))):
            bak = backup_name(f)
            if not bak:
                continue
            try:
                os.rename(f, bak)
                renamed += 1
            except Exception as e:
                if verbose:
                    print("  fail", os.path.basename(f), type(e).__name__)
    finally:
        set_autorestart(1 if orig is None else orig)
        start_explorer()

    time.sleep(6)
    pids = explorer_pids()
    if verbose:
        print("  renamed:", renamed)
        print("  explorer running:", pids)
        print("  new iconcache:", len(glob.glob(os.path.join(DIR, "iconcache*.db"))))
    return {"renamed": renamed, "explorer": pids, "ok": bool(pids)}


def main():
    r = rebuild(verbose=True)
    print("完成：重建 %d 个缓存文件，资源管理器 PID %s" % (r["renamed"], r["explorer"]))


if __name__ == "__main__":
    main()
