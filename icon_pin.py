# -*- coding: utf-8 -*-
"""icon_pin.py — 把快捷方式的图标"钉"成独立 .ico，防止程序更新后变白纸。

用法：
    python icon_pin.py "C:\\path\\to\\app.lnk"          从目标程序抽图标并钉住
    python icon_pin.py "C:\\path\\to\\app.lnk" --show   只看看现在指向哪
    python icon_pin.py "C:\\path\\to\\app.lnk" --from "C:\\some\\icon.ico"

原理：快捷方式默认把图标指到 exe 本身；程序自更新替换 exe 后，图标缓存条目失效
→ 白纸。改成指向一个固定的 .ico（默认放 %LOCALAPPDATA%\\Icons\\），exe 怎么换都
不影响图标。
"""
import ctypes
import ctypes.wintypes as wt
import glob
import os
import struct
import sys

from PIL import Image

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
ole32 = ctypes.windll.ole32

ICO_DIR = os.path.join(os.environ["LOCALAPPDATA"], "Icons")
ICON_CARRIER = (".exe", ".dll", ".ico", ".cpl", ".scr", ".ocx")

# ---------------- 图标抽取 ----------------
class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", wt.BOOL), ("xHotspot", wt.DWORD), ("yHotspot", wt.DWORD),
                ("hbmMask", ctypes.c_void_p), ("hbmColor", ctypes.c_void_p)]


class BITMAP(ctypes.Structure):
    _fields_ = [("bmType", wt.LONG), ("bmWidth", wt.LONG), ("bmHeight", wt.LONG),
                ("bmWidthBytes", wt.LONG), ("bmPlanes", wt.WORD), ("bmBitsPixel", wt.WORD),
                ("bmBits", ctypes.c_void_p)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


gdi32.GetObjectW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
gdi32.GetObjectW.restype = ctypes.c_int
gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.UINT, wt.UINT,
                            ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wt.UINT]
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
user32.GetDC.argtypes = [ctypes.c_void_p]
user32.GetDC.restype = ctypes.c_void_p
user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.GetIconInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(ICONINFO)]
user32.PrivateExtractIconsW.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                        ctypes.POINTER(ctypes.c_void_p),
                                        ctypes.POINTER(wt.UINT), wt.UINT, wt.UINT]
user32.DestroyIcon.argtypes = [ctypes.c_void_p]


def hicon_to_img(hicon):
    ii = ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(ii)):
        raise RuntimeError("GetIconInfo failed")
    bm = BITMAP()
    gdi32.GetObjectW(ii.hbmColor, ctypes.sizeof(BITMAP), ctypes.byref(bm))
    w, h = bm.bmWidth, bm.bmHeight
    hdc = user32.GetDC(None)
    memdc = gdi32.CreateCompatibleDC(hdc)
    bi = BITMAPINFO()
    bi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.bmiHeader.biWidth = w
    bi.bmiHeader.biHeight = -h
    bi.bmiHeader.biPlanes = 1
    bi.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.SelectObject(memdc, ii.hbmColor)
    gdi32.GetDIBits(memdc, ii.hbmColor, 0, h, buf, ctypes.byref(bi), 0)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).copy()
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(None, hdc)
    return img


def icon_total(path):
    return user32.PrivateExtractIconsW(path, -1, 32, 32, None, None, 0, 0)


def extract_icon(path, size, index=0):
    arr = (ctypes.c_void_p * 1)()
    n = user32.PrivateExtractIconsW(path, index, size, size, arr, None, 1, 0)
    if not n or not arr[0]:
        return None
    try:
        return hicon_to_img(arr[0])
    finally:
        user32.DestroyIcon(arr[0])


# ---------------- COM：读写快捷方式 ----------------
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


def _open(lnk, mode):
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
    hr = vfn(ppf, 5, ctypes.c_long, wt.LPCWSTR, wt.DWORD)(ppf, lnk, mode)
    if hr != 0:
        release(ppf)
        release(psl)
        raise OSError("Load hr=%#x（ProgramData 下的快捷方式要管理员权限）" % hr)
    return psl, ppf


def lnk_target(lnk):
    psl, ppf = _open(lnk, 0)
    try:
        buf = ctypes.create_unicode_buffer(1024)
        fd = WIN32_FIND_DATAW()
        hr = vfn(psl, 3, ctypes.c_long, wt.LPWSTR, ctypes.c_int,
                 ctypes.POINTER(WIN32_FIND_DATAW), wt.DWORD)(psl, buf, 1024, ctypes.byref(fd), 0)
        return buf.value if hr == 0 and buf.value else None
    finally:
        release(ppf)
        release(psl)


def lnk_icon(lnk):
    psl, ppf = _open(lnk, 0)
    try:
        buf = ctypes.create_unicode_buffer(1024)
        idx = ctypes.c_int()
        hr = vfn(psl, 16, ctypes.c_long, wt.LPWSTR, ctypes.c_int,
                 ctypes.POINTER(ctypes.c_int))(psl, buf, 1024, ctypes.byref(idx))
        return (buf.value, idx.value) if hr == 0 else (None, 0)
    finally:
        release(ppf)
        release(psl)


