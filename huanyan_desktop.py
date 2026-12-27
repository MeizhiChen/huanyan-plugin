#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
焕眼小插件 — 纯原生桌面悬浮小组件（Python tkinter + 系统托盘）
遵循 20-20-20 护眼法则：
- 悬浮置顶在桌面，可自由拖动，窗口右上角仅保留「隐藏」按钮。
- 点击「隐藏」后完全隐藏到系统托盘（任务栏右下角隐藏图标处），看不到倒计时。
- 20 分钟（或 5 分钟暂缓 / 5 分钟未操作重提）倒计时到达时自动再次弹出置顶提醒，
  提供「暂缓」和「开始休息」两个按钮。
- 如需彻底退出，在系统托盘（任务栏隐藏图标处）右键点击图标选择「退出焕眼小插件」。
"""

import ctypes
import io
import math
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import wave

try:
    import winsound  # Windows 内置音频模块
except ImportError:
    winsound = None

try:
    import pystray
except ImportError:
    pystray = None

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
    ImageDraw = None


APP_NAME = "焕眼小插件"
WORK_SECONDS = 20 * 60         # 20 分钟（1200 秒）
SNOOZE_SECONDS = 5 * 60        # 5 分钟（300 秒）
AUTO_REMIND_SECONDS = 5 * 60   # 提醒未响应 5 分钟后自动重新提醒（300 秒）
RELAX_SECONDS = 20             # 20 秒
CHIME_TOTAL_MS = 1600          # 三声柔和风铃时长（毫秒）
FINISH_POPUP_MS = 3000         # 隐藏状态下休息结束弹出后自动再隐藏延迟（3 秒）
TICK_INTERVAL_MS = 200         # 刷新间隔（基于单调时钟，不依赖定时器累加）

# 护眼低饱和鼠尾草绿与暖米白配色
PALETTE = {
    "surface": "#FBFCF9",
    "surface_border": "#CDD9CC",
    "surface_border_warm": "#E2C49A",
    "surface_muted": "#EBF0E8",
    "surface_muted_hover": "#DFE7DC",
    "ink_primary": "#1F2E27",
    "ink_secondary": "#516359",
    "ink_muted": "#728278",
    "accent": "#3D6B56",
    "accent_hover": "#325A48",
    "accent_press": "#284A3B",
    "accent_soft": "#E1ECE5",
    "accent_text_on": "#F8FBF8",
    "ring_track": "#E4EBE5",
    "ring_idle": "#A4B8AC",
    "ring_working": "#4F826A",
    "ring_warm": "#C8894C",
    "ring_relax": "#4C9171",
    "warm": "#B5773C",
    "warm_soft": "#F7EEE3",
    "relax_bg": "#E5F1E9",
    "relax_fg": "#264D3C",
    "divider": "#E2E8E0",
    "dashed": "#AFC1B4",
    "dashed_hover_bg": "#F2F7F0",
}

STATE_STYLES = {
    "idle": {
        "badge_text": "未开始工作",
        "badge_bg": PALETTE["surface_muted"],
        "badge_fg": PALETTE["ink_secondary"],
        "ring_color": PALETTE["ring_idle"],
        "caption": "准备就绪，开始专注",
    },
    "working": {
        "badge_text": "工作中",
        "badge_bg": PALETTE["accent_soft"],
        "badge_fg": PALETTE["accent"],
        "ring_color": PALETTE["ring_working"],
        "caption": "专注中 · 可点右上角隐藏",
    },
    "snoozed": {
        "badge_text": "暂缓提醒中",
        "badge_bg": PALETTE["warm_soft"],
        "badge_fg": PALETTE["warm"],
        "ring_color": PALETTE["ring_warm"],
        "caption": "5分钟后再次弹出提醒",
    },
    "reminding": {
        "badge_text": "该休息啦",
        "badge_bg": PALETTE["warm_soft"],
        "badge_fg": PALETTE["warm"],
        "ring_color": PALETTE["ring_warm"],
        "caption": "未操作将在05:00后重提",
    },
    "relaxing": {
        "badge_text": "放松眼睛中",
        "badge_bg": "#D8ECE0",
        "badge_fg": "#2D624C",
        "ring_color": PALETTE["ring_relax"],
        "caption": "舒缓呼吸，放松眼肌",
    },
    "finishing": {
        "badge_text": "放松完成",
        "badge_bg": "#D8ECE0",
        "badge_fg": "#2D624C",
        "ring_color": PALETTE["ring_relax"],
        "caption": "即将开始下一轮专注",
    },
}


def enable_high_dpi_awareness() -> None:
    """在 Windows 高分屏（125%/150%/200%）下启用清晰渲染。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def detect_dpi_scale(root: tk.Tk) -> float:
    """检测当前屏幕 DPI 缩放比例（96 DPI = 1.0，144 DPI = 1.5，192 DPI = 2.0）。"""
    if sys.platform == "win32":
        try:
            dpi = ctypes.windll.user32.GetDpiForSystem()
            if dpi and dpi > 0:
                return max(1.0, min(3.0, dpi / 96.0))
        except Exception:
            pass
    try:
        dpi = float(root.winfo_fpixels("1i"))
        if dpi > 0:
            return max(1.0, min(3.0, dpi / 96.0))
    except Exception:
        pass
    return 1.0


