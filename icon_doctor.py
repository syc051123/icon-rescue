# -*- coding: utf-8 -*-
"""icon_doctor.py — 批量体检 Windows 快捷方式图标，提前发现"白纸"隐患。

检查范围：桌面（含公共桌面）、开始菜单（含公共开始菜单）、任务栏固定项。
对每个 .lnk 检查三件事：
  1) 目标程序/文件还在不在
  2) 图标来源（IconLocation 或目标自身）还在不在
  3) 图标来源里到底有没有图标资源（索引是否越界）

用法：
  python icon_doctor.py            只体检，输出报告
  python icon_doctor.py --fix      顺带把"图标源丢了但目标还在"的快捷方式重指到目标自身
  python icon_doctor.py --all      连"正常"项也列出来（默认只列有问题的）
"""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import sys

user32 = ctypes.windll.user32
ole32 = ctypes.windll.ole32

# ---------------- 读注册表拿桌面/开始菜单真实路径 ----------------
import winreg


def shell_folder(name, default):
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as k:
            v, _ = winreg.QueryValueEx(k, name)
        return os.path.expandvars(v)
    except OSError:
        return default


DESKTOP = shell_folder("Desktop", os.path.join(os.environ["USERPROFILE"], "Desktop"))
STARTMENU = shell_folder(
    "Programs",
    os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs"),
)
PINNED = os.path.join(
    os.environ["APPDATA"],
    "Microsoft",
    "Internet Explorer",
    "Quick Launch",
    "User Pinned",
    "TaskBar",
)

SCAN_DIRS = [
    ("桌面", DESKTOP, False),
    ("公共桌面", os.path.join(os.environ["PUBLIC"], "Desktop"), False),
    ("开始菜单", STARTMENU, True),
    ("公共开始菜单", os.path.join(os.environ["ProgramData"], "Microsoft", "Windows", "Start Menu", "Programs"), True),
    ("任务栏固定", PINNED, False),
]

# ---------------- lnk 二进制解析：取 IconLocation ----------------
FLAG_HAS_IDLIST = 1
FLAG_HAS_LINKINFO = 2
FLAG_HAS_NAME = 4
FLAG_HAS_RELPATH = 8
FLAG_HAS_WORKDIR = 0x10
FLAG_HAS_ARGS = 0x20
FLAG_HAS_ICON = 0x40


def read_lnk_strings(path):
    d = open(path, "rb").read()
    header, = struct.unpack_from("<I", d, 0)
    flags, = struct.unpack_from("<I", d, 20)
    off = header
    if flags & FLAG_HAS_IDLIST:
        size, = struct.unpack_from("<H", d, off)
        off += 2 + size
    if flags & FLAG_HAS_LINKINFO:
        size, = struct.unpack_from("<I", d, off)
        off += size
    out = {}
    for bit, key in ((FLAG_HAS_NAME, "name"), (FLAG_HAS_RELPATH, "rel"),
                     (FLAG_HAS_WORKDIR, "workdir"), (FLAG_HAS_ARGS, "args"),
                     (FLAG_HAS_ICON, "icon")):
        if flags & bit:
            cnt, = struct.unpack_from("<H", d, off)
            off += 2
            out[key] = d[off:off + cnt * 2].decode("utf-16-le", "replace")
            off += cnt * 2
    return out


# ---------------- COM：取快捷方式目标 ----------------
class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, s):
        super().__init__()
        ole32.CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(self))


class FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wt.DWORD), ("dwHighDateTime", wt.DWORD)]


class WIN32_FIND_DATAW(ctypes.Structure):
    _fields_ = [("dwFileAttributes", wt.DWORD), ("ftCreationTime", FILETIME),
                ("ftLastAccessTime", FILETIME), ("ftLastWriteTime", FILETIME),
                ("nFileSizeHigh", wt.DWORD), ("nFileSizeLow", wt.DWORD),
                ("dwReserved0", wt.DWORD), ("dwReserved1", wt.DWORD),
                ("cFileName", wt.WCHAR * 260), ("cAlternateFileName", wt.WCHAR * 14)]


CLSID_ShellLink = GUID("{00021401-0000-0000-C000-000000000046}")
IID_IShellLinkW = GUID("{000214F9-0000-0000-C000-000000000046}")
IID_IPersistFile = GUID("{0000010B-0000-0000-C000-000000000046}")


