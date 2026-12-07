# Icon Rescue · Windows 白图标急救包

> 桌面上一堆白色空白图标？双击一下，它自己体检、自己修、自己刷缓存。
> 纯本地运行，不联网、不上传、不硬删任何文件。

---

## 它解决什么

Windows 图标变白纸，原因其实只有四类。这个工具会先判断你是哪一类，再对症处理：

| 现象 | 原因 | 它会怎么做 |
|---|---|---|
| 一个/几个图标变白，重启还白 | 快捷方式的图标源失效（程序被更新替换、移动、卸载） | 从目标程序里重新抽图标，钉成一个独立 `.ico` |
| 一片图标同时变白，或反复白 | 图标缓存损坏（`iconcache_*.db` 膨胀/损坏） | 把缓存文件改名成 `.bak`，让系统重新生成 |
| 某个盘的图标全白 | 移动硬盘/U 盘/网络盘没挂载 | 修不了，插回设备即可（会被识别出来但不会乱改） |
| 程序本身没画图标 | exe 里没有图标资源 | 去安装目录找 `.ico` 兜底，找不到就如实告诉你 |

**为什么"钉住"能断根**：自动更新的软件（Electron 应用、Chrome、各类 updater）默认把快捷方式图标指向 exe 本身。程序一更新，exe 被替换，缓存条目就失效 → 白纸。改成指向一个固定的 `.ico` 文件后，exe 怎么换都不影响图标。

---

## 快速开始

**需要**：Windows 10 / 11，Python 3.9+

```bat
pip install -r requirements.txt
```

然后**双击 `icon-fix.bat`**。完事。

它会自己干完三件事，不用你选、不用你拖：

1. **体检** 桌面 / 公共桌面 / 开始菜单 / 公共开始菜单 / 任务栏固定的所有快捷方式
2. **自动修** 能修的全部修掉：图标源丢了就重新钉，索引越界就改回 0，程序没画图标就去安装目录找 `.ico`
3. **重建图标缓存** 资源管理器重启一次（屏幕闪一下，正常）

跑完看最后几行就知道结果，桌面按 `F5` 刷新。

---

## 用法

### 就一个操作：双击

默认全自动。如果它问「要清理这 N 个失效快捷方式吗」，回车＝不删，输入 `y` ＝移到**回收站**（随时可恢复）。

### 单个图标还白着？把它拖上去

把那个 `.lnk` **拖到 `icon-fix.bat` 上**，只钉它一个：从程序里抽出图标存成 `%LOCALAPPDATA%\Icons\<程序名>.ico`，快捷方式指向它。

可以一次拖多个 `.lnk`，会挨个钉。拖进去的不是快捷方式（exe、文件夹）会被跳过并提示。

### 命令行参数

| 参数 | 作用 |
|---|---|
| （无） | 全自动：体检 + 修复 + 重建缓存 |
| `--check` | **只看不改**：列出有问题的快捷方式，不修、不删、不重启资源管理器 |
| `--no-cache` | 只修快捷方式，跳过重建缓存 |
| `--yes` | 失效快捷方式直接清进回收站，不再询问 |
| `-admin` | 主动提权重开（弹 UAC），用于改 `C:\ProgramData` 下那些快捷方式 |
| `-selftest` | 只打印环境（Python 路径、权限、参数、判定模式），一个文件都不动 |
| `-h` | 显示帮助 |

例：`icon-fix.bat --check` 先看看有没有问题，再决定要不要真修。

---

## 安全性

改系统图标这事容易让人不放心，所以这里把边界写清楚：

