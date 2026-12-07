# -*- coding: utf-8 -*-
"""icon_fix.py —— 图标一键修复（用户唯一入口背后的逻辑）

流程：体检 → 自动修复所有能修的 → 重建图标缓存 → 人话总结 → 可选清理失效快捷方式

用法：
    python icon_fix.py            全自动（默认）
    python icon_fix.py --check    只体检，不修不改
    python icon_fix.py --no-cache 跳过重建缓存（只修快捷方式）
    python icon_fix.py --yes      不询问，直接清理失效快捷方式（移回收站）
"""
import ctypes
import ctypes.wintypes as wt
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import icon_cache as CACHE  # noqa: E402
import icon_doctor as DOC  # noqa: E402
import icon_pin as PIN  # noqa: E402

LINE = "=" * 52
THIN = "-" * 52


def try_pin(lnk):
    """尝试给单个快捷方式重钉图标。返回 (成功, 详情)。"""
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        PIN.pin(lnk)
        return True, buf.getvalue()
    except SystemExit as e:
        msg = str(e.code) if e.code not in (None, 0) else "跳过"
        return False, msg.strip()
    except OSError as e:
        return False, str(e)
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e)
    finally:
        sys.stdout = old


# ---------- 移入回收站（可恢复），不硬删 ----------
class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wt.HWND), ("wFunc", wt.UINT), ("pFrom", wt.LPCWSTR),
                ("pTo", wt.LPCWSTR), ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", wt.BOOL), ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wt.LPCWSTR)]


def recycle(paths):
    """批量移到回收站。返回 (成功数, 失败数)。"""
    ok = fail = 0
    shell32 = ctypes.windll.shell32
    shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
    for p in paths:
        op = SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = 3  # FO_DELETE
        op.pFrom = p + "\0\0"
        op.pTo = None
        op.fFlags = 0x40 | 0x10 | 0x04 | 0x400  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
        try:
            if shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted:
                ok += 1
            else:
                fail += 1
        except Exception:
            fail += 1
    return ok, fail


USAGE = """图标一键修复 icon-rescue

用法:
  icon-fix.bat                  双击 = 全自动（体检 + 修复 + 重建缓存）
  icon-fix.bat 某个.lnk          拖上去 = 只给这一个快捷方式钉图标
  python icon_fix.py [选项]

选项:
  --check        只体检，不修、不改、不重启资源管理器
  --no-cache     跳过重建图标缓存
  --yes          失效快捷方式直接清进回收站，不再询问
  -h, --help     显示这段说明
"""