def vfn(ptr, index, restype, *argtypes):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return proto(vtbl[index])


def release(ptr):
    vfn(ptr, 2, ctypes.c_ulong)(ptr)


def open_lnk(lnk_path):
    """返回 (psl, ppf)，调用方负责 release。失败抛 OSError。"""
    psl = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(ctypes.byref(CLSID_ShellLink), None, 1,
                                ctypes.byref(IID_IShellLinkW), ctypes.byref(psl))
    if hr != 0:
        raise OSError("CoCreateInstance hr=%#x" % hr)
    ppf = ctypes.c_void_p()
    hr = vfn(psl, 0, ctypes.c_long, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
        psl, ctypes.byref(IID_IPersistFile), ctypes.byref(ppf))
    if hr != 0:
        release(psl)
        raise OSError("QueryInterface hr=%#x" % hr)
    hr = vfn(ppf, 5, ctypes.c_long, wt.LPCWSTR, wt.DWORD)(ppf, lnk_path, 0)  # STGM_READ
    if hr != 0:
        release(ppf)
        release(psl)
        raise OSError("Load hr=%#x" % hr)
    return psl, ppf


def lnk_target(lnk_path):
    try:
        psl, ppf = open_lnk(lnk_path)
    except OSError:
        return None
    try:
        buf = ctypes.create_unicode_buffer(1024)
        fd = WIN32_FIND_DATAW()
        # IShellLinkW::GetPath(pszFile, cch, pfd, fFlags)  vtable[3]，0 => 绝对路径
        hr = vfn(psl, 3, ctypes.c_long, wt.LPWSTR, ctypes.c_int,
                 ctypes.POINTER(WIN32_FIND_DATAW), wt.DWORD)(psl, buf, 1024, ctypes.byref(fd), 0)
        return buf.value if hr == 0 and buf.value else None
    finally:
        release(ppf)
        release(psl)


def set_lnk_icon(lnk_path, icon_path, index=0):
    psl = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(ctypes.byref(CLSID_ShellLink), None, 1,
                                ctypes.byref(IID_IShellLinkW), ctypes.byref(psl))
    if hr != 0:
        return "CoCreateInstance 失败 hr=%#x" % hr
    ppf = ctypes.c_void_p()
    try:
        hr = vfn(psl, 0, ctypes.c_long, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
            psl, ctypes.byref(IID_IPersistFile), ctypes.byref(ppf))
        if hr != 0:
            return "QueryInterface 失败 hr=%#x" % hr
        hr = vfn(ppf, 5, ctypes.c_long, wt.LPCWSTR, wt.DWORD)(ppf, lnk_path, 2)  # READWRITE
        if hr != 0:
            return "Load 失败 hr=%#x" % hr
        hr = vfn(psl, 17, ctypes.c_long, wt.LPCWSTR, ctypes.c_int)(psl, icon_path, index)
        if hr != 0:
            return "SetIconLocation 失败 hr=%#x" % hr
        hr = vfn(ppf, 6, ctypes.c_long, wt.LPCWSTR, wt.BOOL)(ppf, lnk_path, True)
        if hr != 0:
            return "Save 失败 hr=%#x" % hr
        return "OK"
    finally:
        if ppf:
            release(ppf)
        release(psl)


# ---------------- 图标资源探测 ----------------
user32.PrivateExtractIconsW.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                        ctypes.POINTER(ctypes.c_void_p),
                                        ctypes.POINTER(wt.UINT), wt.UINT, wt.UINT]
user32.DestroyIcon.argtypes = [ctypes.c_void_p]


def icon_count(path):
    """返回 (总数, 是否可取到第 0 个)。"""
    n = user32.PrivateExtractIconsW(path, -1, 32, 32, None, None, 0, 0)
    if n <= 0:
        return 0, False
    arr = (ctypes.c_void_p * 1)()
    got = user32.PrivateExtractIconsW(path, 0, 32, 32, arr, None, 1, 0)
    ok = bool(got and arr[0])
    if ok:
        user32.DestroyIcon(arr[0])
    return n, ok


def split_icon_location(loc):
    """'C:\\a\\b.exe,3' -> ('C:\\a\\b.exe', 3)；顺带展开 %windir% 这类环境变量。"""
    if not loc:
        return None, 0
    if "," in loc:
        p, _, idx = loc.rpartition(",")
        try:
            return os.path.expandvars(p), int(idx)
        except ValueError:
            return os.path.expandvars(loc), 0
    return os.path.expandvars(loc), 0