def set_lnk_icon(lnk, icon_path, index=0):
    psl, ppf = _open(lnk, 2)  # STGM_READWRITE
    try:
        hr = vfn(psl, 17, ctypes.c_long, wt.LPCWSTR, ctypes.c_int)(psl, icon_path, index)
        if hr != 0:
            raise OSError("SetIconLocation hr=%#x" % hr)
        hr = vfn(ppf, 6, ctypes.c_long, wt.LPCWSTR, wt.BOOL)(ppf, lnk, True)
        if hr != 0:
            raise OSError("Save hr=%#x" % hr)
    finally:
        release(ppf)
        release(psl)


# ---------------- 主流程 ----------------
def find_sibling_ico(target):
    """目标 exe 自己没图标时，在安装目录里找一个 .ico 兜底（Electron 应用常见）。"""
    d = os.path.dirname(target)
    cands = []
    for pat in ("*.ico", os.path.join("resources", "*.ico")):
        cands += glob.glob(os.path.join(d, pat))
    cands = [c for c in cands if os.path.getsize(c) > 1024]
    if not cands:
        return None
    # 优先名字里带 icon/app/logo 的
    cands.sort(key=lambda p: (0 if any(k in os.path.basename(p).lower() for k in ("icon", "app", "logo")) else 1,
                              -os.path.getsize(p)))
    return cands[0]


def pin(lnk, from_ico=None):
    if not os.path.exists(lnk):
        raise SystemExit("找不到快捷方式：%s" % lnk)
    target = lnk_target(lnk)
    print("快捷方式：%s" % lnk)
    print("  目标：%s" % (target or "(解析不到)"))
    if not target or not os.path.exists(target):
        raise SystemExit("  目标不存在，先修目标再说（这不是图标的问题）。")

    if from_ico:
        src = from_ico
        if not os.path.exists(src):
            raise SystemExit("  --from 指定的文件不存在：%s" % src)
        os.makedirs(ICO_DIR, exist_ok=True)
        dst = os.path.join(ICO_DIR, os.path.basename(src))
        with open(src, "rb") as f:
            data = f.read()
        with open(dst, "wb") as f:
            f.write(data)
        print("  图标来源：%s（复制到 %s）" % (src, dst))
        set_lnk_icon(lnk, dst, 0)
        print("  已钉住 -> %s" % dst)
        return

    if not target.lower().endswith(ICON_CARRIER):
        raise SystemExit("  目标是 %s，图标来自文件关联，不需要钉。" % os.path.splitext(target)[1])

    total = icon_total(target)
    if total <= 0:
        sib = find_sibling_ico(target)
        if not sib:
            raise SystemExit("  目标程序里没有图标资源，安装目录也找不到 .ico。\n"
                             "  可以自己找一个 ico，用 --from 指定。")
        print("  目标程序没有内置图标，改用安装目录里的：%s" % sib)
        os.makedirs(ICO_DIR, exist_ok=True)
        dst = os.path.join(ICO_DIR, "%s.ico" % os.path.splitext(os.path.basename(target))[0])
        with open(sib, "rb") as f:
            data = f.read()
        with open(dst, "wb") as f:
            f.write(data)
        set_lnk_icon(lnk, dst, 0)
        print("  已钉住 -> %s" % dst)
        return

    img = extract_icon(target, 256) or extract_icon(target, 48) or extract_icon(target, 32)
    if img is None:
        raise SystemExit("  图标提取失败。")
    os.makedirs(ICO_DIR, exist_ok=True)
    dst = os.path.join(ICO_DIR, "%s.ico" % os.path.splitext(os.path.basename(target))[0])
    img.save(dst, format="ICO",
             sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    set_lnk_icon(lnk, dst, 0)
    print("  已生成 %s（%d 字节）并钉住" % (dst, os.path.getsize(dst)))


def main():
    args = [a for a in sys.argv[1:]]
    if not args:
        print(__doc__)
        return 2
    lnk = args[0]
    ole32.CoInitialize(None)
    try:
        if "--show" in args:
            print("快捷方式：%s" % lnk)
            print("  目标：%s" % lnk_target(lnk))
            p, i = lnk_icon(lnk)
            print("  图标：%s,%d" % (p, i))
            return 0
        from_ico = None
        if "--from" in args:
            from_ico = args[args.index("--from") + 1]
        pin(lnk, from_ico)
        print("\n提示：图标可能不会立刻刷新，桌面按 F5；还不生效就双击「一键修复图标.bat」。")
        return 0
    except OSError as e:
        print("失败：%s" % e)
        return 1
    finally:
        ole32.CoUninitialize()


if __name__ == "__main__":
    sys.exit(main())