- **不会硬删任何东西。** 失效快捷方式走 `SHFileOperation` 丢进**回收站**，`fFlags` 带 `ALLOWUNDO`，随时能还原。
- **缓存文件是改名不是删除。** `iconcache_*.db` → `.bak`，出问题手动改回来即可（脚本下次运行会自动清理上一次的 `.bak`，避免越积越大）。
- **会短暂修改一个注册表值并复原。** `HKCU\...\Winlogon\AutoRestartShell` 临时设为 0，防止 explorer 被杀了立刻重启，改完在 `finally` 里恢复原值（原本不存在则写回 1）。
- **钉图标只写两处**：`%LOCALAPPDATA%\Icons\*.ico` 和那个快捷方式自己的 `IconLocation`。
- **全程离线。** 不发任何网络请求。
- 想先看看会动什么，用 `--check`。

---

## 自检

改过代码、或者想确认工具本身没坏：

```bat
selftest.bat
```

30 秒跑完 9 项，最后一行给结论（`全部通过` / `失败 N 项`）：

| 检查 | 验的是什么 |
|---|---|
| bat 编码/行尾 | 必须纯 ASCII、全 CRLF（中文写进 bat 会被 cmd 按 GBK 解析而错位） |
| py_compile | 4 个 Python 模块有没有语法错 |
| `-selftest` | 入口能启动、Python 定位正确 |
| 恶劣路径 | 复制到含 `空格 & ! 括号 中文` 的路径下仍能跑 |
| 非 .lnk 参数 | 拖错文件只跳过，不崩 |
| 脚本缺失 | 返回码非 0 且有明确报错 |
| 无 Python | 返回 1 且提示清楚 |
| 钉图标端到端 | 真挑一个快捷方式钉一遍，校验 `IconLocation` 确实改了，测试产物自动清理 |

重建缓存那一项默认跳过（会重启资源管理器、关掉你开着的窗口）。要测就加参数：

```bat
selftest.bat -WithCache
```

---

## 目录结构

```
icon-rescue/
├─ icon-fix.bat        # 唯一入口（双击 / 拖拽）
├─ selftest.bat        # 自检入口
├─ selftest.ps1        # 9 项自动检查
├─ icon_fix.py         # 编排：体检 → 修 → 重建缓存 → 总结
├─ icon_doctor.py      # 体检：解析 .lnk，判断四种状态
├─ icon_pin.py         # 钉图标：抽 ico、写回 IconLocation
├─ icon_cache.py       # 重建缓存：改名 .bak、重启 explorer、校验
└─ requirements.txt
```

---

## 已知限制

- 只覆盖**桌面、公共桌面、开始菜单、公共开始菜单、任务栏固定**这五个位置。`.url` 网页快捷方式、UWP 应用磁贴不处理。
- 重建缓存会**强制结束 explorer.exe**，正在进行的文件复制/资源管理器窗口会中断，未保存的对话框会丢。跑之前自己心里有数。
- 公共开始菜单（`C:\ProgramData\...`）下的快捷方式需要管理员权限，普通权限下会被识别出来但改不动，用 `-admin`。
- 只支持 Windows。Linux/macOS 的图标缓存机制完全不同，这套代码不适用。
- 图标是不是真的显示正常，机器判断不了，最后还得你眼睛看一眼 F5 之后的桌面。

---

## English

**Icon Rescue** — a one-click fixer for blank/white shortcut icons on Windows 10/11.

It scans desktop, public desktop, Start Menu, public Start Menu and taskbar pins, decides *why* each icon broke, repairs what it can (re-pins the icon to a standalone `.ico`), then rebuilds the icon cache by renaming `iconcache_*.db` to `.bak` and restarting Explorer.

- Double-click `icon-fix.bat` — that's it.
- Drag a `.lnk` onto it to fix just that one shortcut.
- `--check` reports only, changes nothing. `--no-cache` skips the cache rebuild.
- Nothing is hard-deleted: broken shortcuts go to the Recycle Bin, cache files are renamed, and `AutoRestartShell` is restored afterwards.
- Requires Python 3.9+ and Pillow (`pip install -r requirements.txt`).

MIT licensed. UI text is Chinese; the code is plain Python + ctypes and easy to translate.

---

## License

[MIT](LICENSE)