# 只有这些类型才可能自带图标资源；html/txt/bat 之类的图标来自文件关联，
# 直接按"无图标资源"判会全是误报。
ICON_CARRIER = (".exe", ".dll", ".ico", ".cpl", ".scr", ".ocx", ".mui")


# ---------------- 体检 ----------------
def iter_lnks():
    for label, d, recursive in SCAN_DIRS:
        if not d or not os.path.isdir(d):
            continue
        if recursive:
            for root, _, files in os.walk(d):
                for f in files:
                    if f.lower().endswith(".lnk"):
                        yield label, os.path.join(root, f)
        else:
            for f in os.listdir(d):
                if f.lower().endswith(".lnk"):
                    yield label, os.path.join(d, f)


def check(lnk):
    """返回 (状态, 说明, 建议动作)。状态：OK / DEAD_TARGET / DEAD_ICON / NO_ICON / WARN"""
    strings = read_lnk_strings(lnk)
    target = lnk_target(lnk) or strings.get("rel") or ""
    icon_loc, icon_idx = split_icon_location(strings.get("icon"))

    if target and not os.path.exists(target):
        return "DEAD_TARGET", "目标不存在: %s" % target, "重指或删除"

    src = icon_loc or target
    if not src:
        return "NO_ICON", "既无目标也无图标来源", "手工检查"
    if not os.path.exists(src):
        if target and os.path.exists(target):
            return "DEAD_ICON", "图标来源不存在: %s" % src, "重指到目标: %s" % target
        return "DEAD_ICON", "图标来源不存在: %s" % src, "重指或删除"

    if os.path.isdir(src):
        return "OK", "图标取自文件夹（系统默认）", ""

    if not src.lower().endswith(ICON_CARRIER):
        # 图标由文件关联提供（html/bat/txt…），这里不判白纸，避免误报
        return "OK", "图标由文件关联提供", ""

    total, ok = icon_count(src)
    if total <= 0:
        if target and os.path.exists(target) and src != target:
            return "NO_ICON", "图标来源无图标资源: %s" % src, "重指到目标"
        return "NO_ICON", "图标来源无图标资源: %s" % src, "手工检查"
    if icon_idx >= total:
        return "WARN", "图标索引越界: %s,%d（只有 %d 个）" % (src, icon_idx, total), "改回索引 0"
    if not ok:
        return "WARN", "第 %d 个图标取不出来: %s" % (icon_idx, src), "手工检查"
    return "OK", "", ""


def main():
    do_fix = "--fix" in sys.argv
    show_all = "--all" in sys.argv
    ole32.CoInitialize(None)
    rows = []
    try:
        for label, lnk in iter_lnks():
            try:
                state, detail, action = check(lnk)
            except Exception as e:
                state, detail, action = "WARN", "解析失败 %s: %s" % (type(e).__name__, e), "手工检查"
            rows.append((label, lnk, state, detail, action))
    finally:
        ole32.CoUninitialize()

    bad = [r for r in rows if r[2] != "OK"]
    print("扫描 %d 个快捷方式，其中 %d 个有问题\n" % (len(rows), len(bad)))
    for label, lnk, state, detail, action in bad:
        print("[%s] %s" % (state, os.path.basename(lnk)))
        print("   位置: %s" % lnk)
        print("   原因: %s" % detail)
        print("   建议: %s" % action)
        if do_fix and state in ("DEAD_ICON", "NO_ICON"):
            target = lnk_target(lnk)
            if target and os.path.exists(target) and icon_count(target)[0] > 0:
                r = set_lnk_icon(lnk, target, 0)
                print("   修复: %s" % r)
        print()

    if show_all:
        print("--- 正常项 ---")
        for label, lnk, state, detail, action in rows:
            if state == "OK":
                print("  OK  %s" % lnk)

    if not bad:
        print("全部正常。如果桌面仍显示白纸，那就是图标缓存坏了，跑 fix_icon_cache.py 重建。")
    else:
        print("提示：DEAD_ICON / NO_ICON 可加 --fix 自动重指；WARN 需人工确认；"
              "改完或缓存异常时跑 fix_icon_cache.py 重建缓存。")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