def main():
    if "-h" in sys.argv or "--help" in sys.argv:
        print(USAGE)
        return
    check_only = "--check" in sys.argv
    no_cache = check_only or "--no-cache" in sys.argv
    assume_yes = "--yes" in sys.argv

    print(LINE)
    print(" 图标一键修复")
    print(LINE)
    print()

    # ---- 1. 体检 ----
    print("[1/3] 体检快捷方式 ...")
    DOC.ole32.CoInitialize(None)
    rows = []
    try:
        for label, lnk in DOC.iter_lnks():
            try:
                state, detail, action = DOC.check(lnk)
            except Exception as e:
                state, detail, action = "WARN", "解析失败 %s" % type(e).__name__, ""
            rows.append((label, lnk, state, detail, action))
    finally:
        DOC.ole32.CoUninitialize()

    bad = [r for r in rows if r[2] != "OK"]
    print("      共 %d 个，有问题 %d 个" % (len(rows), len(bad)))
    if not bad:
        print("      全部正常，不用修。")

    # ---- 2. 自动修复 ----
    fixed, unfixable, need_admin = [], [], []
    if check_only:
        print()
        print("[2/3] 自动修复 ... 已跳过（--check 只看不改）")
        for label, lnk, state, detail, action in bad:
            print("        %-14s %s" % (state, os.path.basename(lnk)))
    elif bad:
        print()
        print("[2/3] 自动修复 ...")
        DOC.ole32.CoInitialize(None)
        try:
            for label, lnk, state, detail, action in bad:
                if state == "DEAD_TARGET":
                    unfixable.append((lnk, detail))
                    continue
                ok, info = try_pin(lnk)
                if ok:
                    fixed.append((lnk, state))
                elif "0x80030005" in info or "权限" in info:
                    need_admin.append((lnk, info))
                else:
                    unfixable.append((lnk, info))
        finally:
            DOC.ole32.CoUninitialize()
        print("      修好 %d 个" % len(fixed))
        for lnk, state in fixed:
            print("        + %s  [%s]" % (os.path.basename(lnk), state))
        if need_admin:
            print("      需要管理员权限 %d 个：" % len(need_admin))
            for lnk, _ in need_admin[:4]:
                print("        - %s" % os.path.basename(lnk))
            print("        （右键本脚本 → 以管理员身份运行，才能改系统目录里的）")
        if unfixable:
            print("      修不了 %d 个（程序本身不在了）" % len(unfixable))
    else:
        print()
        print("[2/3] 自动修复 ... 没有需要修的")

    # ---- 3. 重建缓存 ----
    print()
    if check_only:
        print("[3/3] 重建图标缓存 ... 已跳过（--check）")
    elif no_cache:
        print("[3/3] 重建图标缓存 ... 已跳过（--no-cache）")
    else:
        print("[3/3] 重建图标缓存 ...（资源管理器会重启，屏幕闪一下）")
        r = CACHE.rebuild(verbose=False)
        if r["ok"]:
            print("      完成：重建 %d 个缓存文件" % r["renamed"])
        else:
            print("      警告：资源管理器没起来，手动按 Ctrl+Shift+Esc → 运行新任务 → explorer")

    # ---- 总结 ----
    if check_only:
        cache_done = "本次只看不改（--check）"
    elif no_cache:
        cache_done = "缓存重建已跳过（--no-cache）"
    else:
        cache_done = "图标缓存已刷新"
    print()
    print(LINE)
    print(" 结果")
    print(LINE)
    if fixed:
        print(" 已修复 %d 个快捷方式图标。" % len(fixed))
        print(" %s，去桌面按 F5 看效果。" % cache_done)
    elif not bad:
        if no_cache:
            print(" 没发现问题（本次没重建缓存）。")
        else:
            print(" 没发现问题。图标缓存已刷新，白纸应该消失了。")
        print(" 如果还有白的：注销重登，或重启电脑。")
    else:
        print(" 没有能自动修的（剩下的都是已卸载程序的残留）。")
        print(" %s，桌面按 F5 看效果。" % cache_done)
        print(" 如果你要修的那个图标还白着，把它单独拖到这个 bat 上试试。")

    dead = [(lnk, d) for lnk, d in unfixable if "目标不存在" in d]
    other = [(lnk, d) for lnk, d in unfixable if "目标不存在" not in d]

    if other:
        print()
        print(" 这几个修不了，需要人工看一眼：")
        for lnk, d in other[:8]:
            print("   %s" % os.path.basename(lnk))
            print("     %s" % d.replace("\n", " ")[:90])

    if dead:
        print()
        print(" 另外发现 %d 个失效快捷方式（指向的程序已经卸载了）：" % len(dead))
        for lnk, d in dead[:6]:
            print("   %s" % os.path.basename(lnk))
        if len(dead) > 6:
            print("   ... 还有 %d 个" % (len(dead) - 6))
        print()
        if check_only:
            print(" （--check 模式不删任何东西）")
            ans = "n"
        elif assume_yes:
            ans = "y"
        else:
            try:
                ans = input(" 要清理它们吗？（移到回收站，随时可恢复）[y/N] ").strip().lower()
            except EOFError:
                ans = "n"
        if ans in ("y", "yes", "是"):
            ok, fail = recycle([lnk for lnk, _ in dead])
            print(" 已清理 %d 个（回收站里可以找回）" % ok)
            if fail:
                print(" %d 个没删掉（多半需要管理员权限）" % fail)
        else:
            print(" 已跳过，什么都没删。")
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已中断。")
