# 焕眼小插件 · macOS 苹果电脑版使用与打包说明

同一份 [huanyan_desktop.py](./huanyan_desktop.py) 已完整适配 **macOS（Apple Silicon M1/M2/M3/M4 与 Intel 均支持）**，并针对苹果系统做了专项优化：

## macOS 专项适配亮点

- **无标题栏悬浮置顶 + 完整输入焦点**：macOS 上使用原生 `MacWindowStyle plain none`，既能像桌面悬浮小组件一样无边框置顶拖动，又能直接在输入框里正常键入自定义分钟/秒数（规避了 macOS `overrideredirect` 无法输入文字的坑）。
- **顶部菜单栏图标（不崩溃）**：采用独立 Accessory 子进程运行 `pystray` 菜单栏图标，彻底避免 macOS AppKit 与 Tkinter 争抢主线程的问题；同时支持点击程序坞图标恢复窗口、程序坞右键退出与 `⌘Q` 退出、`⌘H` 隐藏。
- **Retina 高分屏原生锐利渲染**：自动识别 macOS Retina 逻辑坐标，文字、圆环与按钮比例完全一致。
- **原生 `afplay` 立体声风铃**：无需任何第三方音频库，通过系统内置 `afplay` 异步播放 44100Hz 立体声柔和风铃（带 150ms 唤醒缓冲，兼容 AirPods / 蓝牙耳机）。

## 方式一：直接运行（最快）

在 Mac 上打开「终端（Terminal）」，进入 `huanyan-plugin` 目录：

```bash
cd huanyan-plugin
chmod +x run_macos.command build_macos.sh
./run_macos.command
```

首次运行会自动创建 `.venv_macos` 并安装 `pystray` 和 `Pillow`，之后也可以直接在访达（Finder）中双击 `run_macos.command` 启动。

> 如果提示缺少 `tkinter`：若使用 Homebrew Python，执行一次 `brew install python-tk` 即可（或直接安装 python.org 官方 macOS Python 安装包，默认自带 Tk）。

## 方式二：一键打包成独立 `焕眼小插件.app`

在 Mac 终端进入 `huanyan-plugin` 目录执行：

```bash
chmod +x build_macos.sh
./build_macos.sh
```

脚本会自动：
1. 创建独立虚拟环境并安装依赖与 PyInstaller；
2. 用 macOS 内置 `sips` + `iconutil` 把 `huanyan_icon.png` 转成多尺寸 `huanyan_icon.icns`；
3. 生成独立原生应用：`dist/焕眼小插件.app`。

打包完成后，可直接将 `dist/焕眼小插件.app` 拖入「应用程序（Applications）」文件夹，像普通 Mac 软件一样双击运行。

## 隐藏与彻底退出方式（macOS）

- **隐藏**：点击悬浮窗右上角「隐藏」（或按 `⌘H`），窗口完全消失，到点自动弹出；休息结束时自动弹出并开始新一轮倒计时，3 秒后自动再隐藏。
- **彻底退出**：点击屏幕右上角菜单栏中的「焕眼小插件」小眼睛图标 → 选择 **「退出焕眼小插件」**（也可以在程序坞图标上右键「退出」或按 `⌘Q`）。