def resource_path(filename: str) -> str:
    """兼容直接运行与 PyInstaller 单文件解包路径。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, filename)


def get_work_area(root: tk.Tk) -> tuple[int, int, int, int]:
    """返回屏幕可用工作区 (left, top, right, bottom)，避开 Windows 任务栏。"""
    if sys.platform == "win32":
        try:
            class RECT(ctypes.Structure):
                _fields_ = [
                    ("left", ctypes.c_long),
                    ("top", ctypes.c_long),
                    ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long),
                ]

            rect = RECT()
            SPI_GETWORKAREA = 0x0030
            ok = ctypes.windll.user32.SystemParametersInfoW(
                SPI_GETWORKAREA, 0, ctypes.byref(rect), 0
            )
            if ok and rect.right > rect.left and rect.bottom > rect.top:
                return rect.left, rect.top, rect.right, rect.bottom
        except Exception:
            pass

    sw = max(640, root.winfo_screenwidth())
    sh = max(480, root.winfo_screenheight())
    bottom_margin = 48 if sys.platform == "darwin" else 40
    return 0, 0, sw, sh - bottom_margin


def pick_font_family(root: tk.Tk) -> str:
    """自动选择系统上最清晰的中文字体。"""
    available = set(tkfont.families(root))
    candidates = (
        "Microsoft YaHei UI",
        "Microsoft YaHei",
        "PingFang SC",
        "Hiragino Sans GB",
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "WenQuanYi Zen Hei",
        "WenQuanYi Micro Hei",
        "Segoe UI",
    )
    for name in candidates:
        if name in available:
            return name
    return "TkDefaultFont"


def format_mmss(total_seconds: float) -> str:
    safe_sec = max(0, math.ceil(total_seconds))
    minutes, seconds = divmod(safe_sec, 60)
    return f"{minutes:02d}:{seconds:02d}"


def build_gentle_chime_wav() -> bytes:
    """
    在内存中实时合成柔和的三音风铃（C5 -> E5 -> G5），输出通用 44100Hz 16-bit 立体声 PCM WAV。
    前置 150ms 静音缓冲，避免蓝牙耳机/USB 声卡刚唤醒时吞掉第一声提示音。
    """
    sample_rate = 44100
    lead_in_sec = 0.15
    total_duration = 1.55
    total_frames = int(sample_rate * total_duration)

    notes = (
        (523.25, lead_in_sec + 0.00, 0.52, 0.62),  # C5
        (659.25, lead_in_sec + 0.28, 0.56, 0.64),  # E5
        (783.99, lead_in_sec + 0.56, 0.78, 0.66),  # G5
    )

    samples = [0.0] * total_frames
    for freq, start_sec, dur_sec, peak in notes:
        start_idx = int(start_sec * sample_rate)
        dur_frames = int(dur_sec * sample_rate)
        attack_frames = max(1, int(0.025 * sample_rate))
        for i in range(dur_frames):
            pos = start_idx + i
            if pos >= total_frames:
                break
            t = i / sample_rate
            if i < attack_frames:
                env = i / attack_frames
            else:
                decay_t = (i - attack_frames) / max(1, dur_frames - attack_frames)
                env = math.exp(-4.2 * decay_t)
            val = (
                math.sin(2.0 * math.pi * freq * t) * 0.90
                + math.sin(2.0 * math.pi * freq * 2.0 * t) * 0.10
            )
            samples[pos] += val * env * peak

    pcm_data = bytearray()
    for s in samples:
        clamped = max(-0.98, min(0.98, s))
        sample_i16 = int(clamped * 32767)
        # 立体声双声道（L + R）兼容全部 Windows 扬声器 / 耳机 / 蓝牙设备
        pcm_data.extend(struct.pack("<hh", sample_i16, sample_i16))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm_data))
    return buf.getvalue()


def create_tray_icon_image():
    """加载或实时绘制系统托盘护眼图标（64x64 RGBA）。"""
    if Image is None:
        return None
    ico_file = resource_path("huanyan_icon.ico")
    if os.path.isfile(ico_file):
        try:
            return Image.open(ico_file).convert("RGBA")
        except Exception:
            pass

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([4, 4, size - 4, size - 4], radius=16, fill=(61, 107, 86, 255))
    cx, cy = size / 2, size / 2
    pts = []
    for i in range(60):
        a = 2.0 * math.pi * i / 60
        x = cx + 19 * math.cos(a)
        y = cy + 12 * math.sin(a) * (0.45 + 0.55 * abs(math.sin(a)))
        pts.append((x, y))
    pts.append(pts[0])
    draw.line(pts, fill=(248, 251, 248, 255), width=4)
    draw.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=(248, 251, 248, 255))
    return img


class ChimePlayer:
    """跨平台非阻塞提示音播放器（后台线程同步播放 + 多级 Windows 兜底）。"""

    def __init__(self, root: tk.Tk) -> None:
        self._root = root
        self._wav_bytes = build_gentle_chime_wav()
        self._wav_path: str | None = None
        self._play_lock = threading.Lock()
        self._prepare_wav_file()

    def _prepare_wav_file(self) -> None:
        try:
            fd, path = tempfile.mkstemp(prefix="huanyan_chime_", suffix=".wav")
            with os.fdopen(fd, "wb") as f:
                f.write(self._wav_bytes)
            self._wav_path = path
        except Exception:
            self._wav_path = None

    def play(self) -> None:
        """在后台线程播放提示音，避免阻塞界面，也避免 WinMM SND_ASYNC 静默丢音。"""
        threading.Thread(target=self._play_worker, daemon=True).start()

    def _play_worker(self) -> None:
        if not self._play_lock.acquire(blocking=False):
            return
        try:
            if sys.platform == "win32" and winsound is not None:
                # 方式 1：后台线程同步内存播放（彻底规避中文用户名路径问题与 SND_ASYNC 静默丢音）
                try:
                    winsound.PlaySound(
                        self._wav_bytes,
                        winsound.SND_MEMORY | winsound.SND_NODEFAULT,
                    )
                    return
                except Exception:
                    pass
                # 方式 2：本地 WAV 文件同步播放
                if self._wav_path and os.path.isfile(self._wav_path):
                    try:
                        winsound.PlaySound(
                            self._wav_path,
                            winsound.SND_FILENAME | winsound.SND_NODEFAULT,
                        )
                        return
                    except Exception:
                        pass
                # 方式 3：winsound.Beep 双音提示（绕过 WAV 播放路径）
                try:
                    winsound.Beep(523, 200)
                    winsound.Beep(659, 320)
                    return
                except Exception:
                    pass
                # 方式 4：Windows 系统提示音兜底
                try:
                    winsound.MessageBeep(winsound.MB_ICONASTERISK)
                    return
                except Exception:
                    pass

            players = (
                (["afplay"], "darwin"),
                (["paplay"], "linux"),
                (["aplay", "-q"], "linux"),
            )
            if self._wav_path and os.path.isfile(self._wav_path):
                for cmd, target_os in players:
                    if sys.platform != target_os:
                        continue
                    try:
                        subprocess.run(
                            [*cmd, self._wav_path],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=5,
                            check=False,
                        )
                        return
                    except Exception:
                        continue

            try:
                self._root.after(0, self._root.bell)
            except Exception:
                pass
        finally:
            self._play_lock.release()

    def cleanup(self) -> None:
        if self._wav_path and os.path.exists(self._wav_path):
            try:
                os.remove(self._wav_path)
            except Exception:
                pass
        self._wav_path = None


class SystemTrayManager:
    """系统托盘图标与右键菜单管理器（任务栏右下角隐藏图标处右键退出）。"""

    def __init__(
        self,
        root: tk.Tk,
        *,
        on_show,
        on_hide,
        on_toggle_work,
        on_quit,
        is_working_fn,
    ) -> None:
        self._root = root
        self._on_show = on_show
        self._on_hide = on_hide
        self._on_toggle_work = on_toggle_work
        self._on_quit = on_quit
        self._is_working_fn = is_working_fn
        self._icon = None
        self.available = False

    def start(self) -> bool:
        if pystray is None or Image is None:
            return False
        img = create_tray_icon_image()
        if img is None:
            return False

        def call_ui(fn):
            def _handler(_icon, _item=None):
                try:
                    self._root.after(0, fn)
                except Exception:
                    pass
            return _handler

        menu = pystray.Menu(
            pystray.MenuItem("显示悬浮窗", call_ui(self._on_show), default=True),
            pystray.MenuItem("隐藏悬浮窗", call_ui(self._on_hide)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda _item: "结束工作" if self._is_working_fn() else "开始工作",
                call_ui(self._on_toggle_work),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出焕眼小插件", call_ui(self._on_quit)),
        )

        try:
            self._icon = pystray.Icon("huanyan_plugin", img, APP_NAME, menu)
            self._icon.run_detached()
            self.available = True
            return True
        except Exception:
            self._icon = None
            self.available = False
            return False

    def update_tooltip(self, text: str) -> None:
        if self._icon is not None and self.available:
            try:
                self._icon.title = text
            except Exception:
                pass

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
        self.available = False


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    radius: float,
    *,
    fill: str = "",
    outline: str = "",
    width: float = 1.0,
    dash: tuple[int, ...] | None = None,
    tags: str | tuple[str, ...] = (),
) -> None:
    """使用精确圆弧与重叠圆角绘制平滑圆角矩形，无 1px 缝隙或长边起伏。"""
    r = max(0.0, min(radius, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    d = r * 2.0

    if fill:
        fill_kw = {"fill": fill, "outline": "", "tags": tags}
        canvas.create_rectangle(x1 + r, y1, x2 - r, y2, **fill_kw)
        canvas.create_rectangle(x1, y1 + r, x2, y2 - r, **fill_kw)
        if r > 0:
            canvas.create_oval(x1, y1, x1 + d, y1 + d, **fill_kw)
            canvas.create_oval(x2 - d, y1, x2, y1 + d, **fill_kw)
            canvas.create_oval(x2 - d, y2 - d, x2, y2, **fill_kw)
            canvas.create_oval(x1, y2 - d, x1 + d, y2, **fill_kw)

    if outline:
        line_kw = {"fill": outline, "width": width, "tags": tags}
        arc_kw = {"outline": outline, "width": width, "style": tk.ARC, "tags": tags}
        if dash:
            line_kw["dash"] = dash
            arc_kw["dash"] = dash
        canvas.create_line(x1 + r, y1, x2 - r, y1, **line_kw)
        canvas.create_line(x2, y1 + r, x2, y2 - r, **line_kw)
        canvas.create_line(x1 + r, y2, x2 - r, y2, **line_kw)
        canvas.create_line(x1, y1 + r, x1, y2 - r, **line_kw)
        if r > 0:
            canvas.create_arc(x1, y1, x1 + d, y1 + d, start=90, extent=90, **arc_kw)
            canvas.create_arc(x2 - d, y1, x2, y1 + d, start=0, extent=90, **arc_kw)
            canvas.create_arc(x2 - d, y2 - d, x2, y2, start=270, extent=90, **arc_kw)
            canvas.create_arc(x1, y2 - d, x1 + d, y2, start=180, extent=90, **arc_kw)


def draw_eye_icon(
    canvas: tk.Canvas,
    cx: float,
    cy: float,
    scale: float,
    color: str,
    width: float = 1.7,
) -> None:
    """绘制简洁柔和的眼睛图标。"""
    w = 10.6 * scale
    h = 7.0 * scale
    canvas.create_line(
        cx - w, cy,
        cx - w * 0.45, cy - h,
        cx + w * 0.45, cy - h,
        cx + w, cy,
        smooth=True,
        fill=color,
        width=width,
        capstyle=tk.ROUND,
    )
    canvas.create_line(
        cx - w, cy,
        cx - w * 0.45, cy + h,
        cx + w * 0.45, cy + h,
        cx + w, cy,
        smooth=True,
        fill=color,
        width=width,
        capstyle=tk.ROUND,
    )
    ir = 2.7 * scale
    canvas.create_oval(cx - ir, cy - ir, cx + ir, cy + ir, fill=color, outline="")


class PillButton(tk.Canvas):
    """自定义圆角胶囊按钮。"""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command,
        *,
        width: int = 136,
        height: int = 38,
        bg_outer: str = PALETTE["surface"],
        fill: str = PALETTE["accent"],
        hover_fill: str = PALETTE["accent_hover"],
        press_fill: str = PALETTE["accent_press"],
        text_color: str = PALETTE["accent_text_on"],
        border_color: str = "",
        border_width: float = 1.2,
        dash: tuple[int, ...] | None = None,
        font_tuple: tuple = ("TkDefaultFont", -14, "bold"),
        radius: float | None = None,
    ) -> None:
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=bg_outer,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._text = text
        self._command = command
        self._width = width
        self._height = height
        self._fill = fill
        self._hover_fill = hover_fill
        self._press_fill = press_fill
        self._text_color = text_color
        self._border_color = border_color
        self._border_width = border_width
        self._dash = dash
        self._font_tuple = font_tuple
        self._radius = radius if radius is not None else height / 2.0
        self._hovered = False
        self._pressed = False
        self._enabled = True

        self._render()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)

    def _current_fill(self) -> str:
        if not self._enabled:
            return PALETTE["surface_muted"]
        if self._pressed:
            return self._press_fill
        if self._hovered:
            return self._hover_fill
        return self._fill

    def _render(self) -> None:
        self.delete("all")
        pad = 1.5
        outline = self._border_color if self._border_color else self._current_fill()
        draw_rounded_rect(
            self,
            pad,
            pad,
            self._width - pad,
            self._height - pad,
            self._radius,
            fill=self._current_fill(),
            outline=outline,
            width=self._border_width if self._border_color else 1.0,
            dash=self._dash,
        )
        fg = self._text_color if self._enabled else PALETTE["ink_muted"]
        self.create_text(
            self._width / 2.0,
            self._height / 2.0,
            text=self._text,
            fill=fg,
            font=self._font_tuple,
        )

    def _on_enter(self, _event=None) -> None:
        if not self._enabled:
            return
        self._hovered = True
        self._render()

    def _on_leave(self, _event=None) -> None:
        self._hovered = False
        self._pressed = False
        self._render()

    def _on_press(self, _event=None) -> None:
        if not self._enabled:
            return
        self._pressed = True
        self._render()

    def _on_release(self, event=None) -> None:
        if not self._enabled:
            return
        was_pressed = self._pressed
        self._pressed = False
        self._render()
        if was_pressed and event is not None:
            if 0 <= event.x <= self._width and 0 <= event.y <= self._height:
                if callable(self._command):
                    self._command()


    def configure_appearance(
        self,
        *,
        text: str | None = None,
        fill: str | None = None,
        hover_fill: str | None = None,
        press_fill: str | None = None,
        text_color: str | None = None,
    ) -> None:
        if text is not None:
            self._text = text
        if fill is not None:
            self._fill = fill
        if hover_fill is not None:
            self._hover_fill = hover_fill
        if press_fill is not None:
            self._press_fill = press_fill
        if text_color is not None:
            self._text_color = text_color
        self._render()


class HuanyanDesktopApp:
    """「焕眼小插件」桌面悬浮小组件（自适应高分屏 DPI，仅保留「隐藏」，托盘右键彻底退出）。"""

    BASE_WIDGET_W = 368
    BASE_WIDGET_H = 424
    BASE_RING_SIZE = 182
    BASE_RING_WIDTH = 9
    MIN_WORK_MIN = 1
    MAX_WORK_MIN = 180
    MIN_RELAX_SEC = 1
    MAX_RELAX_SEC = 600
    MIN_SNOOZE_MIN = 1
    MAX_SNOOZE_MIN = 60

    def __init__(
        self,
        root: tk.Tk,
        *,
        enable_tray: bool = True,
        dpi_scale: float | None = None,
    ) -> None:
        self.root = root
        self.scale = dpi_scale if dpi_scale is not None else detect_dpi_scale(root)
        self.font_family = pick_font_family(root)
        self.chime = ChimePlayer(root)

        # 按实际屏幕 DPI 等比换算全部尺寸，彻底避免 Windows 125%/150%/200% 缩放下文字撑爆或按钮被裁切
        self.widget_w = self.px(self.BASE_WIDGET_W)
        self.base_widget_h = self.px(self.BASE_WIDGET_H)
        self.ring_size = self.px(self.BASE_RING_SIZE)
        self.ring_width = max(4, self.px(self.BASE_RING_WIDTH))

        # 用户可自定义的 x 分钟 / y 秒 / 暂缓分钟（默认 20 / 20 / 5）
        self.work_minutes = WORK_SECONDS // 60
        self.relax_seconds = RELAX_SECONDS
        self.snooze_minutes = SNOOZE_SECONDS // 60
        self.work_min_var = tk.StringVar(value=str(self.work_minutes))
        self.relax_sec_var = tk.StringVar(value=str(self.relax_seconds))
        self.snooze_min_var = tk.StringVar(value=str(self.snooze_minutes))

        # 状态：'idle' | 'working' | 'snoozed' | 'reminding' | 'relaxing'
        self.mode = "idle"
        self.target_end_mono: float | None = None
        self.total_duration_sec = float(self.work_minutes * 60)
        self.completed_cycles = 0
        self.remind_count = 0
        self.is_hidden = False
        self.is_muted = False
        self._was_hidden_before_reminder = False
        self._auto_rehide_end_mono: float | None = None
        self._current_h = self.base_widget_h
        self._current_border_color = PALETTE["surface_border"]
        self._saved_pos: tuple[int, int] | None = None
        self._drag_offset = (0, 0)
        self._tick_after_id: str | None = None
        self._post_chime_after_id: str | None = None
        self._last_tooltip = ""

        self._configure_root()
        self._build_ui()

        self.tray = SystemTrayManager(
            self.root,
            on_show=self.show_window,
            on_hide=self.hide_to_tray,
            on_toggle_work=self._tray_toggle_work,
            on_quit=self.quit_app,
            is_working_fn=lambda: self.mode != "idle",
        )
        if enable_tray:
            self.tray.start()

        self.enter_idle_state()
        # 拦截系统关闭事件（如 Alt+F4），改为隐藏而不是直接退出；彻底退出走托盘右键菜单
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

    def px(self, value: float) -> int:
        """按屏幕 DPI 缩放比例换算像素值。"""
        return max(1, int(round(value * self.scale)))

    def font(self, base_px: float, weight: str = "normal") -> tuple:
        """使用负像素字号，确保在 Windows/macOS/Linux 任意 DPI 下字号与控件比例完全一致。"""
        size_px = -max(10, self.px(base_px))
        if weight == "bold":
            return (self.font_family, size_px, "bold")
        return (self.font_family, size_px)

    def _configure_root(self) -> None:
        self.root.title(APP_NAME)
        self.root.overrideredirect(True)
        self.root.configure(bg=PALETTE["surface"])
        self.root.attributes("-topmost", True)
        try:
            self.root.attributes("-alpha", 0.98)
        except Exception:
            pass
        self._position_widget(self.base_widget_h, use_saved=False)

    def _position_widget(self, height: int, *, use_saved: bool = True) -> None:
        left, top, right, bottom = get_work_area(self.root)
        margin = self.px(22)
        pad_edge = self.px(8)
        if use_saved and self._saved_pos is not None:
            sx, sy = self._saved_pos
            x = max(left + pad_edge, min(sx, right - self.widget_w - pad_edge))
            y = max(top + pad_edge, min(sy, bottom - height - pad_edge))
        else:
            x = max(left + pad_edge, right - self.widget_w - margin)
            y = max(top + pad_edge, bottom - height - margin)
        self._current_h = height
        self.root.geometry(f"{self.widget_w}x{height}+{x}+{y}")

    def _start_drag(self, event) -> None:
        self._drag_offset = (
            event.x_root - self.root.winfo_x(),
            event.y_root - self.root.winfo_y(),
        )

    def _do_drag(self, event) -> None:
        nx = event.x_root - self._drag_offset[0]
        ny = event.y_root - self._drag_offset[1]
        self._saved_pos = (nx, ny)
        self.root.geometry(f"+{nx}+{ny}")

    def _bind_drag(self, widget: tk.Misc) -> None:
        widget.bind("<ButtonPress-1>", self._start_drag)
        widget.bind("<B1-Motion>", self._do_drag)

    @staticmethod
    def _validate_digits(proposed: str) -> bool:
        return proposed == "" or (proposed.isdigit() and len(proposed) <= 3)

    def _sync_config_from_inputs(self, *, write_back: bool = True) -> None:
        """解析并校验用户输入的 x（分钟）、y（秒）和暂缓分钟，并与倒计时挂钩。"""
        raw_x = self.work_min_var.get().strip()
        raw_y = self.relax_sec_var.get().strip()
        raw_s = self.snooze_min_var.get().strip()

        if raw_x.isdigit():
            x_val = max(self.MIN_WORK_MIN, min(self.MAX_WORK_MIN, int(raw_x)))
        else:
            x_val = WORK_SECONDS // 60

        if raw_y.isdigit():
            y_val = max(self.MIN_RELAX_SEC, min(self.MAX_RELAX_SEC, int(raw_y)))
        else:
            y_val = RELAX_SECONDS

        if raw_s.isdigit():
            s_val = max(self.MIN_SNOOZE_MIN, min(self.MAX_SNOOZE_MIN, int(raw_s)))
        else:
            s_val = SNOOZE_SECONDS // 60

        self.work_minutes = x_val
        self.relax_seconds = y_val
        self.snooze_minutes = s_val

        if write_back:
            if raw_x != str(x_val):
                self.work_min_var.set(str(x_val))
            if raw_y != str(y_val):
                self.relax_sec_var.set(str(y_val))
            if raw_s != str(s_val):
                self.snooze_min_var.set(str(s_val))

    def _on_work_min_typing(self, *_args) -> None:
        raw_x = self.work_min_var.get().strip()
        if raw_x.isdigit():
            val = max(self.MIN_WORK_MIN, min(self.MAX_WORK_MIN, int(raw_x)))
            self.work_minutes = val
            if self.mode == "idle":
                self.total_duration_sec = float(val * 60)
                self._update_ring_and_clock(self.total_duration_sec, self.total_duration_sec)

    def _on_relax_sec_typing(self, *_args) -> None:
        raw_y = self.relax_sec_var.get().strip()
        if raw_y.isdigit():
            val = max(self.MIN_RELAX_SEC, min(self.MAX_RELAX_SEC, int(raw_y)))
            self.relax_seconds = val

    def _on_snooze_min_typing(self, *_args) -> None:
        raw_s = self.snooze_min_var.get().strip()
        if raw_s.isdigit():
            val = max(self.MIN_SNOOZE_MIN, min(self.MAX_SNOOZE_MIN, int(raw_s)))
            self.snooze_minutes = val

    def _on_config_commit(self, _event=None) -> None:
        self._sync_config_from_inputs(write_back=True)
        if self.mode == "idle":
            self.total_duration_sec = float(self.work_minutes * 60)
            self._update_ring_and_clock(self.total_duration_sec, self.total_duration_sec)

    def _build_ui(self) -> None:
        self.shell_canvas = tk.Canvas(
            self.root,
            width=self.widget_w,
            height=self.base_widget_h,
            bg=PALETTE["surface"],
            highlightthickness=0,
            bd=0,
        )
        self.shell_canvas.pack(fill="both", expand=True)
        self._draw_shell_border(self.base_widget_h, PALETTE["surface_border"])

        self.inner = tk.Frame(self.shell_canvas, bg=PALETTE["surface"])
        self._inner_win_id = self.shell_canvas.create_window(
            self.widget_w / 2,
            self.base_widget_h / 2,
            window=self.inner,
            width=self.widget_w - self.px(28),
        )
        self._bind_drag(self.inner)

        # 顶部悬浮栏：左侧品牌标识 + 右侧唯一的「隐藏」按钮
        topbar = tk.Frame(self.inner, bg=PALETTE["surface"])
        topbar.pack(fill="x", pady=(self.px(2), self.px(8)))
        self._bind_drag(topbar)

        brand_left = tk.Frame(topbar, bg=PALETTE["surface"])
        brand_left.pack(side="left")
        self._bind_drag(brand_left)

        mark_size = self.px(28)
        self.brand_mark = tk.Canvas(
            brand_left,
            width=mark_size,
            height=mark_size,
            bg=PALETTE["surface"],
            highlightthickness=0,
            bd=0,
        )
        self.brand_mark.pack(side="left")
        self._paint_brand_mark(PALETTE["accent_soft"], PALETTE["accent"])
        self._bind_drag(self.brand_mark)

        title_lbl = tk.Label(
            brand_left,
            text=APP_NAME,
            bg=PALETTE["surface"],
            fg=PALETTE["ink_primary"],
            font=self.font(16, "bold"),
        )
        title_lbl.pack(side="left", padx=(self.px(8), 0))
        self._bind_drag(title_lbl)

        # 唯一的窗口控制按钮：隐藏
        self.btn_hide = PillButton(
            topbar,
            text="隐藏",
            command=self.hide_to_tray,
            width=self.px(56),
            height=self.px(26),
            bg_outer=PALETTE["surface"],
            fill=PALETTE["surface_muted"],
            hover_fill=PALETTE["surface_muted_hover"],
            press_fill="#D2DCD0",
            text_color=PALETTE["ink_secondary"],
            font_tuple=self.font(12),
        )
        self.btn_hide.pack(side="right")

        # 状态徽章
        self.status_badge = tk.Label(
            self.inner,
            text="未开始工作",
            bg=PALETTE["surface_muted"],
            fg=PALETTE["ink_secondary"],
            font=self.font(12, "bold"),
            padx=self.px(12),
            pady=self.px(3),
        )
        self.status_badge.pack(pady=(0, self.px(8)))
        self._bind_drag(self.status_badge)

        # 自定义护眼节奏输入条（位于倒计时圆圈正上方）：每隔 x 分钟远眺 20 米以外 y 秒
        cfg_bar = tk.Frame(self.inner, bg=PALETTE["surface_muted"], padx=self.px(10), pady=self.px(5))
        cfg_bar.pack(pady=(0, self.px(10)))
        self._bind_drag(cfg_bar)

        vcmd = (self.root.register(self._validate_digits), "%P")
        lbl_kw = {
            "bg": PALETTE["surface_muted"],
            "fg": PALETTE["ink_secondary"],
            "font": self.font(12),
        }
        entry_kw = {
            "width": 3,
            "justify": "center",
            "bg": "#FFFFFF",
            "fg": PALETTE["ink_primary"],
            "insertbackground": PALETTE["accent"],
            "font": self.font(12, "bold"),
            "relief": "flat",
            "bd": 0,
            "highlightthickness": max(1, self.px(1)),
            "highlightbackground": PALETTE["surface_border"],
            "highlightcolor": PALETTE["accent"],
            "validate": "key",
            "validatecommand": vcmd,
        }

        tk.Label(cfg_bar, text="每隔", **lbl_kw).pack(side="left")
        self.entry_work_min = tk.Entry(cfg_bar, textvariable=self.work_min_var, **entry_kw)
        self.entry_work_min.pack(side="left", padx=self.px(4), ipady=self.px(1))
        tk.Label(cfg_bar, text="分钟远眺20米以外", **lbl_kw).pack(side="left")
        self.entry_relax_sec = tk.Entry(cfg_bar, textvariable=self.relax_sec_var, **entry_kw)
        self.entry_relax_sec.pack(side="left", padx=self.px(4), ipady=self.px(1))
        tk.Label(cfg_bar, text="秒", **lbl_kw).pack(side="left")

        self.work_min_var.trace_add("write", self._on_work_min_typing)
        self.relax_sec_var.trace_add("write", self._on_relax_sec_typing)
        for entry in (self.entry_work_min, self.entry_relax_sec):
            entry.bind("<FocusOut>", self._on_config_commit)
            entry.bind("<Return>", self._on_config_commit)

        # 圆形进度环 + 倒计时
        self.ring_canvas = tk.Canvas(
            self.inner,
            width=self.ring_size,
            height=self.ring_size,
            bg=PALETTE["surface"],
            highlightthickness=0,
            bd=0,
        )
        self.ring_canvas.pack()
        self._bind_drag(self.ring_canvas)

        pad = self.ring_width / 2 + self.px(7)
        self._ring_box = (pad, pad, self.ring_size - pad, self.ring_size - pad)
        self.ring_canvas.create_oval(
            *self._ring_box,
            outline=PALETTE["ring_track"],
            width=self.ring_width,
        )
        self.ring_arc_id = self.ring_canvas.create_arc(
            *self._ring_box,
            start=90,
            extent=359.99,
            style=tk.ARC,
            outline=PALETTE["ring_idle"],
            width=self.ring_width,
        )
        self.countdown_text_id = self.ring_canvas.create_text(
            self.ring_size / 2,
            self.ring_size / 2 - self.px(10),
            text="20:00",
            fill=PALETTE["ink_primary"],
            font=self.font(36, "bold"),
        )
        self.caption_text_id = self.ring_canvas.create_text(
            self.ring_size / 2,
            self.ring_size / 2 + self.px(24),
            text="准备就绪，开始专注",
            fill=PALETTE["ink_muted"],
            font=self.font(11),
        )

        # 提示横幅（提醒态 / 放松态显示，其余隐藏）
        self.notice_banner = tk.Label(
            self.inner,
            text="",
            bg=PALETTE["warm_soft"],
            fg=PALETTE["warm"],
            font=self.font(12.5, "bold"),
            padx=self.px(10),
            pady=self.px(7),
            justify="center",
            wraplength=self.widget_w - self.px(48),
        )

        # 主操作区（根据状态切换：开始工作 / 结束工作 / 暂缓+开始休息）
        self.actions_box = tk.Frame(self.inner, bg=PALETTE["surface"])
        self.actions_box.pack(pady=(self.px(12), 0))

        self.btn_start = PillButton(
            self.actions_box,
            text="开始工作",
            command=self.start_work_timer,
            width=self.px(148),
            height=self.px(40),
            bg_outer=PALETTE["surface"],
            fill=PALETTE["accent"],
            hover_fill=PALETTE["accent_hover"],
            press_fill=PALETTE["accent_press"],
            text_color=PALETTE["accent_text_on"],
            font_tuple=self.font(14.5, "bold"),
        )
        self.btn_stop = PillButton(
            self.actions_box,
            text="结束工作",
            command=self.enter_idle_state,
            width=self.px(148),
            height=self.px(40),
            bg_outer=PALETTE["surface"],
            fill=PALETTE["surface_muted"],
            hover_fill=PALETTE["surface_muted_hover"],
            press_fill="#D2DCD0",
            text_color=PALETTE["ink_primary"],
            border_color=PALETTE["surface_border"],
            border_width=max(1.0, self.scale),
            font_tuple=self.font(14.5),
        )

        # 提醒状态操作区：「暂缓 [5] 分钟」 + 「开始休息」
        self.remind_btns_box = tk.Frame(self.actions_box, bg=PALETTE["surface"])

        snooze_group = tk.Frame(
            self.remind_btns_box,
            bg=PALETTE["surface_muted"],
            padx=self.px(6),
            pady=self.px(4),
        )
        snooze_group.pack(side="left", padx=(0, self.px(12)))

        self.btn_snooze = PillButton(
            snooze_group,
            text="暂缓",
            command=self.start_snooze_timer,
            width=self.px(62),
            height=self.px(30),
            bg_outer=PALETTE["surface_muted"],
            fill="#FFFFFF",
            hover_fill=PALETTE["surface_muted_hover"],
            press_fill="#D2DCD0",
            text_color=PALETTE["ink_primary"],
            border_color=PALETTE["surface_border"],
            border_width=max(1.0, self.scale),
            font_tuple=self.font(12.5, "bold"),
        )
        self.btn_snooze.pack(side="left")

        self.entry_snooze_min = tk.Entry(
            snooze_group,
            textvariable=self.snooze_min_var,
            width=3,
            justify="center",
            bg="#FFFFFF",
            fg=PALETTE["ink_primary"],
            insertbackground=PALETTE["accent"],
            font=self.font(12.5, "bold"),
            relief="flat",
            bd=0,
            highlightthickness=max(1, self.px(1)),
            highlightbackground=PALETTE["surface_border"],
            highlightcolor=PALETTE["accent"],
            validate="key",
            validatecommand=vcmd,
        )
        self.entry_snooze_min.pack(side="left", padx=(self.px(6), self.px(3)), ipady=self.px(2))

        tk.Label(
            snooze_group,
            text="分钟",
            bg=PALETTE["surface_muted"],
            fg=PALETTE["ink_secondary"],
            font=self.font(12),
        ).pack(side="left", padx=(0, self.px(2)))

        self.snooze_min_var.trace_add("write", self._on_snooze_min_typing)
        self.entry_snooze_min.bind("<FocusOut>", self._on_config_commit)
        self.entry_snooze_min.bind("<Return>", self._on_config_commit)

        self.btn_relax = PillButton(
            self.remind_btns_box,
            text="开始休息",
            command=self.start_relax_timer,
            width=self.px(116),
            height=self.px(38),
            bg_outer=PALETTE["surface"],
            fill=PALETTE["accent"],
            hover_fill=PALETTE["accent_hover"],
            press_fill=PALETTE["accent_press"],
            text_color=PALETTE["accent_text_on"],
            font_tuple=self.font(13.5, "bold"),
        )
        self.btn_relax.pack(side="left")

        # 分割线与底栏（自然垂直顺序排列，配合自适应高度，绝不会遮挡或裁切任何按钮）
        divider = tk.Frame(self.inner, bg=PALETTE["divider"], height=max(1, self.px(1)))
        divider.pack(fill="x", pady=(self.px(14), self.px(10)))

        footer = tk.Frame(self.inner, bg=PALETTE["surface"])
        footer.pack(fill="x", pady=(0, self.px(2)))
        self._bind_drag(footer)

        self.meta_var = tk.StringVar(value="今日已完成 0 轮")
        self.meta_label = tk.Label(
            footer,
            textvariable=self.meta_var,
            bg=PALETTE["surface"],
            fg=PALETTE["ink_muted"],
            font=self.font(11),
        )
        self.meta_label.pack(side="left")
        self._bind_drag(self.meta_label)

        self.btn_mute = PillButton(
            footer,
            text="声音: 开",
            command=self.toggle_mute,
            width=self.px(74),
            height=self.px(25),
            bg_outer=PALETTE["surface"],
            fill=PALETTE["accent_soft"],
            hover_fill="#D2E4D9",
            press_fill="#C2DACB",
            text_color=PALETTE["accent"],
            font_tuple=self.font(11, "bold"),
        )
        self.btn_mute.pack(side="right")

        self.btn_stop_inline = PillButton(
            footer,
            text="结束工作",
            command=self.enter_idle_state,
            width=self.px(76),
            height=self.px(25),
            bg_outer=PALETTE["surface"],
            fill=PALETTE["surface_muted"],
            hover_fill=PALETTE["surface_muted_hover"],
            press_fill="#D2DCD0",
            text_color=PALETTE["ink_secondary"],
            font_tuple=self.font(11),
        )

    def _draw_shell_border(self, height: int, border_color: str) -> None:
        self._current_border_color = border_color
        self.shell_canvas.configure(height=height)
        self.shell_canvas.delete("shell_bg")
        draw_rounded_rect(
            self.shell_canvas,
            1,
            1,
            self.widget_w - 1.5,
            height - 1.5,
            self.px(14),
            fill=PALETTE["surface"],
            outline=border_color,
            width=max(1.2, 1.4 * self.scale),
            tags="shell_bg",
        )
        self.shell_canvas.tag_lower("shell_bg")

    def _paint_brand_mark(self, bg_color: str, fg_color: str) -> None:
        size = self.px(28)
        self.brand_mark.delete("all")
        draw_rounded_rect(
            self.brand_mark,
            0,
            0,
            size - 1,
            size - 1,
            self.px(8),
            fill=bg_color,
            outline="",
        )
        draw_eye_icon(
            self.brand_mark,
            size / 2.0,
            size / 2.0,
            0.78 * self.scale,
            fg_color,
            width=max(1.4, 1.6 * self.scale),
        )

    def _fit_widget_height(self, border_color: str) -> None:
        """根据内容实际所需高度动态调整悬浮窗高度，确保所有按钮在任何 DPI 下都完整可见。"""
        self.inner.update_idletasks()
        needed_h = self.inner.winfo_reqheight() + self.px(24)
        target_h = max(self.base_widget_h, needed_h)
        if target_h != self._current_h:
            self._position_widget(target_h, use_saved=True)
            self.shell_canvas.coords(self._inner_win_id, self.widget_w / 2, target_h / 2)
        self._draw_shell_border(target_h, border_color)

    # --- 显示 / 隐藏 / 托盘交互 ---

    def hide_to_tray(self) -> None:
        """隐藏桌面悬浮窗到系统托盘（倒计时在后台继续运行）。"""
        if not self.is_hidden:
            try:
                self._saved_pos = (self.root.winfo_x(), self.root.winfo_y())
            except Exception:
                pass
        self.is_hidden = True
        self.root.withdraw()

    def show_window(self, *, snap_corner: bool = False) -> None:
        """显示并置顶悬浮窗（倒计时到达或从托盘点击时调用）。"""
        self.is_hidden = False
        self._position_widget(self._current_h, use_saved=not snap_corner)
        try:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            self.root.lift()
        except Exception:
            pass

    def _tray_toggle_work(self) -> None:
        if self.mode == "idle":
            self.start_work_timer()
        else:
            self.enter_idle_state()

    def quit_app(self) -> None:
        """彻底退出程序（由系统托盘右键菜单触发）。"""
        self._clear_timers()
        self.tray.stop()
        self.chime.cleanup()
        try:
            self.root.destroy()
        except Exception:
            pass

    def toggle_mute(self) -> None:
        """切换静音 / 开启提示音。"""
        self.is_muted = not self.is_muted
        if self.is_muted:
            self.btn_mute.configure_appearance(
                text="已静音",
                fill=PALETTE["warm_soft"],
                hover_fill="#F0E2CF",
                press_fill="#E7D4BC",
                text_color=PALETTE["warm"],
            )
        else:
            self.btn_mute.configure_appearance(
                text="声音: 开",
                fill=PALETTE["accent_soft"],
                hover_fill="#D2E4D9",
                press_fill="#C2DACB",
                text_color=PALETTE["accent"],
            )

    def _play_chime(self) -> None:
        if not self.is_muted:
            self.chime.play()

    # --- 状态辅助方法 ---

    def _clear_timers(self) -> None:
        self._auto_rehide_end_mono = None
        if self._tick_after_id is not None:
            try:
                self.root.after_cancel(self._tick_after_id)
            except Exception:
                pass
            self._tick_after_id = None
        if self._post_chime_after_id is not None:
            try:
                self.root.after_cancel(self._post_chime_after_id)
            except Exception:
                pass
            self._post_chime_after_id = None

    def _get_remaining_seconds(self) -> float:
        if self.target_end_mono is None:
            return self.total_duration_sec
        return max(0.0, self.target_end_mono - time.monotonic())

    def _update_meta_text(self) -> None:
        self.meta_var.set(f"今日已完成 {self.completed_cycles} 轮")

    def _apply_state_visuals(self, mode: str) -> None:
        style = STATE_STYLES[mode]
        self.status_badge.configure(
            text=style["badge_text"],
            bg=style["badge_bg"],
            fg=style["badge_fg"],
        )
        self.ring_canvas.itemconfigure(self.ring_arc_id, outline=style["ring_color"])
        self.ring_canvas.itemconfigure(self.caption_text_id, text=style["caption"])

        is_warm = mode in ("reminding", "snoozed")
        self._paint_brand_mark(
            PALETTE["warm_soft"] if is_warm else PALETTE["accent_soft"],
            PALETTE["warm"] if is_warm else PALETTE["accent"],
        )

        # 横幅
        self.notice_banner.pack_forget()
        if mode == "reminding":
            if self.remind_count > 1:
                self.notice_banner.configure(
                    text=f"{self.work_minutes}分钟到了，请放松一下眼睛\n超过5分钟未操作，已自动重新提醒",
                    bg=PALETTE["warm_soft"],
                    fg=PALETTE["warm"],
                )
            else:
                self.notice_banner.configure(
                    text=f"{self.work_minutes}分钟到了，请放松一下眼睛",
                    bg=PALETTE["warm_soft"],
                    fg=PALETTE["warm"],
                )
            self.notice_banner.pack(before=self.actions_box, fill="x", pady=(self.px(8), 0))
            self.actions_box.pack_configure(pady=(self.px(10), 0))
        elif mode == "relaxing":
            self.notice_banner.configure(
                text=f"请看向20米以外的地方，放松眼睛 {self.relax_seconds} 秒…",
                bg=PALETTE["relax_bg"],
                fg=PALETTE["relax_fg"],
            )
            self.notice_banner.pack(before=self.actions_box, fill="x", pady=(self.px(8), 0))
            self.actions_box.pack_configure(pady=(self.px(10), 0))
        elif mode == "finishing":
            self.notice_banner.configure(
                text="放松完成，即将回到下一轮专注工作",
                bg=PALETTE["relax_bg"],
                fg=PALETTE["relax_fg"],
            )
            self.notice_banner.pack(before=self.actions_box, fill="x", pady=(self.px(8), 0))
            self.actions_box.pack_configure(pady=(self.px(10), 0))
        else:
            self.actions_box.pack_configure(pady=(self.px(14), 0))

        # 主操作区与底栏按钮切换
        self.btn_start.pack_forget()
        self.btn_stop.pack_forget()
        self.remind_btns_box.pack_forget()
        self.btn_stop_inline.pack_forget()

        if mode == "idle":
            self.btn_start.pack()
        elif mode == "reminding":
            self.remind_btns_box.pack()
            self.btn_stop_inline.pack(side="right", padx=(0, self.px(8)))
        else:
            self.btn_stop.pack()

        if mode == "snoozed":
            self.ring_canvas.itemconfigure(
                self.caption_text_id,
                text=f"{self.snooze_minutes}分钟后再次弹出提醒",
            )

        border = PALETTE["surface_border_warm"] if mode == "reminding" else PALETTE["surface_border"]
        self._fit_widget_height(border)

    def _update_ring_and_clock(self, remaining_sec: float, total_sec: float) -> None:
        self.ring_canvas.itemconfigure(
            self.countdown_text_id,
            text=format_mmss(remaining_sec),
        )
        if total_sec <= 0:
            extent = 0.0
        else:
            ratio = min(1.0, max(0.0, remaining_sec / total_sec))
            extent = 359.99 if ratio >= 0.9999 else 360.0 * ratio
        self.ring_canvas.itemconfigure(self.ring_arc_id, extent=extent)

    def _sync_title_and_tray(self, remaining_sec: float) -> None:
        if self.mode == "working":
            title = f"({format_mmss(remaining_sec)}) {APP_NAME}"
            tip = f"{APP_NAME} · 工作中 {format_mmss(remaining_sec)}"
        elif self.mode == "snoozed":
            title = f"(暂缓 {format_mmss(remaining_sec)}) {APP_NAME}"
            tip = f"{APP_NAME} · 暂缓 {format_mmss(remaining_sec)}"
        elif self.mode == "reminding":
            if self.remind_count > 1:
                title = f"【第{self.remind_count}次提醒】{APP_NAME}"
                tip = f"{APP_NAME} · 第 {self.remind_count} 次护眼提醒"
            else:
                title = f"【该休息啦】{APP_NAME}"
                tip = f"{APP_NAME} · {self.work_minutes}分钟到了，请休息眼睛"
        elif self.mode == "relaxing":
            sec = max(0, math.ceil(remaining_sec))
            title = f"(休息 {sec}s) {APP_NAME}"
            tip = f"{APP_NAME} · 放松眼睛 {sec} 秒"
        elif self.mode == "finishing":
            title = f"(放松完成) {APP_NAME}"
            tip = f"{APP_NAME} · 放松完成"
        else:
            title = APP_NAME
            tip = f"{APP_NAME} · 未开始工作"

        self.root.title(title)
        if tip != self._last_tooltip:
            self._last_tooltip = tip
            self.tray.update_tooltip(tip)

    def _schedule_tick(self) -> None:
        if self._tick_after_id is not None:
            try:
                self.root.after_cancel(self._tick_after_id)
            except Exception:
                pass
        self._tick_after_id = self.root.after(TICK_INTERVAL_MS, self._handle_tick)

    # --- 核心状态流转 ---

    def enter_idle_state(self) -> None:
        self._clear_timers()
        self._sync_config_from_inputs(write_back=True)
        work_sec = float(self.work_minutes * 60)
        self.mode = "idle"
        self.remind_count = 0
        self._was_hidden_before_reminder = False
        self.target_end_mono = None
        self.total_duration_sec = work_sec
        self._apply_state_visuals("idle")
        self._update_ring_and_clock(work_sec, work_sec)
        self._update_meta_text()
        self._sync_title_and_tray(work_sec)

    def start_work_timer(self) -> None:
        self._clear_timers()
        self._sync_config_from_inputs(write_back=True)
        work_sec = float(self.work_minutes * 60)
        self.mode = "working"
        self.remind_count = 0
        self._was_hidden_before_reminder = False
        self.total_duration_sec = work_sec
        self.target_end_mono = time.monotonic() + work_sec
        self._apply_state_visuals("working")
        self._handle_tick()

    def start_snooze_timer(self) -> None:
        self._clear_timers()
        self._sync_config_from_inputs(write_back=True)
        should_rehide = self._was_hidden_before_reminder
        self._was_hidden_before_reminder = False
        snooze_sec = float(self.snooze_minutes * 60)
        self.mode = "snoozed"
        self.remind_count = 0
        self.total_duration_sec = snooze_sec
        self.target_end_mono = time.monotonic() + snooze_sec
        self._apply_state_visuals("snoozed")
        self._handle_tick()
        if should_rehide:
            self.hide_to_tray()

    def trigger_reminder(self, *, is_repeat: bool = False) -> None:
        self._clear_timers()
        self._sync_config_from_inputs(write_back=True)
        # 记录弹窗前是否处于隐藏状态；5 分钟自动重提时保留之前的隐藏标记
        if is_repeat:
            self._was_hidden_before_reminder = self._was_hidden_before_reminder or self.is_hidden
        else:
            self._was_hidden_before_reminder = self.is_hidden
        self.mode = "reminding"
        self.remind_count = self.remind_count + 1 if is_repeat else 1
        self.total_duration_sec = float(AUTO_REMIND_SECONDS)
        self.target_end_mono = time.monotonic() + AUTO_REMIND_SECONDS

        self._apply_state_visuals("reminding")
        if self.remind_count > 1:
            self.status_badge.configure(text=f"第 {self.remind_count} 次提醒")
        self._update_ring_and_clock(0.0, float(self.work_minutes * 60))

        # 无论首次到期还是 5 分钟未操作重提，均按静音开关播放提示音并置顶弹出窗口
        self._play_chime()
        self.show_window(snap_corner=False)
        self._sync_title_and_tray(AUTO_REMIND_SECONDS)
        self._handle_tick()

    def start_relax_timer(self) -> None:
        self._clear_timers()
        self._sync_config_from_inputs(write_back=True)
        should_rehide = self._was_hidden_before_reminder
        self._was_hidden_before_reminder = False
        relax_sec = float(self.relax_seconds)
        self.mode = "relaxing"
        self.remind_count = 0
        self.total_duration_sec = relax_sec
        self.target_end_mono = time.monotonic() + relax_sec
        self._apply_state_visuals("relaxing")
        self._handle_tick()
        if should_rehide:
            self.hide_to_tray()

    def finish_relaxation(self) -> None:
        self._clear_timers()
        was_hidden = self.is_hidden
        self.completed_cycles += 1
        self._update_meta_text()
        self._play_chime()

        # 1. 休息结束，若之前处于隐藏状态则先弹出窗口
        if was_hidden:
            self.show_window(snap_corner=False)

        # 2. 立即开始新一轮工作倒计时
        self.start_work_timer()

        # 3. 若之前处于隐藏状态，显示 3 秒后自动隐藏并在 3 秒后自动再次隐藏
        if was_hidden:
            self._auto_rehide_end_mono = time.monotonic() + (FINISH_POPUP_MS / 1000.0)
            self.ring_canvas.itemconfigure(
                self.caption_text_id,
                text="休息结束 · 3秒后自动隐藏",
            )
            self._post_chime_after_id = self.root.after(
                FINISH_POPUP_MS,
                self._auto_rehide_after_relax,
            )

    def _auto_rehide_after_relax(self) -> None:
        self._post_chime_after_id = None
        self._auto_rehide_end_mono = None
        if self.mode == "working":
            self.ring_canvas.itemconfigure(
                self.caption_text_id,
                text=STATE_STYLES["working"]["caption"],
            )
            self.hide_to_tray()

    def _handle_tick(self) -> None:
        self._tick_after_id = None
        if (
            self.mode not in ("working", "snoozed", "reminding", "relaxing")
            or self.target_end_mono is None
        ):
            return

        remaining = self._get_remaining_seconds()
        if remaining <= 0.0:
            if self.mode in ("working", "snoozed"):
                self.trigger_reminder(is_repeat=False)
            elif self.mode == "reminding":
                # 5 分钟内一直未点击「暂缓」或「开始休息」，自动再次弹出提醒
                self.trigger_reminder(is_repeat=True)
            elif self.mode == "relaxing":
                self.finish_relaxation()
            return

        if self.mode == "reminding":
            self.ring_canvas.itemconfigure(
                self.caption_text_id,
                text=f"未操作将在{format_mmss(remaining)}后重提",
            )
            self._sync_title_and_tray(remaining)
        else:
            self._update_ring_and_clock(remaining, self.total_duration_sec)
            self._sync_title_and_tray(remaining)
            if self.mode == "working" and self._auto_rehide_end_mono is not None:
                left_hide = max(1, math.ceil(self._auto_rehide_end_mono - time.monotonic()))
                self.ring_canvas.itemconfigure(
                    self.caption_text_id,
                    text=f"休息结束 · {left_hide}秒后自动隐藏",
                )

        self._schedule_tick()


def main() -> None:
    enable_high_dpi_awareness()
    root = tk.Tk()
    HuanyanDesktopApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
