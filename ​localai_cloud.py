python
#!/usr/bin/env python3
"""
LocalAI Code CLI — Pro Edition
------------------------------
- Smart Multi-Drive & Content-Aware File Scanner (search_files + search_content).
- Granular File Editor (edit_file: append, prepend, replace, insert_after) + Diff & /undo.
- Live Spinner (Thinking... / Ran command...) + Response Latency Telemetry.
- Themes (/theme): claude, cyber, matrix, minimal.
- Rich Terminal Output: colored Markdown, syntax-highlighted code boxes, /copy [n].
- MCP Client (stdio JSON-RPC 2.0): Roblox Studio, Filesystem, Playwright, custom.
- Screen Vision (capture_screen) + Mouse/Keyboard Automation (screen_action).
- Web Reader (web_fetch), Background Tasks (/bg), Voice/Chime Alert (/voice).
"""

import base64
import ctypes
import difflib
import fnmatch
import html
import itertools
import json
import os
import random
import re
import zipfile
import shutil
import string
import subprocess
import sys
import threading
import time
import hashlib
import http.cookies
import http.server
import secrets
import socket
import socketserver
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = Path(__file__).resolve().parent

USER_DATA_DIR = Path.home() / ".localai_cli"
USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
CHATS_DIR = USER_DATA_DIR / "chats"
CHATS_DIR.mkdir(parents=True, exist_ok=True)
WEB_CHATS_DIR = USER_DATA_DIR / "web_chats"
WEB_CHATS_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR = USER_DATA_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)
SANDBOX_DIR = USER_DATA_DIR / "sandbox"
SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
TASKS_DIR = USER_DATA_DIR / "tasks"
TASKS_DIR.mkdir(parents=True, exist_ok=True)
CUSTOM_TOOLS_DIR = USER_DATA_DIR / "custom_tools"
CUSTOM_TOOLS_DIR.mkdir(parents=True, exist_ok=True)
SERVICES_DIR = USER_DATA_DIR / "services"
SERVICES_DIR.mkdir(parents=True, exist_ok=True)
SKILLS_DIR = USER_DATA_DIR / "skills"
SKILLS_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_FILE = USER_DATA_DIR / "config.json"
MCP_CONFIG_FILE = USER_DATA_DIR / "mcp.json"
LEGACY_CONFIG_FILE = BASE_DIR / "bot_config.json"

MEMORY_FILE = USER_DATA_DIR / "memory.json"
BOT_VERSION = "19.0.0"
DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
GEMINI_FALLBACK_MODELS = ["gemini-4-hydrogen", "gemini-4-carbon", "gemini-4-neon", "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash-lite"]
API_SEMAPHORE = threading.Semaphore(2)
DEPRECATED_MODELS = {"gemini-2.5-flash", "models/gemini-2.5-flash", "gemini-4-argon", "models/gemini-4-argon", "gemini-2.5-pro", "models/gemini-2.5-pro"}

IO_LOCK = threading.Lock()
WEB_STREAM_HOOK = threading.local()
LAST_CODE_BLOCKS: list[str] = []
PENDING_IMAGE_PARTS: list[dict[str, Any]] = []
UNDO_STACK: list[tuple[Path, Path]] = []


def enable_windows_ansi() -> None:
    if sys.platform.startswith("win"):
        try:
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass


enable_windows_ansi()


THEMES = {
    "claude": {"accent": "\033[38;5;209m", "box": "\033[96m", "tag": "\033[93m"},
    "cyber":  {"accent": "\033[96m",       "box": "\033[95m", "tag": "\033[92m"},
    "matrix": {"accent": "\033[92m",       "box": "\033[32m", "tag": "\033[97m"},
    "minimal":{"accent": "\033[97m",       "box": "\033[90m", "tag": "\033[37m"},
}


class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    CORAL = "\033[38;5;209m"
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    MAGENTA = "\033[95m"
    BLUE = "\033[94m"
    GRAY = "\033[90m"
    WHITE = "\033[97m"
    CODE_BG = "\033[48;5;236m"

    @classmethod
    def apply_theme(cls, name: str) -> None:
        t = THEMES.get(name, THEMES["claude"])
        cls.CORAL = t["accent"]
        cls.CYAN = t["box"]
        cls.YELLOW = t["tag"]


class Spinner:
    def __init__(self, message: str = "Thinking...") -> None:
        self.message = message
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._spin, daemon=True)
        self._thread.start()

    def update(self, message: str) -> None:
        self.message = message

    def _spin(self) -> None:
        frames = itertools.cycle(["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"])
        while not self._stop_event.is_set():
            frame = next(frames)
            with IO_LOCK:
                sys.stdout.write(f"\r  {C.CORAL}{frame}{C.RESET} {C.GRAY}{self.message:<58}{C.RESET}")
                sys.stdout.flush()
            time.sleep(0.09)

    def stop(self, final_line: str = "") -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=0.3)
            self._thread = None
        with IO_LOCK:
            sys.stdout.write("\r" + (" " * 70) + "\r")
            if final_line:
                print(final_line)
            sys.stdout.flush()


ACTIVE_SPINNER: Spinner | None = None

SKIP_DIRS = {
    "windows", "program files", "program files (x86)", "programdata",
    "$recycle.bin", "system volume information", "appdata",
    "node_modules", ".git", "__pycache__", ".venv", "venv", "recovery",
}

ALLOWED_TEXT_EXTS = {
    ".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".ts", ".jsx", ".tsx",
    ".html", ".css", ".ini", ".cfg", ".yaml", ".yml", ".xml", ".bat", ".ps1",
    ".sql", ".sh", ".env", ".lua", ".luau",
}

DANGEROUS_SHELL_PATTERNS = (
    "format ",
    "rd /s /q c:\\",
    "rmdir /s /q c:\\",
    "del /f /s /q c:\\windows",
    "shutdown /s",
    "reg delete hklm",
)

SYSTEM_PROMPT = (
    "คุณคือ LocalAI Code CLI ผู้ช่วย AI หลักที่ควบคุมเครื่อง Windows ของผู้ใช้\n"
    "ความสามารถของคุณ:\n"
    "1. สแกนและค้นหาไฟล์อัจฉริยะ: search_files จะค้นหาหลายตำแหน่งให้อัตโนมัติ (รวม OneDrive Desktop, Public Desktop, Downloads, Documents และไดรฟ์อื่นๆ) และใช้ search_content เพื่อค้นหาข้อความภายในไฟล์ได้ด้วย\n"
    "2. แก้ไข/เติมข้อความในไฟล์: ใช้ edit_file (append, prepend, replace, insert_after) เพื่อเพิ่มหรือแก้ข้อความเฉพาะจุดในไฟล์เดิมได้ทันที หรือ write_file เพื่อสร้างไฟล์ใหม่\n"
    "3. ดูหน้าจอและควบคุมเมาส์/คีย์บอร์ด: ใช้ capture_screen ดูภาพหน้าจอจริง และ screen_action เพื่อคลิก พิมพ์ กดคีย์ลัด\n"
    "4. อ่านเว็บ (web_fetch), MCP Tools (Roblox Studio ฯลฯ), งานพื้นหลัง (run_background_task), และโคลน AI อิสระ (spawn_clone_bot)\n"
    "5. เปิดเว็บ Local AI Studio (index.html): เมื่อผู้ใช้สั่งเปิดเว็บ / เปิดเว็บ AI ให้เรียก manage_web_server(action='start', open_browser=True) ทันที (ใส่ public=True หากต้องการเข้าจากภายนอก/ที่ไหนก็ได้)\n"
    "6. Code Sandbox & งานข้ามคืน: ใช้ run_in_sandbox รันโค้ดทดสอบอย่างปลอดภัย และใช้ dispatch_overnight_task / jump_to_task เมื่อต้องทำงานข้ามคืนหรือกระโดดไปทำ task ใหม่\n"
    "7. ดึงไฟล์จากเน็ต & โคลน AI ลดภาระ: ใช้ fetch_internet_file ดึงไฟล์/ZIP/สคริปต์จาก URL มาอ่านหรือรันทันที, และใช้ delegate_parallel_clones / spawn_clone_bot แบ่งงานให้บอทลูกหลายตัวทำพร้อมกัน\n"
    "8. คำสั่งระบบ & ความจำถาวร: ใช้ system_power_or_service (restart_bot, restart_pc, shutdown_pc, sleep_pc, lock_pc, kill_process, flush_dns) และ remember_fact / recall_facts เพื่อจำข้อมูลข้ามรอบ\n"
    "9. เข้าถึงไฟล์ระบบ Windows: ใช้ inspect_system_files, read_text_file, write_file, edit_file เพื่ออ่าน/จัดการไฟล์ระบบ (เช่น System32, hosts, AppData, ProgramFiles, ProgramData, %TEMP%)\n"
    "กฎสำคัญ: ห้ามสร้างโฟลเดอร์โปรเจกต์เองจนกว่าผู้ใช้จะสั่ง ตอบภาษาไทยกระชับ ชัดเจน ใช้ Markdown code block เสมอเมื่อแสดงโค้ด"
)


# ==============================================================================
# RICH TERMINAL RENDERER & VOICE
# ==============================================================================
CODE_KEYWORDS = re.compile(
    r"\b(def|class|import|from|return|if|elif|else|for|while|try|except|with|as|"
    r"async|await|const|let|var|function|export|true|false|null|None|True|False|local|then|end)\b"
)


def highlight_code_line(line: str) -> str:
    stripped = line.lstrip()
    if stripped.startswith(("#", "//", "--", "::")):
        return f"{C.GRAY}{line}{C.RESET}"
    out = re.sub(r'("[^"]*"|\'[^\']*\')', f"{C.GREEN}\\1{C.RESET}", line)
    out = CODE_KEYWORDS.sub(f"{C.MAGENTA}\\1{C.RESET}", out)
    return out


def format_inline_md(text: str) -> str:
    text = re.sub(r"`([^`]+)`", f"{C.CODE_BG}{C.CYAN} \\1 {C.RESET}", text)
    text = re.sub(r"\*\*([^*]+)\*\*", f"{C.BOLD}{C.WHITE}\\1{C.RESET}", text)
    return text


def render_rich_output(text: str, elapsed_sec: float | None = None) -> None:
    global LAST_CODE_BLOCKS
    LAST_CODE_BLOCKS = []

    lines = text.splitlines()
    in_code = False
    code_lang = ""
    current_code: list[str] = []
    first_line = True

    def emit_prefix(line_str: str) -> None:
        nonlocal first_line
        if first_line:
            print(f"\n{C.CORAL}✻{C.RESET} {line_str}")
            first_line = False
        else:
            print(f"  {line_str}")

    for raw in lines:
        stripped = raw.strip()
        if stripped.startswith("```"):
            if not in_code:
                in_code = True
                code_lang = stripped[3:].strip() or "code"
                current_code = []
                idx = len(LAST_CODE_BLOCKS) + 1
                if first_line:
                    print()
                    first_line = False
                print(f"  {C.CYAN}╭─ {C.BOLD}{code_lang}{C.RESET}{C.GRAY} [#{idx} · /copy {idx}] ───────────────────────────────────────{C.RESET}")
            else:
                in_code = False
                LAST_CODE_BLOCKS.append("\n".join(current_code))
                print(f"  {C.CYAN}╰──────────────────────────────────────────────────────────────{C.RESET}")
            continue

        if in_code:
            current_code.append(raw)
            print(f"  {highlight_code_line(raw)}")
            continue

        if stripped.startswith("### "):
            emit_prefix(f"{C.BOLD}{C.YELLOW}{format_inline_md(stripped[4:])}{C.RESET}")
        elif stripped.startswith("## "):
            emit_prefix(f"{C.BOLD}{C.CORAL}{format_inline_md(stripped[3:])}{C.RESET}")
        elif stripped.startswith("# "):
            emit_prefix(f"{C.BOLD}{C.CORAL}{format_inline_md(stripped[2:])}{C.RESET}")
        elif stripped.startswith("> "):
            emit_prefix(f"{C.CYAN}│{C.RESET} {C.GRAY}{format_inline_md(stripped[2:])}{C.RESET}")
        elif stripped.startswith(("- ", "* ")):
            emit_prefix(f"{C.CORAL}•{C.RESET} {format_inline_md(stripped[2:])}")
        else:
            emit_prefix(format_inline_md(raw))

    if in_code and current_code:
        LAST_CODE_BLOCKS.append("\n".join(current_code))
        print(f"  {C.CYAN}╰──────────────────────────────────────────────────────────────{C.RESET}")

    if elapsed_sec is not None:
        print(f"  {C.GRAY}⏱ {elapsed_sec:.1f}s{C.RESET}")
    print()



def send_windows_notification(title: str, message: str, sound: bool = True) -> None:
    def _worker() -> None:
        try:
            sys.stdout.write("\a")
            sys.stdout.flush()
        except Exception:
            pass
        if not sys.platform.startswith("win"):
            return
        try:
            if sound:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass
        try:
            t_esc = (title or "LocalAI Code CLI").replace("'", "''")[:80]
            m_esc = (message or "AI ทำงานเสร็จเรียบร้อย").replace("'", "''").replace("\n", " ")[:220]
            ico_path = BASE_DIR / "localai.ico"
            ico_ps = f"$n.Icon = New-Object System.Drawing.Icon('{str(ico_path).replace(chr(39), chr(39)*2)}');" if ico_path.exists() else "$n.Icon = [System.Drawing.SystemIcons]::Information;"
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "Add-Type -AssemblyName System.Drawing; "
                "$n = New-Object System.Windows.Forms.NotifyIcon; "
                f"{ico_ps} "
                "$n.Visible = $true; "
                f"$n.ShowBalloonTip(5000, '{t_esc}', '{m_esc}', [System.Windows.Forms.ToolTipIcon]::Info); "
                "Start-Sleep -Seconds 5; $n.Dispose()"
            )
            subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()



def inspect_system_files(target: str = "system32", query: str = "", max_items: int = 50) -> dict[str, Any]:
    """เข้าถึงและสแกนไฟล์ระบบ Windows (windows, system32, hosts, program_files, programdata, appdata, localappdata, temp หรือ path เต็ม)"""
    folder = resolve_folder(target)
    if not folder.exists():
        return {"error": f"ไม่พบโฟลเดอร์ระบบ '{folder}'"}
    q = (query or "").strip().lower()
    items = []
    try:
        for entry in folder.iterdir():
            if q and q not in entry.name.lower():
                continue
            kind = "DIR" if entry.is_dir() else "FILE"
            sz = format_size(entry.stat().st_size) if entry.is_file() else ""
            items.append({"name": entry.name, "type": kind, "size": sz, "path": str(entry)})
            if len(items) >= max_items:
                break
        return {"folder": str(folder), "count": len(items), "items": items}
    except PermissionError:
        return {"error": f"ไม่มีสิทธิ์เข้าถึง '{folder}' (ลองรันแบบ Administrator)"}
    except Exception as exc:
        return {"error": str(exc)}


def notify_user(title: str, message: str, sound: bool = True) -> dict[str, Any]:
    send_windows_notification(title=title, message=message, sound=sound)
    return {"status": "notified", "title": title, "message": message}


def manage_windows_apps(action: str, query: str = "") -> dict[str, Any]:
    act = (action or "").strip().lower()
    if not sys.platform.startswith("win"):
        return {"error": "รองรับเฉพาะ Windows"}
    if act == "list_installed_apps":
        q = query.replace("'", "''")
        ps = (
            "Get-StartApps | "
            + (f"Where-Object {{ $_.Name -like '*{q}*' }} | " if q else "")
            + "Select-Object -First 40 Name, AppID | ConvertTo-Json -Compress"
        )
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=12, errors="replace")
        try:
            apps = json.loads(proc.stdout) if proc.stdout.strip() else []
            if isinstance(apps, dict):
                apps = [apps]
            return {"count": len(apps), "apps": apps}
        except Exception:
            return {"raw": proc.stdout[:3000]}
    if act in ("focus_window", "minimize_window", "close_window"):
        if not query:
            return {"error": "กรุณาระบุชื่อหน้าต่างใน query"}
        q = query.replace("'", "''")
        if act == "close_window":
            if not confirm_if_needed(f"ปิดหน้าต่างที่มีชื่อ '{query}'"):
                return {"status": "cancelled"}
            ps = f"Get-Process | Where-Object {{ $_.MainWindowTitle -like '*{q}*' }} | ForEach-Object {{ $_.CloseMainWindow() | Out-Null }}"
        elif act == "minimize_window":
            ps = (
                "Add-Type -Name W -Namespace N -MemberDefinition '[DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr h, int c);'; "
                f"Get-Process | Where-Object {{ $_.MainWindowTitle -like '*{q}*' }} | ForEach-Object {{ [N.W]::ShowWindow($_.MainWindowHandle, 6) | Out-Null }}"
            )
        else:
            ps = (
                "Add-Type -Name W -Namespace N -MemberDefinition '[DllImport(\"user32.dll\")] public static extern bool SetForegroundWindow(IntPtr h); [DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr h, int c);'; "
                f"Get-Process | Where-Object {{ $_.MainWindowTitle -like '*{q}*' }} | Select-Object -First 1 | ForEach-Object {{ [N.W]::ShowWindow($_.MainWindowHandle, 9) | Out-Null; [N.W]::SetForegroundWindow($_.MainWindowHandle) | Out-Null }}"
            )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=10)
        return {"status": "done", "action": act, "query": query}
    return {"error": f"ไม่รู้จัก action '{action}' (ใช้ list_installed_apps, focus_window, minimize_window, close_window)"}


def manage_schedule(action: str, task_name: str = "", command: str = "", trigger_time: str = "09:00") -> dict[str, Any]:
    act = (action or "").strip().lower()
    if not sys.platform.startswith("win"):
        return {"error": "รองรับเฉพาะ Windows"}
    if act == "list":
        proc = subprocess.run(["schtasks", "/Query", "/FO", "LIST"], capture_output=True, text=True, timeout=10, errors="replace")
        lines = [l for l in proc.stdout.splitlines() if "TaskName:" in l or "Next Run Time:" in l or "Status:" in l][:60]
        return {"tasks": "\n".join(lines)}
    if act == "create":
        if not task_name or not command:
            return {"error": "ต้องระบุ task_name และ command"}
        if not confirm_if_needed(f"สร้างตารางงาน Windows '{task_name}' เวลา {trigger_time}: {command}"):
            return {"status": "cancelled"}
        proc = subprocess.run(
            ["schtasks", "/Create", "/TN", f"LocalAI_{task_name}", "/TR", command, "/SC", "DAILY", "/ST", trigger_time, "/F"],
            capture_output=True, text=True, timeout=10, errors="replace",
        )
        return {"exit_code": proc.returncode, "output": (proc.stdout + proc.stderr).strip()}
    if act == "delete":
        if not task_name:
            return {"error": "กรุณาระบุ task_name"}
        if not confirm_if_needed(f"ลบตารางงาน Windows '{task_name}'"):
            return {"status": "cancelled"}
        proc = subprocess.run(["schtasks", "/Delete", "/TN", task_name, "/F"], capture_output=True, text=True, timeout=10, errors="replace")
        return {"exit_code": proc.returncode, "output": (proc.stdout + proc.stderr).strip()}
    return {"error": "ใช้ action: list, create, delete"}


def zip_or_unzip(action: str, source_path: str, dest_path: str = "") -> dict[str, Any]:
    act = (action or "").strip().lower()
    src_p = Path(source_path).expanduser()
    if not src_p.is_absolute() and STATE["project_dir"]:
        src_p = (STATE["project_dir"] / src_p).resolve()
    if not src_p.exists():
        return {"error": f"ไม่พบไฟล์หรือโฟลเดอร์ '{src_p}'"}
    if act == "zip":
        out_zip = Path(dest_path).expanduser() if dest_path else src_p.with_suffix(".zip")
        if out_zip.suffix.lower() != ".zip":
            out_zip = out_zip.with_suffix(".zip")
        if src_p.is_dir():
            shutil.make_archive(str(out_zip.with_suffix("")), "zip", str(src_p))
        else:
            with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.write(src_p, arcname=src_p.name)
        return {"status": "zipped", "path": str(out_zip), "size": format_size(out_zip.stat().st_size)}
    if act == "unzip":
        out_dir = Path(dest_path).expanduser() if dest_path else src_p.with_suffix("")
        out_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(src_p, "r") as zf:
            zf.extractall(out_dir)
            names = zf.namelist()
        return {"status": "unzipped", "dir": str(out_dir), "files_count": len(names), "sample": names[:25]}
    return {"error": "ใช้ action: zip หรือ unzip"}


def system_media_or_volume(action: str, steps: int = 3) -> dict[str, Any]:
    if not sys.platform.startswith("win"):
        return {"error": "รองรับเฉพาะ Windows"}
    vk_map = {
        "mute": 0xAD,
        "unmute": 0xAD,
        "volume_down": 0xAE,
        "volume_up": 0xAF,
        "next_track": 0xB0,
        "prev_track": 0xB1,
        "stop_media": 0xB2,
        "play_pause": 0xB3,
    }
    act = (action or "").strip().lower()
    if act not in vk_map:
        return {"error": f"ไม่รู้จัก action '{action}' (ใช้ mute, volume_up, volume_down, play_pause, next_track, prev_track)"}
    vk = vk_map[act]
    count = max(1, min(int(steps or 1), 20)) if act in ("volume_up", "volume_down") else 1
    for _ in range(count):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
    return {"status": "done", "action": act, "steps": count}


def speak_alert(text: str) -> None:
    if not sys.platform.startswith("win") or not STATE.get("voice_enabled"):
        return
    clean = re.sub(r"```.*?```", "", text, flags=re.S)
    clean = re.sub(r"[`*_#>]", "", clean).strip()[:160]
    if not clean:
        return
    safe = clean.replace("'", " ")
    ps = f"Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{safe}')"
    subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def copy_to_clipboard(text: str) -> bool:
    try:
        if sys.platform.startswith("win"):
            subprocess.run(["clip"], input=text.encode("utf-16-le"), check=True)
            return True
    except Exception:
        pass
    return False


def read_from_clipboard() -> str:
    try:
        if sys.platform.startswith("win"):
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
                capture_output=True, text=True, timeout=5, encoding="utf-8", errors="replace"
            )
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


# ==============================================================================
# HARDWARE DETECTION & RAM-ADAPTIVE PROFILE
# ==============================================================================
def get_ram_gb() -> tuple[float, float, int]:
    if sys.platform.startswith("win"):
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return round(mem.ullTotalPhys / (1024 ** 3), 2), round(mem.ullAvailPhys / (1024 ** 3), 2), int(mem.dwMemoryLoad)
    return 8.0, 4.0, 50


def build_adaptive_profile() -> dict[str, Any]:
    total_gb, avail_gb, used_pct = get_ram_gb()
    cpu_cores = os.cpu_count() or 4
    worker_threads = max(1, cpu_cores - 1)
    if total_gb <= 8.5 or avail_gb < 2.2:
        return {
            "profile_name": "Smooth 8GB", "total_ram_gb": total_gb, "avail_ram_gb": avail_gb,
            "ram_used_pct": used_pct, "cpu_cores": cpu_cores, "worker_threads": worker_threads,
            "history_turns": 8, "max_search_results": 25, "max_read_chars": 3500,
            "ollama_num_ctx": 2048, "recommended_ollama_model": "qwen2.5-coder:1.5b",
            "max_clones_gemini": 4, "max_clones_ollama": 1,
        }
    if total_gb <= 16.5:
        return {
            "profile_name": "Balanced 16GB", "total_ram_gb": total_gb, "avail_ram_gb": avail_gb,
            "ram_used_pct": used_pct, "cpu_cores": cpu_cores, "worker_threads": worker_threads,
            "history_turns": 14, "max_search_results": 35, "max_read_chars": 6000,
            "ollama_num_ctx": 4096, "recommended_ollama_model": "qwen2.5-coder:3b",
            "max_clones_gemini": 5, "max_clones_ollama": 2,
        }
    return {
        "profile_name": "High-RAM", "total_ram_gb": total_gb, "avail_ram_gb": avail_gb,
        "ram_used_pct": used_pct, "cpu_cores": cpu_cores, "worker_threads": worker_threads,
        "history_turns": 24, "max_search_results": 50, "max_read_chars": 10000,
        "ollama_num_ctx": 8192, "recommended_ollama_model": "qwen2.5-coder:7b",
        "max_clones_gemini": 6, "max_clones_ollama": 2,
    }


PROFILE = build_adaptive_profile()
STATE: dict[str, Any] = {
    "safety_mode": "safe", "project_dir": None,
    "chat_id": datetime.now().strftime("chat_%Y%m%d_%H%M%S"),
    "theme": "claude", "voice_enabled": False,
    "notify_enabled": True,
}


# ==============================================================================
# CONFIG & CHAT MEMORY MANAGEMENT (~/.localai_cli/)
# ==============================================================================
def load_config() -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    source = CONFIG_FILE if CONFIG_FILE.exists() else (LEGACY_CONFIG_FILE if LEGACY_CONFIG_FILE.exists() else None)
    if source is not None:
        try:
            cfg = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cfg = {}
    if cfg.get("gemini_model") in DEPRECATED_MODELS:
        cfg["gemini_model"] = DEFAULT_GEMINI_MODEL
        save_config(cfg)
    return cfg


def save_config(cfg: dict[str, Any]) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def get_chat_file(chat_id: str) -> Path:
    return CHATS_DIR / f"{chat_id}.json"



# ==============================================================================
# SECURE RSA-2048 HYBRID CHAT ENCRYPTION, DECRYPTOR & AUTO-UPGRADE (v11)
# ==============================================================================
import hashlib as _hashlib
import hmac as _hmac
import secrets as _secrets

KEYS_DIR = USER_DATA_DIR / "keys"
KEYS_DIR.mkdir(parents=True, exist_ok=True)
RSA_ENVELOPE_TAG = "rsa-hybrid-v1"


def _mgf1_sha256(seed: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(_hashlib.sha256(seed + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(out[:length])


def _oaep_encode(msg: bytes, k: int = 256) -> bytes:
    h_len = 32
    if len(msg) > k - 2 * h_len - 2:
        raise ValueError("OAEP message too long")
    l_hash = _hashlib.sha256(b"").digest()
    ps = b"\x00" * (k - len(msg) - 2 * h_len - 2)
    db = l_hash + ps + b"\x01" + msg
    seed = _secrets.token_bytes(h_len)
    db_mask = _mgf1_sha256(seed, k - h_len - 1)
    masked_db = bytes(a ^ b for a, b in zip(db, db_mask))
    seed_mask = _mgf1_sha256(masked_db, h_len)
    masked_seed = bytes(a ^ b for a, b in zip(seed, seed_mask))
    return b"\x00" + masked_seed + masked_db


def _oaep_decode(em: bytes, k: int = 256) -> bytes:
    h_len = 32
    if len(em) != k or em[0] != 0:
        raise ValueError("Invalid OAEP padding")
    masked_seed = em[1 : 1 + h_len]
    masked_db = em[1 + h_len :]
    seed_mask = _mgf1_sha256(masked_db, h_len)
    seed = bytes(a ^ b for a, b in zip(masked_seed, seed_mask))
    db_mask = _mgf1_sha256(seed, k - h_len - 1)
    db = bytes(a ^ b for a, b in zip(masked_db, db_mask))
    l_hash = _hashlib.sha256(b"").digest()
    if not _hmac.compare_digest(db[:h_len], l_hash):
        raise ValueError("OAEP label hash mismatch")
    rest = db[h_len:]
    idx = rest.find(b"\x01")
    if idx < 0 or any(b != 0 for b in rest[:idx]):
        raise ValueError("OAEP separator invalid")
    return rest[idx + 1 :]


def _ctr_xor(key: bytes, nonce: bytes, data: bytes) -> bytes:
    out = bytearray(len(data))
    blk = 0
    for off in range(0, len(data), 32):
        ks = _hashlib.sha256(key + nonce + blk.to_bytes(8, "big")).digest()
        chunk = data[off : off + 32]
        for i, b in enumerate(chunk):
            out[off + i] = b ^ ks[i]
        blk += 1
    return bytes(out)


def _is_probable_prime(n: int, rounds: int = 24) -> bool:
    if n < 2:
        return False
    small = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)
    for p in small:
        if n == p:
            return True
        if n % p == 0:
            return False
    d = n - 1
    s = 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for _ in range(rounds):
        a = _secrets.randbelow(n - 3) + 2
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _gen_prime(bits: int) -> int:
    while True:
        cand = _secrets.randbits(bits) | (1 << (bits - 1)) | 1
        if _is_probable_prime(cand):
            return cand


class RSAChatCrypto:
    def __init__(self, keys_dir: Path):
        self.keys_dir = keys_dir
        self.keys_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.backend = "stdlib-rsa-2048-oaep-hmac"
        self.pub_obj = None
        self.priv_obj = None
        self.n = 0
        self.e = 65537
        self.d = 0
        self.k_bytes = 256
        self.fingerprint = ""
        self._init_keys()

    def _safe_chmod(self, p: Path) -> None:
        try:
            os.chmod(p, 0o600)
        except Exception:
            pass

    def _init_keys(self) -> None:
        # Prefer `cryptography` (RSA-2048-OAEP-SHA256 + AES-256-GCM) if installed
        priv_pem = self.keys_dir / "rsa_private.pem"
        pub_pem = self.keys_dir / "rsa_public.pem"
        json_key = self.keys_dir / "rsa_key.json"
        try:
            from cryptography.hazmat.primitives import serialization, hashes
            from cryptography.hazmat.primitives.asymmetric import rsa, padding as _pad
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM

            self._hashes = hashes
            self._pad = _pad
            self._AESGCM = AESGCM
            self._serialization = serialization
            if priv_pem.exists() and pub_pem.exists():
                self.priv_obj = serialization.load_pem_private_key(priv_pem.read_bytes(), password=None)
                self.pub_obj = serialization.load_pem_public_key(pub_pem.read_bytes())
            else:
                self.priv_obj = rsa.generate_private_key(public_exponent=65537, key_size=2048)
                self.pub_obj = self.priv_obj.public_key()
                priv_pem.write_bytes(
                    self.priv_obj.private_bytes(
                        encoding=serialization.Encoding.PEM,
                        format=serialization.PrivateFormat.PKCS8,
                        encryption_algorithm=serialization.NoEncryption(),
                    )
                )
                pub_pem.write_bytes(
                    self.pub_obj.public_bytes(
                        encoding=serialization.Encoding.PEM,
                        format=serialization.PublicFormat.SubjectPublicKeyInfo,
                    )
                )
                self._safe_chmod(priv_pem)
            pub_raw = self.pub_obj.public_bytes(
                encoding=serialization.Encoding.DER,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            self.fingerprint = _hashlib.sha256(pub_raw).hexdigest()[:16].upper()
            self.backend = "cryptography-rsa-2048-aes-256-gcm"
            return
        except Exception:
            pass

        # Pure-Python fallback: real RSA-2048-OAEP-SHA256 + SHA-256-CTR + HMAC-SHA256
        if json_key.exists():
            try:
                kd = json.loads(json_key.read_text(encoding="utf-8"))
                self.n = int(kd["n"], 16)
                self.e = int(kd.get("e", "10001"), 16)
                self.d = int(kd["d"], 16)
                self.k_bytes = max(256, (self.n.bit_length() + 7) // 8)
                self.fingerprint = _hashlib.sha256(f"{self.n:x}:{self.e:x}".encode("ascii")).hexdigest()[:16].upper()
                return
            except Exception:
                pass
        p = _gen_prime(1024)
        q = _gen_prime(1024)
        while p == q:
            q = _gen_prime(1024)
        n = p * q
        phi = (p - 1) * (q - 1)
        e = 65537
        d = pow(e, -1, phi)
        self.n, self.e, self.d = n, e, d
        self.k_bytes = (n.bit_length() + 7) // 8
        json_key.write_text(json.dumps({"alg": "RSA-2048", "n": f"{n:x}", "e": f"{e:x}", "d": f"{d:x}"}, indent=2), encoding="utf-8")
        self._safe_chmod(json_key)
        self.fingerprint = _hashlib.sha256(f"{n:x}:{e:x}".encode("ascii")).hexdigest()[:16].upper()

    def is_encrypted(self, obj: Any) -> bool:
        return isinstance(obj, dict) and obj.get("enc") == RSA_ENVELOPE_TAG and "ek" in obj and "ct" in obj

    def encrypt_obj(self, obj: dict[str, Any]) -> dict[str, Any]:
        plain = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        with self.lock:
            if self.backend.startswith("cryptography") and self.pub_obj is not None:
                dek = _secrets.token_bytes(32)
                nonce = _secrets.token_bytes(12)
                ct = self._AESGCM(dek).encrypt(nonce, plain, RSA_ENVELOPE_TAG.encode("ascii"))
                ek = self.pub_obj.encrypt(
                    dek,
                    self._pad.OAEP(
                        mgf=self._pad.MGF1(algorithm=self._hashes.SHA256()),
                        algorithm=self._hashes.SHA256(),
                        label=None,
                    ),
                )
                return {
                    "enc": RSA_ENVELOPE_TAG,
                    "alg": "RSA-2048-OAEP+AES-256-GCM",
                    "fp": self.fingerprint,
                    "ek": base64.b64encode(ek).decode("ascii"),
                    "nonce": base64.b64encode(nonce).decode("ascii"),
                    "ct": base64.b64encode(ct).decode("ascii"),
                }
            # Stdlib RSA-2048-OAEP-SHA256 + SHA-256-CTR + Encrypt-then-MAC (HMAC-SHA256)
            dek = _secrets.token_bytes(32)
            enc_key = _hashlib.sha256(dek + b"enc").digest()
            mac_key = _hashlib.sha256(dek + b"mac").digest()
            nonce = _secrets.token_bytes(16)
            ct = _ctr_xor(enc_key, nonce, plain)
            tag = _hmac.new(mac_key, RSA_ENVELOPE_TAG.encode("ascii") + nonce + ct, _hashlib.sha256).digest()
            em = _oaep_encode(dek, self.k_bytes)
            m_int = int.from_bytes(em, "big")
            c_int = pow(m_int, self.e, self.n)
            ek = c_int.to_bytes(self.k_bytes, "big")
            return {
                "enc": RSA_ENVELOPE_TAG,
                "alg": "RSA-2048-OAEP+SHA256-CTR+HMAC",
                "fp": self.fingerprint,
                "ek": base64.b64encode(ek).decode("ascii"),
                "nonce": base64.b64encode(nonce).decode("ascii"),
                "ct": base64.b64encode(ct).decode("ascii"),
                "tag": base64.b64encode(tag).decode("ascii"),
            }

    def decrypt_obj(self, env: dict[str, Any]) -> dict[str, Any]:
        if not self.is_encrypted(env):
            return env
        alg = str(env.get("alg", ""))
        ek = base64.b64decode(env["ek"])
        nonce = base64.b64decode(env["nonce"])
        ct = base64.b64decode(env["ct"])
        with self.lock:
            if "AES-256-GCM" in alg and self.priv_obj is not None:
                dek = self.priv_obj.decrypt(
                    ek,
                    self._pad.OAEP(
                        mgf=self._pad.MGF1(algorithm=self._hashes.SHA256()),
                        algorithm=self._hashes.SHA256(),
                        label=None,
                    ),
                )
                plain = self._AESGCM(dek).decrypt(nonce, ct, RSA_ENVELOPE_TAG.encode("ascii"))
                return json.loads(plain.decode("utf-8"))
            c_int = int.from_bytes(ek, "big")
            m_int = pow(c_int, self.d, self.n)
            em = m_int.to_bytes(self.k_bytes, "big")
            dek = _oaep_decode(em, self.k_bytes)
            enc_key = _hashlib.sha256(dek + b"enc").digest()
            mac_key = _hashlib.sha256(dek + b"mac").digest()
            tag = base64.b64decode(env.get("tag", ""))
            expected = _hmac.new(mac_key, RSA_ENVELOPE_TAG.encode("ascii") + nonce + ct, _hashlib.sha256).digest()
            if not _hmac.compare_digest(tag, expected):
                raise ValueError("HMAC verification failed — data may be tampered")
            plain = _ctr_xor(enc_key, nonce, ct)
            return json.loads(plain.decode("utf-8"))

    def export_public_key(self) -> str:
        pub_pem = self.keys_dir / "rsa_public.pem"
        if pub_pem.exists():
            return pub_pem.read_text(encoding="utf-8")
        return json.dumps({"alg": "RSA-2048", "fp": self.fingerprint, "n": f"{self.n:x}", "e": f"{self.e:x}"}, indent=2)

    def upgrade_directory(self, directory: Path) -> dict[str, int]:
        upgraded = 0
        already = 0
        failed = 0
        if not directory.exists():
            return {"upgraded": 0, "already_encrypted": 0, "failed": 0}
        for p in sorted(directory.glob("*.json")):
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                if self.is_encrypted(raw):
                    already += 1
                    continue
                if isinstance(raw, dict):
                    enc = self.encrypt_obj(raw)
                    p.write_text(json.dumps(enc, ensure_ascii=False, indent=2), encoding="utf-8")
                    upgraded += 1
            except Exception:
                failed += 1
        return {"upgraded": upgraded, "already_encrypted": already, "failed": failed}

    def status(self) -> dict[str, Any]:
        def _count(d: Path) -> tuple[int, int]:
            enc_c = 0
            plain_c = 0
            if d.exists():
                for p in d.glob("*.json"):
                    try:
                        obj = json.loads(p.read_text(encoding="utf-8"))
                        if self.is_encrypted(obj):
                            enc_c += 1
                        else:
                            plain_c += 1
                    except Exception:
                        pass
            return enc_c, plain_c

        t_enc, t_plain = _count(CHATS_DIR)
        w_enc, w_plain = _count(WEB_CHATS_DIR)
        return {
            "enabled": True,
            "backend": self.backend,
            "envelope": RSA_ENVELOPE_TAG,
            "fingerprint": self.fingerprint,
            "terminal_encrypted": t_enc,
            "terminal_plaintext": t_plain,
            "web_encrypted": w_enc,
            "web_plaintext": w_plain,
        }


CHAT_CRYPTO = RSAChatCrypto(KEYS_DIR)
# Auto-upgrade any existing plaintext chats to RSA-2048 hybrid encryption on startup
try:
    CHAT_CRYPTO.upgrade_directory(CHATS_DIR)
    CHAT_CRYPTO.upgrade_directory(WEB_CHATS_DIR)
except Exception:
    pass


def save_chat_history(chat_id: str, history: list[dict[str, Any]]) -> None:
    try:
        cleaned = []
        for turn in history:
            t_copy = dict(turn)
            if isinstance(t_copy.get("parts"), list):
                t_copy["parts"] = [
                    {"text": "[Screenshot attached]"} if isinstance(p, dict) and "inlineData" in p else p
                    for p in t_copy["parts"]
                ]
            cleaned.append(t_copy)
        payload = {
            "chat_id": chat_id,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "project_dir": str(STATE["project_dir"]) if STATE["project_dir"] else None,
            "history": cleaned,
        }
        get_chat_file(chat_id).write_text(json.dumps(CHAT_CRYPTO.encrypt_obj(payload), ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def load_latest_chat() -> tuple[str, list[dict[str, Any]]]:
    files = sorted(CHATS_DIR.glob("chat_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return STATE["chat_id"], []
    latest = files[0]
    try:
        raw_data = json.loads(latest.read_text(encoding="utf-8"))
        if CHAT_CRYPTO.is_encrypted(raw_data):
            data = CHAT_CRYPTO.decrypt_obj(raw_data)
        else:
            data = raw_data
            try:
                latest.write_text(json.dumps(CHAT_CRYPTO.encrypt_obj(raw_data), ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
        hist = data.get("history", [])
        if isinstance(hist, list):
            return data.get("chat_id", latest.stem), hist
    except (OSError, json.JSONDecodeError):
        pass
    return STATE["chat_id"], []



def get_chat_title(chat_path: Path) -> str:
    try:
        data = json.loads(chat_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("title"):
            return str(data["title"])
        msgs = data if isinstance(data, list) else data.get("messages", [])
        for m in msgs:
            if m.get("role") == "user":
                parts = m.get("parts", [])
                txt = parts[0].get("text", "") if parts else m.get("content", "")
                if txt:
                    return str(txt).splitlines()[0][:42]
    except Exception:
        pass
    return chat_path.stem


def rename_current_chat(chat_id: str, new_title: str) -> None:
    p = get_chat_file(chat_id)
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            msgs = raw if isinstance(raw, list) else raw.get("messages", [])
            p.write_text(json.dumps({"id": chat_id, "title": new_title.strip()[:60], "messages": msgs}, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass


def list_saved_chats(limit: int = 10) -> list[dict[str, Any]]:
    files = sorted(CHATS_DIR.glob("chat_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    result = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            result.append({"chat_id": data.get("chat_id", f.stem), "updated_at": data.get("updated_at", "-"), "turns": len(data.get("history", []))})
        except (OSError, json.JSONDecodeError):
            continue
    return result


def interactive_setup(existing: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = dict(existing or {})
    print(f"\n{C.CORAL}╭─ ตั้งค่าเริ่มต้น (บันทึกใน {CONFIG_FILE}) ─{C.RESET}")
    print(f"  {C.GREEN}[1]{C.RESET} Gemini API (แนะนำ: กิน RAM ~40-60 MB, โมเดล {DEFAULT_GEMINI_MODEL})")
    print(f"  {C.YELLOW}[2]{C.RESET} Ollama (ออฟไลน์ 100%, โมเดลเล็กแนะนำ: {PROFILE['recommended_ollama_model']})")
    choice = input("  เลือก [1/2] (ค่าเริ่มต้น 1): ").strip() or "1"
    if choice == "2":
        cfg["backend"] = "ollama"
        default_model = cfg.get("ollama_model") or PROFILE["recommended_ollama_model"]
        model = input(f"  ชื่อโมเดล Ollama (ค่าเริ่มต้น {default_model}): ").strip()
        cfg["ollama_model"] = model or default_model
        cfg["ollama_url"] = cfg.get("ollama_url") or "http://localhost:11434/api/chat"
    else:
        cfg["backend"] = "gemini"
        old_key = cfg.get("gemini_api_key", "")
        hint = " (กด Enter ใช้คีย์เดิม)" if old_key else ""
        key = input(f"  วาง Gemini API Key{hint}: ").strip()
        if key:
            cfg["gemini_api_key"] = key
        cfg["gemini_model"] = DEFAULT_GEMINI_MODEL

    print(f"\n  {C.GREEN}[1]{C.RESET} SAFE MODE — ถามยืนยันก่อนเปิดแอป/เว็บ/รันคำสั่ง/กดจอ/โหลดไฟล์")
    print(f"  {C.MAGENTA}[2]{C.RESET} AUTO MODE — ทำได้ทุกอย่างไม่ต้องถาม (Autopilot)")
    m_choice = input("  เลือกโหมด [1/2] (ค่าเริ่มต้น 1): ").strip() or "1"
    cfg["safety_mode"] = "auto" if m_choice == "2" else "safe"
    STATE["safety_mode"] = cfg["safety_mode"]
    save_config(cfg)
    print(f"{C.CORAL}╰─ บันทึกเรียบร้อย ─{C.RESET}\n")
    return cfg


# ==============================================================================
# MCP CLIENT (stdio JSON-RPC 2.0)
# ==============================================================================
MCP_PRESETS = {
    "roblox": {"command": "npx", "args": ["-y", "@roblox/studio-mcp"], "description": "Roblox Studio MCP"},
    "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", str(Path.home())], "description": "Filesystem MCP"},
    "playwright": {"command": "npx", "args": ["-y", "@playwright/mcp@latest"], "description": "Playwright Browser MCP"},
}


class MCPServerClient:
    def __init__(self, name: str, command: str, args: list[str], env: dict[str, str] | None = None) -> None:
        self.name, self.command, self.args, self.env = name, command, args, env or {}
        self.proc: subprocess.Popen[str] | None = None
        self.req_id = 0
        self.lock = threading.Lock()
        self.tools: list[dict[str, Any]] = []

    def connect(self) -> list[dict[str, Any]]:
        merged_env = dict(os.environ)
        merged_env.update(self.env)
        use_shell = sys.platform.startswith("win")
        cmd_list = [self.command] + self.args
        self.proc = subprocess.Popen(
            " ".join(cmd_list) if use_shell else cmd_list, shell=use_shell,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", env=merged_env,
        )
        self._rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "LocalAI-Code-CLI", "version": "3.1"}})
        self._notify("notifications/initialized", {})
        res = self._rpc("tools/list", {})
        self.tools = res.get("tools", [])
        return self.tools

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return self._rpc("tools/call", {"name": tool_name, "arguments": arguments})

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        if self.proc and self.proc.stdin:
            self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n")
            self.proc.stdin.flush()

    def _rpc(self, method: str, params: dict[str, Any], timeout: float = 20.0) -> dict[str, Any]:
        with self.lock:
            if not self.proc or not self.proc.stdin or not self.proc.stdout:
                raise RuntimeError(f"MCP '{self.name}' ไม่ได้เชื่อมต่อ")
            self.req_id += 1
            rid = self.req_id
            self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n")
            self.proc.stdin.flush()
            deadline = time.time() + timeout
            while time.time() < deadline:
                line = self.proc.stdout.readline()
                if not line:
                    if self.proc.poll() is not None:
                        raise RuntimeError(f"MCP '{self.name}' ปิดตัวลง")
                    continue
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if data.get("id") == rid:
                    if "error" in data:
                        raise RuntimeError(str(data["error"]))
                    return data.get("result", {})
            raise RuntimeError(f"MCP '{self.name}' ตอบกลับช้าเกินกำหนด")

    def close(self) -> None:
        if self.proc:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None


class MCPManager:
    def __init__(self) -> None:
        self.clients: dict[str, MCPServerClient] = {}
        self.tool_map: dict[str, tuple[str, str]] = {}
        self.schemas: list[dict[str, Any]] = []

    def load_config(self) -> dict[str, Any]:
        if MCP_CONFIG_FILE.exists():
            try:
                return json.loads(MCP_CONFIG_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"mcpServers": {}}

    def save_config(self, data: dict[str, Any]) -> None:
        MCP_CONFIG_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def add_server(self, name: str, command: str, args: list[str]) -> None:
        data = self.load_config()
        data.setdefault("mcpServers", {})[name] = {"command": command, "args": args}
        self.save_config(data)

    def connect_all(self) -> list[str]:
        self.close_all()
        servers = self.load_config().get("mcpServers", {})
        logs = []
        for name, spec in servers.items():
            cmd, args, env = spec.get("command", ""), spec.get("args", []), spec.get("env", {})
            if not cmd:
                continue
            client = MCPServerClient(name, cmd, args, env)
            try:
                tools = client.connect()
                self.clients[name] = client
                for t in tools:
                    orig = t.get("name", "")
                    exposed = f"mcp_{name}__{orig}".replace("-", "_")
                    self.tool_map[exposed] = (name, orig)
                    self.schemas.append({"name": exposed, "description": f"[MCP:{name}] {t.get('description', orig)}", "parameters": t.get("inputSchema", {"type": "object", "properties": {}})})
                logs.append(f"✓ {name}: {len(tools)} tools")
            except Exception as exc:
                logs.append(f"✗ {name}: {exc}")
        return logs

    def call(self, exposed_name: str, args: dict[str, Any]) -> dict[str, Any]:
        server_name, orig_name = self.tool_map[exposed_name]
        return self.clients[server_name].call_tool(orig_name, args)

    def close_all(self) -> None:
        for c in self.clients.values():
            c.close()
        self.clients.clear()
        self.tool_map.clear()
        self.schemas.clear()


MCP_MANAGER = MCPManager()


# ==============================================================================
# BACKGROUND TASK RUNNER
# ==============================================================================
class BackgroundManager:
    def __init__(self) -> None:
        self.tasks: dict[str, dict[str, Any]] = {}
        self.counter = 0
        self.lock = threading.Lock()

    def start(self, name: str, command: str) -> dict[str, Any]:
        if any(pat in command.lower() for pat in DANGEROUS_SHELL_PATTERNS):
            return {"error": "คำสั่งนี้ถูกบล็อกเพื่อความปลอดภัย"}
        if not confirm_if_needed(f"รันงานพื้นหลัง '{name}': {command}"):
            return {"status": "cancelled"}
        with self.lock:
            self.counter += 1
            tid = f"bg_{self.counter}"
        proc = subprocess.Popen(
            command, shell=True, cwd=str(STATE["project_dir"] or BASE_DIR),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
        )
        rec: dict[str, Any] = {"id": tid, "name": name or tid, "command": command, "proc": proc, "status": "running", "logs": [], "started_at": datetime.now().strftime("%H:%M:%S")}
        with self.lock:
            self.tasks[tid] = rec
        threading.Thread(target=self._reader, args=(tid,), daemon=True).start()
        return {"task_id": tid, "name": rec["name"], "status": "running", "pid": proc.pid}

    def _reader(self, tid: str) -> None:
        rec = self.tasks[tid]
        proc: subprocess.Popen[str] = rec["proc"]
        if proc.stdout:
            for line in proc.stdout:
                with self.lock:
                    rec["logs"].append(line.rstrip())
                    if len(rec["logs"]) > 60:
                        rec["logs"].pop(0)
        code = proc.wait()
        with self.lock:
            rec["status"] = f"exited ({code})"

    def list_all(self) -> dict[str, Any]:
        with self.lock:
            out = [{"id": r["id"], "name": r["name"], "status": r["status"], "started_at": r["started_at"], "last_logs": r["logs"][-5:]} for r in self.tasks.values()]
        return {"count": len(out), "tasks": out}

    def stop(self, task_id: str) -> dict[str, Any]:
        with self.lock:
            rec = self.tasks.get(task_id)
        if not rec:
            return {"error": f"ไม่พบงาน {task_id}"}
        proc: subprocess.Popen[str] = rec["proc"]
        if proc.poll() is None:
            proc.terminate()
            rec["status"] = "stopped"
        return {"task_id": task_id, "status": rec["status"]}


BG_MANAGER = BackgroundManager()


# ==============================================================================
# SCREEN VISION & MOUSE / KEYBOARD AUTOMATION
# ==============================================================================
def capture_screen(max_width: int = 1280) -> dict[str, Any]:
    if not sys.platform.startswith("win"):
        return {"error": "รองรับการจับภาพหน้าจอบน Windows เท่านั้น"}
    shot_path = USER_DATA_DIR / "last_screen.jpg"
    ps_script = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
$g.Dispose()
$targetW = [Math]::Min({max_width}, $bounds.Width)
$targetH = [int]($bounds.Height * ($targetW / $bounds.Width))
$resized = New-Object System.Drawing.Bitmap $bmp, $targetW, $targetH
$bmp.Dispose()
$resized.Save('{str(shot_path)}', [System.Drawing.Imaging.ImageFormat]::Jpeg)
$resized.Dispose()
Write-Output "$($bounds.Width)x$($bounds.Height)->$($targetW)x$($targetH)"
"""
    try:
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True, timeout=10, encoding="utf-8", errors="replace")
        if not shot_path.exists():
            return {"error": f"จับภาพหน้าจอไม่สำเร็จ: {proc.stderr}"}
        b64 = base64.b64encode(shot_path.read_bytes()).decode("ascii")
        PENDING_IMAGE_PARTS.append({"inlineData": {"mimeType": "image/jpeg", "data": b64}})
        return {"status": "captured", "resolution": proc.stdout.strip(), "note": "แนบภาพหน้าจอให้ AI วิเคราะห์แล้ว"}
    except Exception as exc:
        return {"error": f"จับภาพหน้าจอไม่สำเร็จ: {exc}"}


VK_MAP = {
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B,
    "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E,
    "win": 0x5B, "ctrl": 0x11, "alt": 0x12, "shift": 0x10,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "f5": 0x74, "f11": 0x7A,
}


def screen_action(action: str, x: int = 0, y: int = 0, text: str = "", key: str = "") -> dict[str, Any]:
    if not sys.platform.startswith("win"):
        return {"error": "รองรับบน Windows เท่านั้น"}
    act = action.strip().lower()
    if not confirm_if_needed(f"ควบคุมหน้าจอ: {act} (x={x}, y={y}, text={text[:20]}, key={key})"):
        return {"status": "cancelled"}
    user32 = ctypes.windll.user32
    MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
    MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
    KEYEVENTF_KEYUP = 0x0002
    try:
        if act in {"move", "click", "double_click", "right_click"}:
            user32.SetCursorPos(int(x), int(y))
            time.sleep(0.05)
        if act == "click":
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        elif act == "double_click":
            for _ in range(2):
                user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                time.sleep(0.06)
        elif act == "right_click":
            user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
            user32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
        elif act == "type_text":
            copy_to_clipboard(text)
            time.sleep(0.05)
            user32.keybd_event(0x11, 0, 0, 0)
            user32.keybd_event(0x56, 0, 0, 0)
            user32.keybd_event(0x56, 0, KEYEVENTF_KEYUP, 0)
            user32.keybd_event(0x11, 0, KEYEVENTF_KEYUP, 0)
        elif act == "press_key":
            parts = [p.strip().lower() for p in key.split("+") if p.strip()]
            vks = [VK_MAP[p] if p in VK_MAP else ord(p.upper()) for p in parts if p in VK_MAP or len(p) == 1]
            for vk in vks:
                user32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.04)
            for vk in reversed(vks):
                user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        else:
            return {"error": f"ไม่รู้จัก action '{act}'"}
        return {"status": "done", "action": act, "x": x, "y": y}
    except Exception as exc:
        return {"error": f"ควบคุมหน้าจอไม่สำเร็จ: {exc}"}


# ==============================================================================
# SMART SCANNER (Multi-Location, Multi-Drive, Fuzzy + Content Grep) & FILE EDITING
# ==============================================================================
def web_fetch(url: str, max_chars: int = 6000) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        clean = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
        clean = re.sub(r"<[^>]+>", " ", clean)
        clean = html.unescape(re.sub(r"\s+", " ", clean)).strip()
        return {"url": url, "length": len(clean), "content": clean[:max_chars]}
    except Exception as exc:
        return {"error": f"ดึงข้อมูลเว็บไม่สำเร็จ: {exc}"}


def get_win_known_folder(csidl: int, fallback: Path) -> Path:
    if sys.platform.startswith("win"):
        try:
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return fallback


def get_windows_drives() -> list[Path]:
    if not sys.platform.startswith("win"):
        return [Path.home()]
    drives = []
    bitmask = ctypes.windll.kernel32.GetLogicalDrives()
    for letter in string.ascii_uppercase:
        if bitmask & 1:
            p = Path(f"{letter}:\\")
            if p.exists():
                drives.append(p)
        bitmask >>= 1
    return drives


def resolve_folder(folder_hint: str | None) -> Path:
    home = Path.home()
    if not folder_hint:
        return STATE["project_dir"] or BASE_DIR
    key = folder_hint.strip().lower()
    shortcuts = {
        "project": STATE["project_dir"] or BASE_DIR,
        "home": home, "~": home,
        "desktop": get_win_known_folder(0x0010, home / "Desktop"),
        "public_desktop": get_win_known_folder(0x0019, Path("C:/Users/Public/Desktop")),
        "documents": get_win_known_folder(0x0005, home / "Documents"),
        "docs": get_win_known_folder(0x0005, home / "Documents"),
        "downloads": home / "Downloads",
        "pictures": get_win_known_folder(0x0027, home / "Pictures"),
        "music": home / "Music", "videos": home / "Videos",
    }
    sys_map = {
        "windows": Path(os.environ.get("SystemRoot", "C:\\Windows")),
        "system32": Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32",
        "hosts": Path(os.environ.get("SystemRoot", "C:\\Windows")) / "System32" / "drivers" / "etc",
        "program_files": Path(os.environ.get("ProgramFiles", "C:\\Program Files")),
        "program_files_x86": Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")),
        "programdata": Path(os.environ.get("ProgramData", "C:\\ProgramData")),
        "appdata": Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming"))),
        "localappdata": Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local"))),
        "temp": Path(os.environ.get("TEMP", str(home / "AppData" / "Local" / "Temp"))),
    }
    if key in shortcuts:
        return shortcuts[key]
    if key in sys_map:
        return sys_map[key].resolve()
    return Path(os.path.expanduser(os.path.expandvars(folder_hint))).resolve()


def confirm_if_needed(action_desc: str) -> bool:
    if STATE.get("safety_mode") == "auto":
        return True
    if threading.current_thread() is not threading.main_thread():
        return False
    if ACTIVE_SPINNER:
        ACTIVE_SPINNER.stop()
    with IO_LOCK:
        print(f"  {C.YELLOW}? ยืนยัน:{C.RESET} {action_desc}")
        ans = input("    ดำเนินการต่อหรือไม่? (y/N): ").strip().lower()
        ok = ans in {"y", "yes", "ตกลง", "ใช่"}
    if ACTIVE_SPINNER:
        ACTIVE_SPINNER.start()
    return ok


def format_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def is_clean_user_turn(msg: dict[str, Any]) -> bool:
    if msg.get("role") != "user":
        return False
    parts = msg.get("parts")
    if isinstance(parts, list):
        return not any(isinstance(p, dict) and ("functionResponse" in p or "inlineData" in p) for p in parts)
    return True


def trim_history(history: list[dict[str, Any]], max_turns: int) -> None:
    max_items = max_turns * 2
    if len(history) <= max_items:
        return
    start_idx = 1 if (history and history[0].get("role") == "system") else 0
    cut_target = len(history) - max_items
    if cut_target <= start_idx:
        return
    while cut_target < len(history) and not is_clean_user_turn(history[cut_target]):
        cut_target += 1
    if cut_target > start_idx and cut_target < len(history):
        del history[start_idx:cut_target]


def set_project(target_path_or_name: str) -> dict[str, Any]:
    raw = target_path_or_name.strip()
    if not raw:
        return {"error": "กรุณาระบุชื่อหรือตำแหน่งโฟลเดอร์โปรเจกต์"}
    lower = raw.lower()
    if lower.startswith(("desktop/", "desktop\\", "documents/", "documents\\", "downloads/", "downloads\\")):
        head, tail = raw.replace("\\", "/").split("/", 1)
        target = (resolve_folder(head) / tail).resolve()
    elif ":" in raw or raw.startswith(("/", "\\", "~", ".")):
        target = Path(os.path.expanduser(raw)).resolve()
    else:
        clean = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in raw).strip("_") or "project"
        target = (BASE_DIR / "projects" / clean).resolve()

    if not confirm_if_needed(f"ตั้งค่า/สร้างโฟลเดอร์โปรเจกต์ที่ '{target}'"):
        return {"status": "cancelled"}
    target.mkdir(parents=True, exist_ok=True)
    STATE["project_dir"] = target
    return {"status": "active", "project_dir": str(target)}


def _scan_roots(roots: list[Path], query: str, extension: str, limit: int) -> list[dict[str, Any]]:
    tokens = [t for t in re.split(r"[\s_\-]+", query.strip().lower()) if t]
    ext_norm = extension.strip().lower()
    if ext_norm and not ext_norm.startswith("."):
        ext_norm = f".{ext_norm}"

    seen: set[str] = set()
    matches: list[dict[str, Any]] = []
    for root in roots:
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
            for fname in filenames:
                fname_lower = fname.lower()
                if ext_norm and not fname_lower.endswith(ext_norm):
                    continue
                if tokens and not all(tok in fname_lower or fnmatch.fnmatch(fname_lower, f"*{tok}*") for tok in tokens):
                    continue
                full_path = Path(dirpath) / fname
                key = str(full_path).lower()
                if key in seen:
                    continue
                seen.add(key)
                try:
                    stat = full_path.stat()
                    matches.append({
                        "name": fname, "path": str(full_path),
                        "size": format_size(stat.st_size),
                        "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    })
                except OSError:
                    continue
                if len(matches) >= limit:
                    return matches
    return matches


def search_files(query: str = "", folder: str = "auto", extension: str = "", max_results: int | None = None) -> dict[str, Any]:
    """Smart multi-location scanner: checks Desktop/Public Desktop, OneDrive, User folders, and all drives."""
    limit = max(1, min(int(max_results or PROFILE["max_search_results"]), 60))
    key = (folder or "auto").strip().lower()

    if key in {"auto", "all"}:
        primary_roots = [
            resolve_folder("desktop"), resolve_folder("public_desktop"),
            resolve_folder("downloads"), resolve_folder("documents"),
            resolve_folder("home"),
        ]
    elif key == "desktop":
        primary_roots = [resolve_folder("desktop"), resolve_folder("public_desktop"), Path.home() / "Desktop"]
    else:
        primary_roots = [resolve_folder(folder)]

    matches = _scan_roots(primary_roots, query, extension, limit)
    searched_places = [str(r) for r in primary_roots if r.exists()]

    # Smart fallback: if nothing found in requested folder, automatically scan Home + extra drives!
    if not matches and key not in {"all"}:
        fallback_roots = [
            resolve_folder("desktop"), resolve_folder("public_desktop"),
            resolve_folder("downloads"), resolve_folder("documents"),
            resolve_folder("home"),
        ] + [d for d in get_windows_drives() if d.drive.upper() != "C:"]
        matches = _scan_roots(fallback_roots, query, extension, limit)
        searched_places = ["Smart Fallback (Desktop, Downloads, Documents, Home, Other Drives)"]

    return {
        "searched": searched_places,
        "count": len(matches),
        "truncated": len(matches) >= limit,
        "files": matches,
    }


def search_content(text_query: str, folder: str = "project", extension: str = "", max_results: int = 20) -> dict[str, Any]:
    """Search for specific text inside code/text files (grep)."""
    q = text_query.strip().lower()
    if not q:
        return {"error": "กรุณาระบุข้อความที่ต้องการค้นหาในไฟล์"}
    root = resolve_folder(folder)
    if not root.exists():
        return {"error": f"ไม่พบโฟลเดอร์: {root}"}
    ext_norm = extension.strip().lower()
    if ext_norm and not ext_norm.startswith("."):
        ext_norm = f".{ext_norm}"

    hits = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]
        for fname in filenames:
            p = Path(dirpath) / fname
            if ext_norm and not fname.lower().endswith(ext_norm):
                continue
            if p.suffix.lower() not in ALLOWED_TEXT_EXTS:
                continue
            try:
                if p.stat().st_size > 1_000_000:
                    continue
                for idx, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if q in line.lower():
                        hits.append({"path": str(p), "line": idx, "snippet": line.strip()[:140]})
                        if len(hits) >= max_results:
                            return {"root": str(root), "count": len(hits), "hits": hits}
            except OSError:
                continue
    return {"root": str(root), "count": len(hits), "hits": hits}


def list_directory(folder: str = "home", max_items: int = 40) -> dict[str, Any]:
    target = resolve_folder(folder)
    if not target.exists() or not target.is_dir():
        return {"error": f"ไม่พบโฟลเดอร์: {target}"}
    items = []
    try:
        entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        for entry in entries[:max_items]:
            kind = "folder" if entry.is_dir() else "file"
            size = "-" if entry.is_dir() else format_size(entry.stat().st_size)
            items.append({"name": entry.name, "type": kind, "size": size, "path": str(entry)})
    except PermissionError:
        return {"error": f"ไม่มีสิทธิ์เข้าถึงโฟลเดอร์: {target}"}
    return {"folder": str(target), "count": len(items), "items": items}


def read_text_file(file_path: str, max_chars: int | None = None) -> dict[str, Any]:
    candidate = Path(os.path.expanduser(file_path))
    if not candidate.is_absolute():
        candidate = (STATE["project_dir"] or BASE_DIR) / candidate
    p = candidate.resolve()
    if not p.exists() or not p.is_file():
        return {"error": f"ไม่พบไฟล์: {p}"}
    if p.suffix.lower() not in ALLOWED_TEXT_EXTS:
        return {"error": f"รองรับเฉพาะไฟล์ข้อความ/โค้ด ({', '.join(sorted(ALLOWED_TEXT_EXTS))})"}
    limit = max(200, min(int(max_chars or PROFILE["max_read_chars"]), 15000))
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
        return {"path": str(p), "truncated": len(text) > limit, "content": text[:limit]}
    except OSError as exc:
        return {"error": f"อ่านไฟล์ไม่สำเร็จ: {exc}"}


def _save_backup_and_diff(target: Path, old_text: str, new_text: str) -> None:
    bak = BACKUP_DIR / f"{target.name}.{int(time.time())}.bak"
    bak.write_text(old_text, encoding="utf-8")
    UNDO_STACK.append((target, bak))
    diff_lines = list(difflib.unified_diff(old_text.splitlines(), new_text.splitlines(), lineterm="", n=1))[2:14]
    if diff_lines:
        if ACTIVE_SPINNER:
            ACTIVE_SPINNER.stop()
        for dl in diff_lines:
            col = C.GREEN if dl.startswith("+") else (C.RED if dl.startswith("-") else C.GRAY)
            print(f"    {col}{dl}{C.RESET}")
        if ACTIVE_SPINNER:
            ACTIVE_SPINNER.start()


def write_file(file_path: str, content: str) -> dict[str, Any]:
    raw = Path(os.path.expanduser(file_path))
    if raw.is_absolute():
        target = raw.resolve()
    else:
        if STATE["project_dir"] is None:
            return {"error": "ยังไม่ได้กำหนดโฟลเดอร์โปรเจกต์ กรุณาถามผู้ใช้ก่อนว่าจะให้สร้างไฟล์ที่ไหน"}
        target = (STATE["project_dir"] / raw).resolve()
    if not confirm_if_needed(f"เขียนไฟล์ '{target}'"):
        return {"status": "cancelled"}
    old_text = target.read_text(encoding="utf-8", errors="replace") if target.exists() else None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        if old_text is not None:
            _save_backup_and_diff(target, old_text, content)
        return {"status": "written", "path": str(target), "lines": content.count("\n") + 1}
    except OSError as exc:
        return {"error": f"เขียนไฟล์ไม่สำเร็จ: {exc}"}


def edit_file(file_path: str, mode: str, text: str, target_text: str = "") -> dict[str, Any]:
    """Insert, append, prepend, or replace text inside an existing file with backup & diff."""
    candidate = Path(os.path.expanduser(file_path))
    if not candidate.is_absolute():
        candidate = (STATE["project_dir"] or BASE_DIR) / candidate
    target = candidate.resolve()

    if not target.exists() or not target.is_file():
        return {"error": f"ไม่พบไฟล์: {target}"}

    m = mode.strip().lower()
    old_text = target.read_text(encoding="utf-8", errors="replace")

    if m == "append":
        sep = "\n" if (old_text and not old_text.endswith("\n")) else ""
        new_text = old_text + sep + text
    elif m == "prepend":
        sep = "\n" if (text and not text.endswith("\n")) else ""
        new_text = text + sep + old_text
    elif m == "replace":
        if not target_text or target_text not in old_text:
            return {"error": "ไม่พบข้อความต้นฉบับ (target_text) ในไฟล์"}
        new_text = old_text.replace(target_text, text, 1)
    elif m == "insert_after":
        if not target_text or target_text not in old_text:
            return {"error": "ไม่พบจุดอ้างอิง (target_text) ในไฟล์"}
        idx = old_text.index(target_text) + len(target_text)
        new_text = old_text[:idx] + "\n" + text + old_text[idx:]
    else:
        return {"error": "mode ต้องเป็น append, prepend, replace หรือ insert_after"}

    if not confirm_if_needed(f"แก้ไขไฟล์ ({m}) '{target}'"):
        return {"status": "cancelled"}

    try:
        target.write_text(new_text, encoding="utf-8")
        _save_backup_and_diff(target, old_text, new_text)
        return {"status": "edited", "mode": m, "path": str(target)}
    except OSError as exc:
        return {"error": f"แก้ไขไฟล์ไม่สำเร็จ: {exc}"}


def open_url(url: str) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    if not confirm_if_needed(f"เปิดเว็บไซต์: {url}"):
        return {"status": "cancelled"}
    try:
        webbrowser.open(url)
        return {"status": "opened", "url": url}
    except Exception as exc:
        return {"error": f"เปิดเว็บไม่สำเร็จ: {exc}"}


def download_file(url: str, filename: str = "", save_to: str = "downloads") -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        return {"error": "URL ต้องขึ้นต้นด้วย http:// หรือ https://"}
    dest_dir = STATE["project_dir"] if (save_to == "project" and STATE["project_dir"]) else resolve_folder(save_to if save_to != "project" else "downloads")
    dest_dir.mkdir(parents=True, exist_ok=True)
    if not filename:
        filename = url.split("?")[0].rstrip("/").split("/")[-1] or "downloaded_file"
    target = (dest_dir / Path(filename).name).resolve()
    if not confirm_if_needed(f"ดาวน์โหลด '{url}' -> '{target}'"):
        return {"status": "cancelled"}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(target, "wb") as f:
            shutil.copyfileobj(resp, f)
        return {"status": "downloaded", "path": str(target), "size": format_size(target.stat().st_size)}
    except Exception as exc:
        return {"error": f"ดาวน์โหลดไม่สำเร็จ: {exc}"}


def fetch_internet_file(
    url: str,
    save_to: str = "auto",
    filename: str = "",
    extract_archive: bool = True,
    read_text: bool = False,
    run_in_sandbox_lang: str = "",
) -> dict[str, Any]:
    if not url.startswith(("http://", "https://")):
        return {"error": "URL ต้องขึ้นต้นด้วย http:// หรือ https://"}
    if save_to == "sandbox":
        dest_dir = SANDBOX_DIR / f"net_{int(time.time())}"
    elif save_to == "project" or (save_to == "auto" and STATE["project_dir"]):
        dest_dir = STATE["project_dir"] or resolve_folder("downloads")
    else:
        dest_dir = resolve_folder("downloads" if save_to == "auto" else save_to)
    dest_dir.mkdir(parents=True, exist_ok=True)

    if not filename:
        filename = urllib.parse.unquote(url.split("?")[0].rstrip("/").split("/")[-1]) or "fetched_file"
    target = (dest_dir / Path(filename).name).resolve()

    if not confirm_if_needed(f"ดึงไฟล์จากอินเทอร์เน็ต '{url}' -> '{target}'"):
        return {"status": "cancelled"}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            cd = resp.headers.get("Content-Disposition", "")
            m = re.search(r'filename="?([^";]+)"?', cd)
            if m and not filename:
                target = (dest_dir / Path(m.group(1)).name).resolve()
            with open(target, "wb") as f:
                shutil.copyfileobj(resp, f)
        res: dict[str, Any] = {"status": "fetched", "path": str(target), "size": format_size(target.stat().st_size)}

        if extract_archive and target.suffix.lower() == ".zip":
            ex_dir = dest_dir / target.stem
            ex_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(target, "r") as zf:
                zf.extractall(ex_dir)
                res["extracted_to"] = str(ex_dir)
                res["extracted_files"] = zf.namelist()[:30]

        if read_text and target.is_file() and target.stat().st_size < 300_000:
            res["content_preview"] = target.read_text(encoding="utf-8", errors="replace")[:6000]

        if run_in_sandbox_lang and target.is_file():
            code_txt = target.read_text(encoding="utf-8", errors="replace")
            res["sandbox_result"] = SANDBOX_MANAGER.run(run_in_sandbox_lang, code_txt)
        return res
    except Exception as exc:
        return {"error": f"ดึงไฟล์จากเน็ตไม่สำเร็จ: {exc}"}


def system_power_or_service(action: str, delay_sec: int = 5, target: str = "") -> dict[str, Any]:
    act = (action or "").strip().lower()
    delay_sec = max(0, min(int(delay_sec or 5), 3600))

    if act == "restart_bot":
        if not confirm_if_needed("รีสตาร์ท LocalAI Code CLI ใหม่ตอนนี้"):
            return {"status": "cancelled"}
        MCP_MANAGER.close_all()
        WEB_MANAGER.stop()
        os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])
        return {"status": "restarting_bot"}

    if act == "restart_pc":
        if not confirm_if_needed(f"รีสตาร์ทเครื่อง Windows ในอีก {delay_sec} วินาที"):
            return {"status": "cancelled"}
        subprocess.run(["shutdown", "/r", "/t", str(delay_sec)], check=False)
        return {"status": "scheduled_restart", "delay_sec": delay_sec}

    if act == "shutdown_pc":
        if not confirm_if_needed(f"ปิดเครื่อง Windows ในอีก {delay_sec} วินาที"):
            return {"status": "cancelled"}
        subprocess.run(["shutdown", "/s", "/t", str(delay_sec)], check=False)
        return {"status": "scheduled_shutdown", "delay_sec": delay_sec}

    if act == "cancel_shutdown":
        subprocess.run(["shutdown", "/a"], check=False)
        return {"status": "shutdown_cancelled"}

    if act == "lock_pc":
        if sys.platform.startswith("win"):
            ctypes.windll.user32.LockWorkStation()
            return {"status": "locked"}
        return {"error": "รองรับเฉพาะ Windows"}

    if act == "sleep_pc":
        if not confirm_if_needed("สั่งเครื่องเข้าสู่โหมด Sleep"):
            return {"status": "cancelled"}
        if sys.platform.startswith("win"):
            subprocess.run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], check=False)
            return {"status": "sleeping"}
        return {"error": "รองรับเฉพาะ Windows"}

    if act == "kill_process":
        if not target:
            return {"error": "กรุณาระบุชื่อโปรเซส (เช่น chrome.exe) หรือ PID"}
        if not confirm_if_needed(f"ปิดโปรเซส '{target}'"):
            return {"status": "cancelled"}
        flag = "/PID" if target.isdigit() else "/IM"
        proc = subprocess.run(["taskkill", "/F", flag, target], capture_output=True, text=True, errors="replace")
        return {"exit_code": proc.returncode, "output": (proc.stdout + proc.stderr).strip()}

    if act == "flush_dns":
        proc = subprocess.run(["ipconfig", "/flushdns"], capture_output=True, text=True, errors="replace")
        return {"exit_code": proc.returncode, "output": proc.stdout.strip()}

    if act == "clean_temp":
        if not confirm_if_needed("ล้างไฟล์ขยะใน Sandbox เก่า"):
            return {"status": "cancelled"}
        removed = 0
        for p in SANDBOX_DIR.iterdir():
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
                removed += 1
        return {"status": "cleaned", "removed_sandbox_dirs": removed}

    return {"error": f"ไม่รู้จัก action '{action}'"}


def remember_fact(key: str, value: str) -> dict[str, Any]:
    data = {}
    if MEMORY_FILE.exists():
        try:
            data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data[key.strip()] = {"value": value, "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    MEMORY_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"status": "saved", "key": key.strip()}


def recall_facts(query: str = "") -> dict[str, Any]:
    if not MEMORY_FILE.exists():
        return {"facts": {}}
    try:
        data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"facts": {}}
    if query:
        q = query.lower()
        data = {k: v for k, v in data.items() if q in k.lower() or q in str(v).lower()}
    return {"count": len(data), "facts": data}



def launch_app(app_or_path: str) -> dict[str, Any]:
    target = app_or_path.strip()
    if not confirm_if_needed(f"เปิดโปรแกรม/ไฟล์: {target}"):
        return {"status": "cancelled"}
    try:
        if sys.platform.startswith("win"):
            p = Path(os.path.expanduser(target))
            if p.exists():
                os.startfile(str(p))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(target, shell=True)
        else:
            subprocess.Popen(target, shell=True)
        return {"status": "launched", "target": target}
    except Exception as exc:
        return {"error": f"เปิดไม่สำเร็จ: {exc}"}


def run_shell_command(command: str, timeout_sec: int = 30) -> dict[str, Any]:
    low = command.lower()
    if any(pat in low for pat in DANGEROUS_SHELL_PATTERNS):
        return {"error": "คำสั่งนี้ถูกบล็อกเพื่อความปลอดภัย"}
    if not confirm_if_needed(f"รันคำสั่ง: {command}"):
        return {"status": "cancelled"}
    work_dir = STATE["project_dir"] or BASE_DIR
    timeout_sec = max(1, min(int(timeout_sec or 30), 180))
    try:
        proc = subprocess.run(
            command, shell=True, cwd=str(work_dir),
            capture_output=True, text=True, timeout=timeout_sec,
            encoding="utf-8", errors="replace",
        )
        return {"cwd": str(work_dir), "returncode": proc.returncode, "stdout": proc.stdout[:4000], "stderr": proc.stderr[:2000]}
    except subprocess.TimeoutExpired:
        return {"error": f"คำสั่งทำงานเกินเวลา ({timeout_sec} วินาที)"}
    except Exception as exc:
        return {"error": f"รันคำสั่งไม่สำเร็จ: {exc}"}


def list_open_windows() -> dict[str, Any]:
    if not sys.platform.startswith("win"):
        return {"windows": []}
    try:
        cmd = "Get-Process | Where-Object {$_.MainWindowTitle -ne ''} | Select-Object ProcessName, MainWindowTitle | ConvertTo-Json -Compress"
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=8, encoding="utf-8", errors="replace")
        raw = proc.stdout.strip()
        if not raw:
            return {"windows": []}
        data = json.loads(raw)
        if isinstance(data, dict):
            data = [data]
        return {"count": len(data), "windows": data[:40]}
    except Exception as exc:
        return {"error": f"ดึงรายการหน้าต่างไม่สำเร็จ: {exc}"}


def clipboard_action(action: str = "read", text: str = "") -> dict[str, Any]:
    if action == "write":
        return {"status": "copied" if copy_to_clipboard(text) else "failed"}
    return {"content": read_from_clipboard()}


def check_installed_tools() -> dict[str, Any]:
    tools = ["python", "ffmpeg", "blender", "git", "node", "npm", "code", "yt-dlp", "ollama", "npx"]
    return {"installed": {t: shutil.which(t) is not None for t in tools}}


def get_system_status() -> dict[str, Any]:
    total_gb, avail_gb, used_pct = get_ram_gb()
    usage = shutil.disk_usage(Path.home())
    return {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "safety_mode": STATE["safety_mode"],
        "project_dir": str(STATE["project_dir"]) if STATE["project_dir"] else "(ยังไม่กำหนด)",
        "ram_total_gb": total_gb, "ram_available_gb": avail_gb, "ram_used_percent": used_pct,
        "disk_free": format_size(usage.free), "mcp_connected": list(MCP_MANAGER.clients.keys()),
    }


def run_background_task(name: str, command: str) -> dict[str, Any]:
    return BG_MANAGER.start(name=name, command=command)


def list_background_tasks() -> dict[str, Any]:
    return BG_MANAGER.list_all()


def stop_background_task(task_id: str) -> dict[str, Any]:
    return BG_MANAGER.stop(task_id=task_id)


# ==============================================================================
# FREE-FORM AI CLONING SYSTEM
# ==============================================================================

EMBEDDED_WEB_UI_B64 = "PCFkb2N0eXBlIGh0bWw+CjxodG1sIGxhbmc9InRoIj4KPGhlYWQ+CjxtZXRhIGNoYXJzZXQ9InV0Zi04Ij4KPG1ldGEgbmFtZT0idmlld3BvcnQiIGNvbnRlbnQ9IndpZHRoPWRldmljZS13aWR0aCxpbml0aWFsLXNjYWxlPTEsdmlld3BvcnQtZml0PWNvdmVyLGludGVyYWN0aXZlLXdpZGdldD1yZXNpemVzLWNvbnRlbnQiPgo8bWV0YSBuYW1lPSJ0aGVtZS1jb2xvciIgY29udGVudD0iIzE1MTAyYiI+Cjx0aXRsZT5Mb2NhbCBBSSBTdHVkaW88L3RpdGxlPgo8bGluayByZWw9InByZWNvbm5lY3QiIGhyZWY9Imh0dHBzOi8vZm9udHMuZ29vZ2xlYXBpcy5jb20iPgo8bGluayBocmVmPSJodHRwczovL2ZvbnRzLmdvb2dsZWFwaXMuY29tL2NzczI/ZmFtaWx5PUlCTStQbGV4K1NhbnMrVGhhaStMb29wZWQ6d2dodEA0MDA7NTAwOzYwMCZmYW1pbHk9SmV0QnJhaW5zK01vbm86d2dodEA0MDA7NjAwJmZhbWlseT1NaXRyOndnaHRANDAwOzUwMCZkaXNwbGF5PXN3YXAiIHJlbD0ic3R5bGVzaGVldCIgbWVkaWE9InByaW50IiBvbmxvYWQ9InRoaXMubWVkaWE9J2FsbCciPgo8c3R5bGU+Cjpyb290ewogIGNvbG9yLXNjaGVtZTpkYXJrOwogIC0tYmc6IzE1MTAyYjsgLS1zaWRlOiMxMTBjMjU7IC0tc3VyZmFjZTojMjAxODQxOyAtLXN1cmZhY2UtMjojMmIyMjU1OyAtLXN1cmZhY2UtMzojMzYyYzY4OyAtLWxpbmU6IzNhMzA2YjsgLS1saW5lLTI6IzRiNDA4NjsKICAtLXRleHQ6I2YzZjBmZjsgLS1zb2Z0OiNiMGE4ZDg7IC0tZGltOiM4MDc3YjM7IC0tYWNjZW50OiNiN2E2ZmY7IC0tdmlvbGV0OiM5Yzg2ZmY7IC0tcGluazojZmY3ZWI5OyAtLXBlYWNoOiNmZmIxNzY7IC0tbWludDojNWZlM2M0OyAtLXJlZDojZmY4YTk4OyAtLWFtYmVyOiNmZmQyN2E7CiAgLS1nbG93LWE6cmdiYSgxMzQsMTAwLDI1NSwuMjgpOyAtLWdsb3ctYjpyZ2JhKDY5LDIxMiwxOTAsLjE0KTsgLS1nbG93LWM6cmdiYSgyNTUsMTI2LDE4NSwuMTQpOwogIC0tZ3JhZDpsaW5lYXItZ3JhZGllbnQoMTM1ZGVnLCM2ZjUyZjUsI2M2NDI4Zik7CiAgLS1zaGFkb3c6MCAxMnB4IDMycHggcmdiYSg2LDMsMjAsLjM0KTsKICAtLWJvZHk6IklCTSBQbGV4IFNhbnMgVGhhaSBMb29wZWQiLHN5c3RlbS11aSxzYW5zLXNlcmlmOwogIC0taGVhZDoiTWl0ciIsIklCTSBQbGV4IFNhbnMgVGhhaSBMb29wZWQiLHN5c3RlbS11aSxzYW5zLXNlcmlmOwogIC0tbW9ubzoiSmV0QnJhaW5zIE1vbm8iLHVpLW1vbm9zcGFjZSxNZW5sbyxDb25zb2xhcyxtb25vc3BhY2U7CiAgLS1jb2RlLWJnOiMxMjBkMjg7IC0tY29kZS1iYXI6IzFkMTY0MjsgLS1jb2RlLWxpbmU6IzM4MmY2YzsKfQo6cm9vdFtkYXRhLXRoZW1lPWxpZ2h0XXsKICBjb2xvci1zY2hlbWU6bGlnaHQ7CiAgLS1iZzojZjZmNGZmOyAtLXNpZGU6I2VkZWFmZDsgLS1zdXJmYWNlOiNmZmZmZmY7IC0tc3VyZmFjZS0yOiNlYmU3ZmY7IC0tc3VyZmFjZS0zOiNkZGQ2ZmY7IC0tbGluZTojZGRkN2Y4OyAtLWxpbmUtMjojYzdiZmYwOwogIC0tdGV4dDojMjMxYjQ3OyAtLXNvZnQ6IzYxNWE4OTsgLS1kaW06IzhhODNhZDsgLS1hY2NlbnQ6IzViM2ZlMDsgLS12aW9sZXQ6IzcxNTdlZTsgLS1waW5rOiNjOTNhN2Q7IC0tcGVhY2g6I2I4NWMxMDsgLS1taW50OiMwYzdkNjc7IC0tcmVkOiNiZDJhNDU7IC0tYW1iZXI6IzlhNjQwMDsKICAtLWdsb3ctYTpyZ2JhKDE0MCwxMDgsMjU1LC4yNCk7IC0tZ2xvdy1iOnJnYmEoNjksMjEyLDE5MCwuMjIpOyAtLWdsb3ctYzpyZ2JhKDI1NSwxNjAsMTMwLC4yNCk7CiAgLS1zaGFkb3c6MCAxMHB4IDI2cHggcmdiYSg3NSw1NSwxNjAsLjEyKTsKfQo6cm9vdFtkYXRhLWFjY2VudD1taW50XXstLXZpb2xldDojMzVjZmFlOy0tYWNjZW50OiM3ZmYwZDY7LS1ncmFkOmxpbmVhci1ncmFkaWVudCgxMzVkZWcsIzE3Yjc5YSwjM2I4MmQ2KTstLWdsb3ctYTpyZ2JhKDUzLDIwNywxNzQsLjI2KX0KOnJvb3RbZGF0YS1hY2NlbnQ9bWludF1bZGF0YS10aGVtZT1saWdodF17LS12aW9sZXQ6IzBmOWY4NTstLWFjY2VudDojMGI3ZDY4Oy0tZ3JhZDpsaW5lYXItZ3JhZGllbnQoMTM1ZGVnLCMwZmE1OGEsIzJjNmZjNCk7LS1nbG93LWE6cmdiYSg1MywyMDcsMTc0LC4yNil9Cjpyb290W2RhdGEtYWNjZW50PXBpbmtdey0tdmlvbGV0OiNmZjdlYjk7LS1hY2NlbnQ6I2ZmYjBkNDstLWdyYWQ6bGluZWFyLWdyYWRpZW50KDEzNWRlZywjZTI0NzhmLCNmZjhhNWMpOy0tZ2xvdy1hOnJnYmEoMjU1LDEyNiwxODUsLjI2KX0KOnJvb3RbZGF0YS1hY2NlbnQ9cGlua11bZGF0YS10aGVtZT1saWdodF17LS12aW9sZXQ6I2Q0NDQ4YTstLWFjY2VudDojYjAyYTZjOy0tZ3JhZDpsaW5lYXItZ3JhZGllbnQoMTM1ZGVnLCNkNDQ0OGEsI2YwN2E0YSk7LS1nbG93LWE6cmdiYSgyNTUsMTI2LDE4NSwuMjYpfQo6cm9vdFtkYXRhLWFjY2VudD1hbWJlcl17LS12aW9sZXQ6I2ZmYjg0ZDstLWFjY2VudDojZmZkOTk0Oy0tZ3JhZDpsaW5lYXItZ3JhZGllbnQoMTM1ZGVnLCNmMDkzMmIsI2UwNTE4YSk7LS1nbG93LWE6cmdiYSgyNTUsMTg0LDc3LC4yNCl9Cjpyb290W2RhdGEtYWNjZW50PWFtYmVyXVtkYXRhLXRoZW1lPWxpZ2h0XXstLXZpb2xldDojZDk4MjBiOy0tYWNjZW50OiM5YTVkMDA7LS1ncmFkOmxpbmVhci1ncmFkaWVudCgxMzVkZWcsI2UwOGExMCwjZDY0NTdmKTstLWdsb3ctYTpyZ2JhKDI1NSwxODQsNzcsLjI4KX0KCip7Ym94LXNpemluZzpib3JkZXItYm94O21hcmdpbjowO3BhZGRpbmc6MH0KW2hpZGRlbl17ZGlzcGxheTpub25lIWltcG9ydGFudH0KaHRtbHtmb250LXNpemU6Y2FsYygxNnB4KnZhcigtLWZzLDEpKX0KaHRtbCxib2R5e2hlaWdodDoxMDAlfQpib2R5e2ZvbnQ6MXJlbS8xLjc1IHZhcigtLWJvZHkpO2NvbG9yOnZhcigtLXRleHQpO292ZXJmbG93OmhpZGRlbjtiYWNrZ3JvdW5kOgogIHJhZGlhbC1ncmFkaWVudCg3MHZtYXggNTV2bWF4IGF0IDc4JSAtMTUlLHZhcigtLWdsb3ctYSksdHJhbnNwYXJlbnQgNjIlKSwKICByYWRpYWwtZ3JhZGllbnQoNjB2bWF4IDQ1dm1heCBhdCAxMCUgMTA4JSx2YXIoLS1nbG93LWIpLHRyYW5zcGFyZW50IDYwJSksCiAgcmFkaWFsLWdyYWRpZW50KDQ1dm1heCA0NXZtYXggYXQgMTA4JSA5NiUsdmFyKC0tZ2xvdy1jKSx0cmFuc3BhcmVudCA2MCUpLAogIHZhcigtLWJnKX0KYnV0dG9uLGlucHV0LHRleHRhcmVhLHNlbGVjdHtmb250OmluaGVyaXQ7Y29sb3I6aW5oZXJpdH0KYnV0dG9ue2N1cnNvcjpwb2ludGVyO2JhY2tncm91bmQ6bm9uZTtib3JkZXI6MH0KYnV0dG9uOmRpc2FibGVke29wYWNpdHk6LjQ7Y3Vyc29yOmRlZmF1bHR9Cjpmb2N1cy12aXNpYmxle291dGxpbmU6MnB4IHNvbGlkIHZhcigtLWFjY2VudCk7b3V0bGluZS1vZmZzZXQ6MnB4fQo6OnNlbGVjdGlvbntiYWNrZ3JvdW5kOnZhcigtLWdsb3ctYSl9Ci5pe3dpZHRoOjE4cHg7aGVpZ2h0OjE4cHg7ZmxleDpub25lO2ZpbGw6bm9uZTtzdHJva2U6Y3VycmVudENvbG9yO3N0cm9rZS13aWR0aDoxLjg7c3Ryb2tlLWxpbmVjYXA6cm91bmQ7c3Ryb2tlLWxpbmVqb2luOnJvdW5kfQo6Oi13ZWJraXQtc2Nyb2xsYmFye3dpZHRoOjhweDtoZWlnaHQ6OHB4fQo6Oi13ZWJraXQtc2Nyb2xsYmFyLXRodW1ie2JhY2tncm91bmQ6dmFyKC0tbGluZSk7Ym9yZGVyLXJhZGl1czo4cHh9Cjo6LXdlYmtpdC1zY3JvbGxiYXItdGh1bWI6aG92ZXJ7YmFja2dyb3VuZDp2YXIoLS1saW5lLTIpfQoKLmFwcHtkaXNwbGF5OmdyaWQ7Z3JpZC10ZW1wbGF0ZS1jb2x1bW5zOjI4OHB4IG1pbm1heCgwLDFmcik7aGVpZ2h0OjEwMHZoO2hlaWdodDoxMDBkdmh9Cgphc2lkZSNzaWRle2Rpc3BsYXk6ZmxleDtmbGV4LWRpcmVjdGlvbjpjb2x1bW47Z2FwOjEycHg7bWluLWhlaWdodDowO3BhZGRpbmc6MTZweCAxMnB4IDEycHg7YmFja2dyb3VuZDp2YXIoLS1zaWRlKTtib3JkZXItcmlnaHQ6MXB4IHNvbGlkIHZhcigtLWxpbmUpfQouYnJhbmR7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6MTBweDtwYWRkaW5nOjAgNnB4O2ZvbnQ6NTAwIDEuMTJyZW0vMS4zIHZhcigtLWhlYWQpfQouYnJhbmQgc21hbGx7bWFyZ2luLWxlZnQ6YXV0bztjb2xvcjp2YXIoLS1kaW0pO2ZvbnQ6NDAwIC43cmVtIHZhcigtLW1vbm8pfQoubWFyaywubXNnLmFzc2lzdGFudDo6YmVmb3Jle2ZsZXg6bm9uZTt3aWR0aDozMHB4O2hlaWdodDozMHB4O2JvcmRlci1yYWRpdXM6NTAlO2JhY2tncm91bmQ6cmFkaWFsLWdyYWRpZW50KGNpcmNsZSBhdCAzMiUgMjglLCNmZmYgMCA2JSxyZ2JhKDI1NSwyNTUsMjU1LDApIDQwJSksY29uaWMtZ3JhZGllbnQoZnJvbSAyMTBkZWcsIzdjNWNmZiwjNDVkNGJlLCNmZmQwOGEsI2ZmN2ViOSwjN2M1Y2ZmKX0KYm9keS5idXN5IC5tYXJrLC5tc2cuYXNzaXN0YW50LmxpdmU6OmJlZm9yZXthbmltYXRpb246c3BpbiAxLjJzIGxpbmVhciBpbmZpbml0ZX0KLm5ld3tkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2p1c3RpZnktY29udGVudDpjZW50ZXI7Z2FwOjhweDtwYWRkaW5nOjExcHggMThweDtib3JkZXItcmFkaXVzOjE0cHg7YmFja2dyb3VuZDp2YXIoLS1ncmFkKTtjb2xvcjojZmZmO2ZvbnQtd2VpZ2h0OjYwMDtib3gtc2hhZG93OjAgOHB4IDIwcHggLThweCB2YXIoLS12aW9sZXQpO3RyYW5zaXRpb246ZmlsdGVyIC4xNXMsdHJhbnNmb3JtIC4xNXN9Ci5uZXc6aG92ZXJ7ZmlsdGVyOmJyaWdodG5lc3MoMS4xKX0KLm5ldzphY3RpdmV7dHJhbnNmb3JtOnNjYWxlKC45OCl9Ci5zZWFyY2h7cG9zaXRpb246cmVsYXRpdmU7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcn0KLnNlYXJjaCAuaXtwb3NpdGlvbjphYnNvbHV0ZTtsZWZ0OjEycHg7Y29sb3I6dmFyKC0tZGltKTtwb2ludGVyLWV2ZW50czpub25lfQouc2VhcmNoIGlucHV0e3dpZHRoOjEwMCU7aGVpZ2h0OjM4cHg7cGFkZGluZzowIDM0cHggMCAzOHB4O2JvcmRlci1yYWRpdXM6MTJweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7b3V0bGluZTowO2ZvbnQtc2l6ZTouOXJlbTt0cmFuc2l0aW9uOmJvcmRlci1jb2xvciAuMTVzLGJveC1zaGFkb3cgLjE1c30KLnNlYXJjaCBpbnB1dDpmb2N1c3tib3JkZXItY29sb3I6dmFyKC0tdmlvbGV0KTtib3gtc2hhZG93OjAgMCAwIDNweCB2YXIoLS1nbG93LWEpfQouc2VhcmNoIGlucHV0OjpwbGFjZWhvbGRlcntjb2xvcjp2YXIoLS1kaW0pfQouc2VhcmNoIGJ1dHRvbntwb3NpdGlvbjphYnNvbHV0ZTtyaWdodDo0cHg7ZGlzcGxheTpncmlkO3BsYWNlLWl0ZW1zOmNlbnRlcjt3aWR0aDozMHB4O2hlaWdodDozMHB4O2JvcmRlci1yYWRpdXM6NTAlO2NvbG9yOnZhcigtLXNvZnQpfQouY2hhdHN7ZmxleDoxO292ZXJmbG93LXk6YXV0bzttYXJnaW46MCAtNHB4O3BhZGRpbmc6MCA0cHh9Ci5jaGF0cyBoNHttYXJnaW46MTJweCA4cHggNHB4O2NvbG9yOnZhcigtLWRpbSk7Zm9udDo1MDAgLjcycmVtLzEuNCB2YXIoLS1ib2R5KTtsZXR0ZXItc3BhY2luZzouMDRlbX0KLmNoYXRzIGg0OmZpcnN0LWNoaWxke21hcmdpbi10b3A6MnB4fQouY2hhdHtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO21hcmdpbi1ib3R0b206MnB4O2JvcmRlci1yYWRpdXM6MTJweDtjb2xvcjp2YXIoLS1zb2Z0KTt0cmFuc2l0aW9uOmJhY2tncm91bmQgLjEyc30KLmNoYXQ6aG92ZXJ7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKX0KLmNoYXQub257YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlLTIpO2NvbG9yOnZhcigtLXRleHQpO2JveC1zaGFkb3c6aW5zZXQgM3B4IDAgdmFyKC0tdmlvbGV0KX0KLmNoYXQgLm9wZW57ZmxleDoxO21pbi13aWR0aDowO3BhZGRpbmc6OHB4IDhweCA4cHggMTJweDt0ZXh0LWFsaWduOmxlZnQ7d2hpdGUtc3BhY2U6bm93cmFwO292ZXJmbG93OmhpZGRlbjt0ZXh0LW92ZXJmbG93OmVsbGlwc2lzfQouY2hhdCAub3BlbiBzbWFsbHtkaXNwbGF5OmJsb2NrO292ZXJmbG93OmhpZGRlbjt0ZXh0LW92ZXJmbG93OmVsbGlwc2lzO2NvbG9yOnZhcigtLWRpbSk7Zm9udC1zaXplOi43NHJlbTtsaW5lLWhlaWdodDoxLjR9Ci5jaGF0IC5yb3ctYWN0e2Rpc3BsYXk6ZmxleDtvcGFjaXR5OjA7dHJhbnNpdGlvbjpvcGFjaXR5IC4xMnN9Ci5jaGF0OmhvdmVyIC5yb3ctYWN0LC5jaGF0OmZvY3VzLXdpdGhpbiAucm93LWFjdCwuY2hhdC5vbiAucm93LWFjdHtvcGFjaXR5OjF9Ci5jaGF0IC5yb3ctYWN0IGJ1dHRvbntkaXNwbGF5OmdyaWQ7cGxhY2UtaXRlbXM6Y2VudGVyO3dpZHRoOjMwcHg7aGVpZ2h0OjMwcHg7Ym9yZGVyLXJhZGl1czo5cHg7Y29sb3I6dmFyKC0tc29mdCl9Ci5jaGF0IC5yb3ctYWN0IGJ1dHRvbjpob3Zlcntjb2xvcjp2YXIoLS10ZXh0KTtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMyl9Ci5jaGF0IC5yb3ctYWN0IC5kZWw6aG92ZXJ7Y29sb3I6dmFyKC0tcmVkKX0KLm5vbmV7cGFkZGluZzoxOHB4IDEwcHg7Y29sb3I6dmFyKC0tZGltKTt0ZXh0LWFsaWduOmNlbnRlcjtmb250LXNpemU6Ljg4cmVtfQouc2lkZS1mb290e2Rpc3BsYXk6ZmxleDtnYXA6OHB4fQouZ2hvc3R7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtqdXN0aWZ5LWNvbnRlbnQ6Y2VudGVyO2dhcDo4cHg7cGFkZGluZzo5cHggMTZweDtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2JvcmRlci1yYWRpdXM6MTRweDt0cmFuc2l0aW9uOmJhY2tncm91bmQgLjE1cyxib3JkZXItY29sb3IgLjE1c30KLmdob3N0OmhvdmVye2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKTtib3JkZXItY29sb3I6dmFyKC0tbGluZS0yKX0KLnNpZGUtZm9vdCAuZ2hvc3R7ZmxleDoxfQoKbWFpbntwb3NpdGlvbjpyZWxhdGl2ZTtkaXNwbGF5OmZsZXg7ZmxleC1kaXJlY3Rpb246Y29sdW1uO21pbi13aWR0aDowO21pbi1oZWlnaHQ6MH0KaGVhZGVye2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjhweDtwYWRkaW5nOjEycHggMTRweH0KLnBpbGx7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6OXB4O2hlaWdodDozNnB4O3BhZGRpbmc6MCAxNHB4O2JvcmRlci1yYWRpdXM6OTlweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7Zm9udC1zaXplOi44NnJlbTt3aGl0ZS1zcGFjZTpub3dyYXB9Ci5zdGF0dXN7bWluLXdpZHRoOjA7Y29sb3I6dmFyKC0tc29mdCl9Ci5zdGF0dXMgc3BhbntvdmVyZmxvdzpoaWRkZW47dGV4dC1vdmVyZmxvdzplbGxpcHNpc30KLmRvdHt3aWR0aDo4cHg7aGVpZ2h0OjhweDtmbGV4Om5vbmU7Ym9yZGVyLXJhZGl1czo1MCU7YmFja2dyb3VuZDp2YXIoLS1yZWQpfQouZG90Lm9re2JhY2tncm91bmQ6dmFyKC0tbWludCk7Ym94LXNoYWRvdzowIDAgMCAzcHggcmdiYSg2OSwyMTIsMTkwLC4yNSl9Ci5kb3Qud2FpdHtiYWNrZ3JvdW5kOnZhcigtLXBlYWNoKTthbmltYXRpb246YmxpbmsgMXMgZWFzZS1pbi1vdXQgaW5maW5pdGUgYWx0ZXJuYXRlfQouc3BhY2Vye2ZsZXg6MX0KLm1ldGVyOmhhcyguc3BlZWQ6ZW1wdHkpe2Rpc3BsYXk6bm9uZX0KI3RyYWNle2Rpc3BsYXk6YmxvY2s7d2lkdGg6NjRweDtoZWlnaHQ6MjBweDtjb2xvcjp2YXIoLS1taW50KX0KLnNwZWVke2ZvbnQ6NTAwIC44NnJlbSB2YXIoLS1oZWFkKX0KLmljb24tYnRue3Bvc2l0aW9uOnJlbGF0aXZlO2Rpc3BsYXk6Z3JpZDtwbGFjZS1pdGVtczpjZW50ZXI7ZmxleDpub25lO3dpZHRoOjQwcHg7aGVpZ2h0OjQwcHg7Ym9yZGVyLXJhZGl1czo1MCU7Y29sb3I6dmFyKC0tc29mdCk7dHJhbnNpdGlvbjpiYWNrZ3JvdW5kIC4xNXMsY29sb3IgLjE1c30KLmljb24tYnRuOmhvdmVye2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKTtjb2xvcjp2YXIoLS10ZXh0KX0KLmljb24tYnRuIC5iYWRnZS1ue3Bvc2l0aW9uOmFic29sdXRlO3RvcDozcHg7cmlnaHQ6MnB4O21pbi13aWR0aDoxNnB4O2hlaWdodDoxNnB4O3BhZGRpbmc6MCA0cHg7Ym9yZGVyLXJhZGl1czo5OXB4O2JhY2tncm91bmQ6dmFyKC0tZ3JhZCk7Y29sb3I6I2ZmZjtmb250OjYwMCAuNjJyZW0vMTZweCB2YXIoLS1ib2R5KTt0ZXh0LWFsaWduOmNlbnRlcn0KLmljb24tYnRuIC5zYi1kb3R7cG9zaXRpb246YWJzb2x1dGU7cmlnaHQ6N3B4O2JvdHRvbTo3cHg7d2lkdGg6OHB4O2hlaWdodDo4cHg7Ym9yZGVyLXJhZGl1czo1MCU7YmFja2dyb3VuZDp2YXIoLS1kaW0pO2JvcmRlcjoycHggc29saWQgdmFyKC0tYmcpfQouaWNvbi1idG4gLnNiLWRvdC5va3tiYWNrZ3JvdW5kOnZhcigtLW1pbnQpfQoubWVudXtkaXNwbGF5Om5vbmV9Cjpyb290W2RhdGEtdGhlbWU9bGlnaHRdIC5zdW4sOnJvb3Q6bm90KFtkYXRhLXRoZW1lPWxpZ2h0XSkgLm1vb257ZGlzcGxheTpub25lfQoKI2xvZ3tmbGV4OjE7b3ZlcmZsb3cteTphdXRvO3BhZGRpbmc6MTJweCAxNnB4IDIwcHh9Ci5jb2x7d2lkdGg6MTAwJTttYXgtd2lkdGg6ODAwcHg7bWFyZ2luOjAgYXV0b30KCi5lbXB0eXtwYWRkaW5nLXRvcDpjbGFtcCgwcHgsNHZoLDQ4cHgpO3RleHQtYWxpZ246Y2VudGVyfQoub3Jie3Bvc2l0aW9uOnJlbGF0aXZlO3dpZHRoOjk2cHg7aGVpZ2h0Ojk2cHg7bWFyZ2luOjZweCBhdXRvIDE4cHg7YW5pbWF0aW9uOmZsb2F0IDZzIGVhc2UtaW4tb3V0IGluZmluaXRlfQoub3JiOjpiZWZvcmV7Y29udGVudDoiIjtwb3NpdGlvbjphYnNvbHV0ZTtpbnNldDotNTUlO2JhY2tncm91bmQ6cmFkaWFsLWdyYWRpZW50KGNsb3Nlc3Qtc2lkZSx2YXIoLS1nbG93LWEpLHRyYW5zcGFyZW50KTtwb2ludGVyLWV2ZW50czpub25lfQoub3JiIGl7cG9zaXRpb246YWJzb2x1dGU7aW5zZXQ6MDtib3JkZXItcmFkaXVzOjUwJTtvdmVyZmxvdzpoaWRkZW47aXNvbGF0aW9uOmlzb2xhdGV9Ci5vcmIgaTo6YmVmb3Jle2NvbnRlbnQ6IiI7cG9zaXRpb246YWJzb2x1dGU7aW5zZXQ6LTMwJTtiYWNrZ3JvdW5kOmNvbmljLWdyYWRpZW50KCM3YzVjZmYsIzQ1ZDRiZSwjZmZkMDhhLCNmZjdlYjksIzdjNWNmZik7YW5pbWF0aW9uOnNwaW4gMTBzIGxpbmVhciBpbmZpbml0ZX0KLm9yYiBpOjphZnRlcntjb250ZW50OiIiO3Bvc2l0aW9uOmFic29sdXRlO2luc2V0OjA7Ym9yZGVyLXJhZGl1czo1MCU7YmFja2dyb3VuZDpyYWRpYWwtZ3JhZGllbnQoY2lyY2xlIGF0IDMyJSAyNiUscmdiYSgyNTUsMjU1LDI1NSwuOTUpLHJnYmEoMjU1LDI1NSwyNTUsLjIyKSAyNCUsdHJhbnNwYXJlbnQgNDglKSxyYWRpYWwtZ3JhZGllbnQoY2lyY2xlIGF0IDQyJSAzOCUsdHJhbnNwYXJlbnQgNDIlLHJnYmEoNDAsMTYsMTAwLC42MikgMTAwJSl9Ci5lbXB0eSBoMXtmb250OjUwMCBjbGFtcCgxLjU1cmVtLDUuMnZ3LDIuM3JlbSkvMS40IHZhcigtLWhlYWQpfQouZW1wdHkgcHttYXgtd2lkdGg6MzBlbTttYXJnaW46NnB4IGF1dG8gMjJweDtjb2xvcjp2YXIoLS1zb2Z0KX0KLnN0YXJ0ZXJze2Rpc3BsYXk6Z3JpZDtncmlkLXRlbXBsYXRlLWNvbHVtbnM6cmVwZWF0KDIsbWlubWF4KDAsMWZyKSk7Z2FwOjEycHg7bWF4LXdpZHRoOjY0MHB4O21hcmdpbjowIGF1dG99Ci5zdGFydGVye2Rpc3BsYXk6ZmxleDtmbGV4LWRpcmVjdGlvbjpjb2x1bW47YWxpZ24taXRlbXM6ZmxleC1zdGFydDtnYXA6M3B4O3BhZGRpbmc6MTRweCAxNnB4O2JvcmRlci1yYWRpdXM6MThweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7dGV4dC1hbGlnbjpsZWZ0O3RyYW5zaXRpb246dHJhbnNmb3JtIC4xNXMsYm9yZGVyLWNvbG9yIC4xNXMsYm94LXNoYWRvdyAuMTVzO2FuaW1hdGlvbjpyaXNlIC40NXMgZWFzZS1vdXQgYmFja3dhcmRzO2FuaW1hdGlvbi1kZWxheTpjYWxjKHZhcigtLW4pKjcwbXMpfQouc3RhcnRlcjpob3Zlcnt0cmFuc2Zvcm06dHJhbnNsYXRlWSgtM3B4KTtib3JkZXItY29sb3I6dmFyKC0tYyk7Ym94LXNoYWRvdzowIDEwcHggMjRweCAtMTRweCB2YXIoLS1jKX0KLnN0YXJ0ZXIgLml7d2lkdGg6MjJweDtoZWlnaHQ6MjJweDttYXJnaW4tYm90dG9tOjZweDtjb2xvcjp2YXIoLS1jKX0KLnN0YXJ0ZXIgYntmb250OjUwMCAxcmVtLzEuNSB2YXIoLS1oZWFkKX0KLnN0YXJ0ZXIgc21hbGx7Y29sb3I6dmFyKC0tc29mdCk7Zm9udC1zaXplOi44NHJlbTtsaW5lLWhlaWdodDoxLjU1fQoubGlua3ttYXJnaW4tdG9wOjE4cHg7Y29sb3I6dmFyKC0tc29mdCk7Zm9udC1zaXplOi44OHJlbTt0ZXh0LWRlY29yYXRpb246dW5kZXJsaW5lO3RleHQtdW5kZXJsaW5lLW9mZnNldDo0cHh9CgoubXNne21hcmdpbi1ib3R0b206MjZweDtvdmVyZmxvdy13cmFwOmFueXdoZXJlfQoubXNnLnVzZXJ7ZGlzcGxheTpmbGV4O2ZsZXgtZGlyZWN0aW9uOmNvbHVtbjthbGlnbi1pdGVtczpmbGV4LWVuZDtnYXA6NnB4fQoubXNnLnVzZXIgLmJvZHl7bWF4LXdpZHRoOjg1JTtwYWRkaW5nOjEwcHggMThweDtib3JkZXItcmFkaXVzOjIycHggMjJweCA2cHggMjJweDtiYWNrZ3JvdW5kOnZhcigtLWdyYWQpO2NvbG9yOiNmZmY7d2hpdGUtc3BhY2U6cHJlLXdyYXA7Ym94LXNoYWRvdzp2YXIoLS1zaGFkb3cpfQoubXNnLmFzc2lzdGFudHtkaXNwbGF5OmdyaWQ7Z3JpZC10ZW1wbGF0ZS1jb2x1bW5zOjMwcHggbWlubWF4KDAsMWZyKTtnYXA6MTRweDthbGlnbi1pdGVtczpzdGFydH0KLm1zZy5hc3Npc3RhbnQ6OmJlZm9yZXtjb250ZW50OiIifQoubXNnLmFzc2lzdGFudCAuYm9keT4qKyp7bWFyZ2luLXRvcDoxMnB4fQouYm9keSBoMiwuYm9keSBoMywuYm9keSBoNHtmb250LWZhbWlseTp2YXIoLS1oZWFkKTtmb250LXdlaWdodDo1MDA7bGluZS1oZWlnaHQ6MS40fQouYm9keSB1bCwuYm9keSBvbHtwYWRkaW5nLWxlZnQ6MS40ZW19Ci5ib2R5IGxpOjptYXJrZXJ7Y29sb3I6dmFyKC0tYWNjZW50KX0KLmJvZHkgcHt3aGl0ZS1zcGFjZTpwcmUtd3JhcH0KLmJvZHkgYXtjb2xvcjp2YXIoLS1hY2NlbnQpO3RleHQtdW5kZXJsaW5lLW9mZnNldDozcHh9Ci5ib2R5IGhye2JvcmRlcjowO2JvcmRlci10b3A6MXB4IHNvbGlkIHZhcigtLWxpbmUpfQouYm9keSBibG9ja3F1b3Rle3BhZGRpbmc6NHB4IDE0cHg7Ym9yZGVyLWxlZnQ6M3B4IHNvbGlkIHZhcigtLXZpb2xldCk7Y29sb3I6dmFyKC0tc29mdCk7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXItcmFkaXVzOjAgMTJweCAxMnB4IDB9Ci5ib2R5IDpub3QocHJlKT5jb2Rle3BhZGRpbmc6MnB4IDdweDtib3JkZXItcmFkaXVzOjdweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMik7Zm9udDouODZlbSB2YXIoLS1tb25vKX0KCi5jb2Rle292ZXJmbG93OmhpZGRlbjtib3JkZXItcmFkaXVzOjE2cHg7YmFja2dyb3VuZDp2YXIoLS1jb2RlLWJnKTtjb2xvcjojZWJlN2ZmO2JvcmRlcjoxcHggc29saWQgdmFyKC0tY29kZS1saW5lKTtib3gtc2hhZG93OnZhcigtLXNoYWRvdyl9Ci5jb2RlIC5iYXJ7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6MnB4O3BhZGRpbmc6NnB4IDZweCA2cHggMTJweDtiYWNrZ3JvdW5kOnZhcigtLWNvZGUtYmFyKTtjb2xvcjojYzBiOGVhO2ZvbnQtc2l6ZTouODJyZW19Ci5iYWRnZXttYXJnaW4tcmlnaHQ6OHB4O3BhZGRpbmc6NHB4IDZweDtib3JkZXItcmFkaXVzOjZweDtiYWNrZ3JvdW5kOnZhcigtLWIpO2NvbG9yOiMxNDBmMmM7Zm9udDo2MDAgLjY1cmVtLzEgdmFyKC0tbW9ubyl9Ci5jb2RlIC5uYW1le21pbi13aWR0aDowO21hcmdpbi1yaWdodDphdXRvO292ZXJmbG93OmhpZGRlbjt0ZXh0LW92ZXJmbG93OmVsbGlwc2lzO3doaXRlLXNwYWNlOm5vd3JhcH0KLmNvZGUgLmJhciBidXR0b257ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6NnB4O21pbi13aWR0aDozMnB4O21pbi1oZWlnaHQ6MzJweDtqdXN0aWZ5LWNvbnRlbnQ6Y2VudGVyO3BhZGRpbmc6MCA5cHg7Ym9yZGVyLXJhZGl1czo5cHg7d2hpdGUtc3BhY2U6bm93cmFwO3RyYW5zaXRpb246YmFja2dyb3VuZCAuMTJzfQouY29kZSAuYmFyIGJ1dHRvbjpob3ZlcntiYWNrZ3JvdW5kOiMzNTJhNmU7Y29sb3I6I2ZmZn0KLmNvZGUgLmJhciBidXR0b24ucnVue2NvbG9yOnZhcigtLW1pbnQpfQouY29kZSAuYmFyIGJ1dHRvbi5ydW46ZGlzYWJsZWR7b3BhY2l0eTouMzV9Ci5jb2RlIC5iYXIgLmksLm1ldGEgLml7d2lkdGg6MTVweDtoZWlnaHQ6MTVweH0KLmNvZGUgcHJle292ZXJmbG93LXg6YXV0bztwYWRkaW5nOjE0cHggMTZweDtmb250Oi44NXJlbS8xLjcgdmFyKC0tbW9ubyl9Ci5jb2RlIHByZSBjb2Rle2ZvbnQ6aW5oZXJpdH0KLnQtY3tjb2xvcjojOGI4M2I4O2ZvbnQtc3R5bGU6aXRhbGljfS50LXN7Y29sb3I6Izk4ZThiNH0udC1ue2NvbG9yOiNmZmM1OGN9LnQta3tjb2xvcjojZmY4ZmM2fS50LWZ7Y29sb3I6IzhkZDJmZn0KLnJ1bi1vdXR7bWFyZ2luLXRvcDotNnB4O292ZXJmbG93OmhpZGRlbjtib3JkZXItcmFkaXVzOjAgMCAxNnB4IDE2cHg7YmFja2dyb3VuZDojMGIwODIwO2NvbG9yOiNlNmUxZmY7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1jb2RlLWxpbmUpO2JvcmRlci10b3A6MH0KLnJ1bi1vdXQgaGVhZGVye2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjRweDtmbGV4LXdyYXA6d3JhcDtwYWRkaW5nOjZweCA4cHggNnB4IDE0cHg7YmFja2dyb3VuZDojMTUwZjMzO2ZvbnQtc2l6ZTouOHJlbTtjb2xvcjojYjliMGU2fQoucnVuLW91dCBoZWFkZXIgYntmb250LXdlaWdodDo1MDA7bWFyZ2luLXJpZ2h0OmF1dG87bWluLXdpZHRoOjB9Ci5ydW4tb3V0IGhlYWRlciBidXR0b257ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6NnB4O21pbi1oZWlnaHQ6MzRweDtwYWRkaW5nOjAgMTBweDtib3JkZXItcmFkaXVzOjlweDt3aGl0ZS1zcGFjZTpub3dyYXA7ZmxleDpub25lfQoucnVuLW91dCBoZWFkZXIgYnV0dG9uIHNwYW57d2hpdGUtc3BhY2U6bm93cmFwfQoucnVuLW91dCBoZWFkZXIgYnV0dG9uOmhvdmVye2JhY2tncm91bmQ6IzM1MmE2ZTtjb2xvcjojZmZmfQoucnVuLW91dCBwcmV7bWF4LWhlaWdodDozMjBweDtvdmVyZmxvdzphdXRvO3BhZGRpbmc6MTBweCAxNHB4O2ZvbnQ6LjgycmVtLzEuNiB2YXIoLS1tb25vKTt3aGl0ZS1zcGFjZTpwcmUtd3JhcDt3b3JkLWJyZWFrOmJyZWFrLXdvcmR9Ci5ydW4tb3V0IC5le2NvbG9yOiNmZjlhYTh9Ci5ydW4tb3V0IC5va3tjb2xvcjp2YXIoLS1taW50KX0KLnJ1bi1vdXQgLmJhZHtjb2xvcjp2YXIoLS1yZWQpfQoucnVuLWZpbGVze2Rpc3BsYXk6ZmxleDtmbGV4LXdyYXA6d3JhcDtnYXA6NnB4O3BhZGRpbmc6MCAxMnB4IDEwcHh9Ci5ydW4tZmlsZXMgYnV0dG9ue2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjZweDtwYWRkaW5nOjRweCAxMHB4O2JvcmRlci1yYWRpdXM6MTBweDtiYWNrZ3JvdW5kOiMxZDE2NDI7Y29sb3I6I2NmYzdmNTtmb250LXNpemU6LjhyZW19Ci5ydW4tZmlsZXMgYnV0dG9uOmhvdmVye2JhY2tncm91bmQ6IzM1MmE2ZX0KLnJ1bi1vdXQgLnNwaW57d2lkdGg6MTJweDtoZWlnaHQ6MTJweDtib3JkZXItcmFkaXVzOjUwJTtib3JkZXI6MnB4IHNvbGlkICM1YTRmYTA7Ym9yZGVyLXRvcC1jb2xvcjp2YXIoLS1taW50KTthbmltYXRpb246c3BpbiAuN3MgbGluZWFyIGluZmluaXRlfQoKLnRhYmxle292ZXJmbG93LXg6YXV0bztib3JkZXItcmFkaXVzOjE0cHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpfQp0YWJsZXt3aWR0aDoxMDAlO2JvcmRlci1jb2xsYXBzZTpjb2xsYXBzZX0KdGgsdGR7cGFkZGluZzo4cHggMTRweDt0ZXh0LWFsaWduOmxlZnQ7Ym9yZGVyLWJvdHRvbToxcHggc29saWQgdmFyKC0tbGluZSl9CnRoe2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKTtmb250LXdlaWdodDo2MDB9CnRyOmxhc3QtY2hpbGQgdGR7Ym9yZGVyLWJvdHRvbTowfQpkZXRhaWxze3BhZGRpbmc6OHB4IDE0cHg7Ym9yZGVyLXJhZGl1czoxNHB4O2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Y29sb3I6dmFyKC0tc29mdCk7Zm9udC1zaXplOi45cmVtfQpkZXRhaWxzIGRpdnttYXJnaW4tdG9wOjZweDt3aGl0ZS1zcGFjZTpwcmUtd3JhcH0KLmVycntwYWRkaW5nOjEwcHggMTRweDtib3JkZXItcmFkaXVzOjE0cHg7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1yZWQpO2NvbG9yOnZhcigtLXJlZCl9Ci5tZXRhe2Rpc3BsYXk6ZmxleDtmbGV4LXdyYXA6d3JhcDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjRweDtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6LjgycmVtfQoubWV0YSBidXR0b257ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6NnB4O3BhZGRpbmc6NHB4IDEwcHg7Ym9yZGVyLXJhZGl1czo5cHh9Ci5tZXRhIGJ1dHRvbjpob3ZlcntiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMik7Y29sb3I6dmFyKC0tdGV4dCl9Ci5tZXRhPnNwYW57bWFyZ2luLWxlZnQ6NnB4fQoucHVsc2V7ZGlzcGxheTppbmxpbmUtYmxvY2s7d2lkdGg6OHB4O2hlaWdodDo4cHg7bWFyZ2luLWxlZnQ6MTRweDtib3JkZXItcmFkaXVzOjUwJTtiYWNrZ3JvdW5kOnZhcigtLWFjY2VudCk7Ym94LXNoYWRvdzotMTRweCAwIHZhcigtLXBpbmspLDE0cHggMCB2YXIoLS1taW50KTthbmltYXRpb246cCAuN3MgZWFzZS1pbi1vdXQgaW5maW5pdGUgYWx0ZXJuYXRlfQoKLmNvbXBvc2Vye3BhZGRpbmc6NnB4IDE2cHggY2FsYygxNHB4ICsgZW52KHNhZmUtYXJlYS1pbnNldC1ib3R0b20pKX0KLm1vZGVze2Rpc3BsYXk6ZmxleDtnYXA6OHB4O21hcmdpbi1ib3R0b206OHB4O292ZXJmbG93LXg6YXV0bztzY3JvbGxiYXItd2lkdGg6bm9uZTtwYWRkaW5nOjJweCAwfQoubW9kZXM6Oi13ZWJraXQtc2Nyb2xsYmFye2Rpc3BsYXk6bm9uZX0KLm1vZGV7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6N3B4O2ZsZXg6bm9uZTtoZWlnaHQ6MzRweDtwYWRkaW5nOjAgMTRweDtib3JkZXItcmFkaXVzOjk5cHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2NvbG9yOnZhcigtLXNvZnQpO2ZvbnQtc2l6ZTouODZyZW07dHJhbnNpdGlvbjpiYWNrZ3JvdW5kIC4xNXMsYm9yZGVyLWNvbG9yIC4xNXMsY29sb3IgLjE1cyx0cmFuc2Zvcm0gLjE1c30KLm1vZGU6aG92ZXJ7Ym9yZGVyLWNvbG9yOnZhcigtLWxpbmUtMik7Y29sb3I6dmFyKC0tdGV4dCl9Ci5tb2RlLm9ue2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKTtib3JkZXItY29sb3I6dmFyKC0tdmlvbGV0KTtjb2xvcjp2YXIoLS10ZXh0KTtib3gtc2hhZG93OjAgMCAwIDNweCB2YXIoLS1nbG93LWEpfQoubW9kZSAuaXt3aWR0aDoxNXB4O2hlaWdodDoxNXB4fQoubW9kZS1oaW50e2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjhweDttYXJnaW46LTJweCAwIDhweDtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6LjgycmVtfQoubW9kZS1oaW50IGJ1dHRvbntwYWRkaW5nOjJweCAxMHB4O2JvcmRlci1yYWRpdXM6OTlweDtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2NvbG9yOnZhcigtLWFjY2VudCl9Ci5tb2RlLWhpbnQgYnV0dG9uOmhvdmVye2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKX0KLmJveHtwb3NpdGlvbjpyZWxhdGl2ZTtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6ZmxleC1lbmQ7Z2FwOjZweDtwYWRkaW5nOjhweDtib3JkZXItcmFkaXVzOjI4cHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2JveC1zaGFkb3c6dmFyKC0tc2hhZG93KTt0cmFuc2l0aW9uOmJvcmRlci1jb2xvciAuMTVzLGJveC1zaGFkb3cgLjE1c30KLmJveDo6YmVmb3Jle2NvbnRlbnQ6IiI7cG9zaXRpb246YWJzb2x1dGU7dG9wOjA7bGVmdDoxNCU7d2lkdGg6NDAlO2hlaWdodDoycHg7YmFja2dyb3VuZDpsaW5lYXItZ3JhZGllbnQoOTBkZWcsdHJhbnNwYXJlbnQsIzQ1ZDRiZSwjZmY3ZWI5LHRyYW5zcGFyZW50KTtvcGFjaXR5OjA7cG9pbnRlci1ldmVudHM6bm9uZX0KLmJveDpmb2N1cy13aXRoaW57Ym9yZGVyLWNvbG9yOnZhcigtLXZpb2xldCk7Ym94LXNoYWRvdzowIDAgMCA0cHggdmFyKC0tZ2xvdy1hKSx2YXIoLS1zaGFkb3cpfQpib2R5LmJ1c3kgLmJveDo6YmVmb3Jle29wYWNpdHk6MTthbmltYXRpb246c2xpZGUgMS41cyBsaW5lYXIgaW5maW5pdGV9CiNpbnB1dHtmbGV4OjE7bWluLXdpZHRoOjA7bWF4LWhlaWdodDoxNjBweDtwYWRkaW5nOjdweCA0cHg7YmFja2dyb3VuZDpub25lO2JvcmRlcjowO291dGxpbmU6MDtyZXNpemU6bm9uZTtsaW5lLWhlaWdodDoxLjZ9CiNpbnB1dDo6cGxhY2Vob2xkZXJ7Y29sb3I6dmFyKC0tc29mdCl9CiNhdHRhY2ggLmksI3NlbmQgLml7d2lkdGg6MjFweDtoZWlnaHQ6MjFweH0KI3NlbmR7ZGlzcGxheTpncmlkO3BsYWNlLWl0ZW1zOmNlbnRlcjtmbGV4Om5vbmU7d2lkdGg6NDBweDtoZWlnaHQ6NDBweDtib3JkZXItcmFkaXVzOjUwJTtiYWNrZ3JvdW5kOnZhcigtLWdyYWQpO2NvbG9yOiNmZmY7dHJhbnNpdGlvbjp0cmFuc2Zvcm0gLjE1cyxmaWx0ZXIgLjE1c30KI3NlbmQ6aG92ZXJ7ZmlsdGVyOmJyaWdodG5lc3MoMS4xKX0KI3NlbmQ6YWN0aXZle3RyYW5zZm9ybTpzY2FsZSguOTQpfQojc2VuZCAuc3RvcC1pLCNzZW5kLnN0b3AgLnNlbmQtaXtkaXNwbGF5Om5vbmV9CiNzZW5kLnN0b3AgLnN0b3AtaXtkaXNwbGF5OmJsb2NrfQoucG9we3Bvc2l0aW9uOmFic29sdXRlO2xlZnQ6OHB4O2JvdHRvbTpjYWxjKDEwMCUgKyA4cHgpO3otaW5kZXg6NDttaW4td2lkdGg6MjMwcHg7cGFkZGluZzo2cHg7Ym9yZGVyLXJhZGl1czoxNnB4O2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1saW5lLTIpO2JveC1zaGFkb3c6dmFyKC0tc2hhZG93KTthbmltYXRpb246cmlzZSAuMTVzIGVhc2Utb3V0fQoucG9wIGJ1dHRvbntkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDoxMHB4O3dpZHRoOjEwMCU7cGFkZGluZzo5cHggMTJweDtib3JkZXItcmFkaXVzOjExcHg7dGV4dC1hbGlnbjpsZWZ0fQoucG9wIGJ1dHRvbjpob3Zlcjpub3QoOmRpc2FibGVkKXtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMil9Ci5wb3Agc21hbGx7ZGlzcGxheTpibG9jaztjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6Ljc2cmVtO2xpbmUtaGVpZ2h0OjEuNH0KLmZpbGVzLCNwZW5kaW5ne2Rpc3BsYXk6ZmxleDtmbGV4LXdyYXA6d3JhcDtnYXA6OHB4fQouZmlsZXN7anVzdGlmeS1jb250ZW50OmZsZXgtZW5kO21heC13aWR0aDo4NSV9CiNwZW5kaW5nOm5vdCg6ZW1wdHkpe21hcmdpbi1ib3R0b206OHB4fQouY2hpcHtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo4cHg7bWF4LXdpZHRoOjEwMCU7cGFkZGluZzo2cHggMTJweDtib3JkZXItcmFkaXVzOjE0cHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2ZvbnQtc2l6ZTouODVyZW07b3ZlcmZsb3ctd3JhcDphbnl3aGVyZX0KLmNoaXA+Lml7Y29sb3I6dmFyKC0tYWNjZW50KX0KLmNoaXAgaW1ne2Rpc3BsYXk6YmxvY2s7bWF4LXdpZHRoOjE2MHB4O21heC1oZWlnaHQ6ODBweDtib3JkZXItcmFkaXVzOjhweH0KLmNoaXAgYnV0dG9ue2Rpc3BsYXk6Z3JpZDtwbGFjZS1pdGVtczpjZW50ZXI7d2lkdGg6MjRweDtoZWlnaHQ6MjRweDtmbGV4Om5vbmU7Ym9yZGVyLXJhZGl1czo1MCU7Y29sb3I6dmFyKC0tc29mdCl9Ci5jaGlwIGJ1dHRvbjpob3Zlcntjb2xvcjp2YXIoLS1yZWQpfQouY2hpcCBzbWFsbHtjb2xvcjp2YXIoLS1kaW0pfQojbm90aWNle3Bvc2l0aW9uOmFic29sdXRlO2xlZnQ6NTAlO2JvdHRvbToxMTJweDt6LWluZGV4OjY7d2lkdGg6bWF4LWNvbnRlbnQ7bWF4LXdpZHRoOmNhbGMoMTAwJSAtIDMycHgpO3BhZGRpbmc6MTBweCAxOHB4O2JvcmRlci1yYWRpdXM6MTRweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UtMik7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1saW5lLTIpO2JveC1zaGFkb3c6dmFyKC0tc2hhZG93KTtmb250LXNpemU6Ljg4cmVtO3RyYW5zZm9ybTp0cmFuc2xhdGVYKC01MCUpO2FuaW1hdGlvbjpyaXNlIC4ycyBlYXNlLW91dH0KI25vdGljZS5iYWR7Ym9yZGVyLWNvbG9yOnZhcigtLXJlZCk7Y29sb3I6dmFyKC0tcmVkKX0KYm9keS5kcmFnIG1haW46OmFmdGVye2NvbnRlbnQ6IuC4p+C4suC4h+C5hOC4n+C4peC5jOC5gOC4nuC4t+C5iOC4reC5geC4meC4miI7cG9zaXRpb246YWJzb2x1dGU7aW5zZXQ6MTJweDt6LWluZGV4OjU7ZGlzcGxheTpncmlkO3BsYWNlLWl0ZW1zOmNlbnRlcjtib3JkZXI6MnB4IGRhc2hlZCB2YXIoLS12aW9sZXQpO2JvcmRlci1yYWRpdXM6MjRweDtiYWNrZ3JvdW5kOnZhcigtLWJnKTtvcGFjaXR5Oi45NTtmb250OjUwMCAxLjNyZW0gdmFyKC0taGVhZCk7cG9pbnRlci1ldmVudHM6bm9uZX0KCmRpYWxvZ3ttYXJnaW46YXV0bzt3aWR0aDptaW4oNTIwcHgsY2FsYygxMDAlIC0gMjRweCkpO21heC1oZWlnaHQ6OTBkdmg7cGFkZGluZzoyMnB4O2JvcmRlci1yYWRpdXM6MjRweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpO2NvbG9yOnZhcigtLXRleHQpO2JvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSk7Ym94LXNoYWRvdzp2YXIoLS1zaGFkb3cpO292ZXJmbG93OmF1dG99CmRpYWxvZ1tvcGVuXXthbmltYXRpb246cmlzZSAuMnMgZWFzZS1vdXR9CmRpYWxvZzo6YmFja2Ryb3B7YmFja2dyb3VuZDpyZ2JhKDEwLDYsMzAsLjY1KX0KZGlhbG9nIGgye21hcmdpbi1ib3R0b206MTRweDtmb250OjUwMCAxLjNyZW0gdmFyKC0taGVhZCl9CmRpYWxvZyBsYWJlbC5me2Rpc3BsYXk6YmxvY2s7bWFyZ2luLWJvdHRvbToxNHB4O2ZvbnQtd2VpZ2h0OjUwMH0KZGlhbG9nIGxhYmVsLmYgc21hbGx7ZGlzcGxheTpibG9jaztjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXdlaWdodDo0MDA7Zm9udC1zaXplOi44cmVtO2xpbmUtaGVpZ2h0OjEuNX0KZGlhbG9nIGlucHV0Om5vdChbdHlwZT1yYW5nZV0pOm5vdChbdHlwZT1jaGVja2JveF0pLGRpYWxvZyB0ZXh0YXJlYSxkaWFsb2cgc2VsZWN0e2Rpc3BsYXk6YmxvY2s7d2lkdGg6MTAwJTttYXJnaW4tdG9wOjZweDtwYWRkaW5nOjlweCAxMnB4O2JvcmRlci1yYWRpdXM6MTJweDtiYWNrZ3JvdW5kOnZhcigtLWJnKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2ZvbnQtd2VpZ2h0OjQwMDtvdXRsaW5lOjB9CmRpYWxvZyBpbnB1dDpmb2N1cyxkaWFsb2cgdGV4dGFyZWE6Zm9jdXMsZGlhbG9nIHNlbGVjdDpmb2N1c3tib3JkZXItY29sb3I6dmFyKC0tdmlvbGV0KTtib3gtc2hhZG93OjAgMCAwIDNweCB2YXIoLS1nbG93LWEpfQpkaWFsb2cgaW5wdXRbdHlwZT1yYW5nZV17ZGlzcGxheTpibG9jazt3aWR0aDoxMDAlO2FjY2VudC1jb2xvcjp2YXIoLS12aW9sZXQpfQpkaWFsb2cgLmNoZWNre2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjEwcHg7bWFyZ2luLWJvdHRvbToxNHB4O2ZvbnQtd2VpZ2h0OjUwMH0KZGlhbG9nIGlucHV0W3R5cGU9Y2hlY2tib3hde3dpZHRoOjE4cHg7aGVpZ2h0OjE4cHg7ZmxleDpub25lO2FjY2VudC1jb2xvcjp2YXIoLS12aW9sZXQpfQouYWN0aW9uc3tkaXNwbGF5OmZsZXg7anVzdGlmeS1jb250ZW50OmZsZXgtZW5kO2dhcDo4cHg7bWFyZ2luLXRvcDo2cHh9Ci5hY3Rpb25zIC5uZXd7cGFkZGluZzo5cHggMjJweH0KLmhpbnR7bWFyZ2luLWJvdHRvbToxMnB4O2NvbG9yOnZhcigtLXNvZnQpO2ZvbnQtc2l6ZTouODZyZW19Ci5oaW50IGNvZGV7cGFkZGluZzoxcHggNnB4O2JvcmRlci1yYWRpdXM6NnB4O2JhY2tncm91bmQ6dmFyKC0tYmcpO2ZvbnQ6LjllbSB2YXIoLS1tb25vKX0KI3ByZXZpZXd7d2lkdGg6bWluKDkyMHB4LGNhbGMoMTAwJSAtIDI0cHgpKTtoZWlnaHQ6ODVkdmg7cGFkZGluZzoxMnB4fQojcHJldmlld1tvcGVuXXtkaXNwbGF5OmZsZXg7ZmxleC1kaXJlY3Rpb246Y29sdW1uO2dhcDoxMHB4fQojcHJldmlldyBmb3Jte2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7anVzdGlmeS1jb250ZW50OnNwYWNlLWJldHdlZW47Z2FwOjEwcHh9CiNmcmFtZXtmbGV4OjE7d2lkdGg6MTAwJTtib3JkZXI6MDtib3JkZXItcmFkaXVzOjE0cHg7YmFja2dyb3VuZDojZmZmfQojdmlld2Vye3dpZHRoOm1pbig4MjBweCxjYWxjKDEwMCUgLSAyNHB4KSk7aGVpZ2h0OjgwZHZoO3BhZGRpbmc6MTRweH0KI3ZpZXdlcltvcGVuXXtkaXNwbGF5OmZsZXg7ZmxleC1kaXJlY3Rpb246Y29sdW1uO2dhcDoxMHB4fQoudmlld2VyLWJhcntkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo2cHh9Ci52aWV3ZXItYmFyIHN0cm9uZ3ttYXJnaW4tcmlnaHQ6YXV0bztvdmVyZmxvdzpoaWRkZW47dGV4dC1vdmVyZmxvdzplbGxpcHNpczt3aGl0ZS1zcGFjZTpub3dyYXB9CiN2aWV3Qm9keXtmbGV4OjE7bWluLWhlaWdodDowO292ZXJmbG93OmF1dG87cGFkZGluZzoxMnB4IDE0cHg7Ym9yZGVyLXJhZGl1czoxNHB4O2JhY2tncm91bmQ6dmFyKC0tY29kZS1iZyk7Y29sb3I6I2ViZTdmZjtmb250Oi44NHJlbS8xLjY1IHZhcigtLW1vbm8pO3doaXRlLXNwYWNlOnByZX0KI3ZpZXdCb2R5IGltZ3ttYXgtd2lkdGg6MTAwJTtoZWlnaHQ6YXV0bztkaXNwbGF5OmJsb2NrO21hcmdpbjphdXRvfQoKI21vZGVsc3t3aWR0aDptaW4oNzYwcHgsY2FsYygxMDAlIC0gMjRweCkpfQojbW9kZWxMaXN0e2Rpc3BsYXk6Z3JpZDtncmlkLXRlbXBsYXRlLWNvbHVtbnM6cmVwZWF0KDIsbWlubWF4KDAsMWZyKSk7Z2FwOjEycHg7bWFyZ2luLWJvdHRvbToxMnB4fQoubW9kZWx7cG9zaXRpb246cmVsYXRpdmU7ZGlzcGxheTpmbGV4O2ZsZXgtZGlyZWN0aW9uOmNvbHVtbjtnYXA6OHB4O3BhZGRpbmc6MTRweDtib3JkZXItcmFkaXVzOjE4cHg7YmFja2dyb3VuZDp2YXIoLS1iZyk7Ym9yZGVyOjFweCBzb2xpZCB2YXIoLS1saW5lKTt0ZXh0LWFsaWduOmxlZnQ7dHJhbnNpdGlvbjpib3JkZXItY29sb3IgLjE1cyx0cmFuc2Zvcm0gLjE1cyxib3gtc2hhZG93IC4xNXN9Ci5tb2RlbC5yZWFkeXtjdXJzb3I6cG9pbnRlcn0KLm1vZGVsLnJlYWR5OmhvdmVye2JvcmRlci1jb2xvcjp2YXIoLS12aW9sZXQpO3RyYW5zZm9ybTp0cmFuc2xhdGVZKC0ycHgpfQoubW9kZWwub257Ym9yZGVyLWNvbG9yOnZhcigtLXZpb2xldCk7Ym94LXNoYWRvdzowIDAgMCAzcHggdmFyKC0tZ2xvdy1hKX0KLm1vZGVsLm9mZntvcGFjaXR5Oi43OH0KLm1vZGVsIC50b3B7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmJhc2VsaW5lO2dhcDo4cHh9Ci5tb2RlbCBie2ZvbnQ6NTAwIDEuMTJyZW0vMS40IHZhcigtLWhlYWQpfQoubW9kZWwgLnNpemV7Y29sb3I6dmFyKC0tYWNjZW50KTtmb250OjUwMCAuOHJlbSB2YXIoLS1tb25vKX0KLm1vZGVsIC50YWd7bWFyZ2luLWxlZnQ6YXV0bztwYWRkaW5nOjJweCA5cHg7Ym9yZGVyLXJhZGl1czo5OXB4O2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKTtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6LjcycmVtO3doaXRlLXNwYWNlOm5vd3JhcH0KLm1vZGVsIC50YWcuaG90e2JhY2tncm91bmQ6dmFyKC0tZ3JhZCk7Y29sb3I6I2ZmZn0KLm1vZGVsIC50YWcub2t7YmFja2dyb3VuZDpyZ2JhKDY5LDIxMiwxOTAsLjE2KTtjb2xvcjp2YXIoLS1taW50KX0KLm1vZGVsIC50YWcud2FpdHtiYWNrZ3JvdW5kOnJnYmEoMjU1LDE3NywxMTgsLjE2KTtjb2xvcjp2YXIoLS1wZWFjaCl9Ci5tb2RlbCAudGFnLmJhZHtiYWNrZ3JvdW5kOnJnYmEoMjU1LDEzOCwxNTIsLjE2KTtjb2xvcjp2YXIoLS1yZWQpfQoubW9kZWwgcHtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6Ljg0cmVtO2xpbmUtaGVpZ2h0OjEuNTV9Ci5zdGF0c3tkaXNwbGF5OmZsZXg7ZmxleC13cmFwOndyYXA7Z2FwOjZweDtmb250LXNpemU6Ljc2cmVtO2NvbG9yOnZhcigtLXNvZnQpfQouc3RhdHMgc3BhbntkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo1cHg7cGFkZGluZzoycHggOXB4O2JvcmRlci1yYWRpdXM6OTlweDtiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpfQouc3RhdHMgLml7d2lkdGg6MTJweDtoZWlnaHQ6MTJweH0KLnN0YXRzIC5saXZle2NvbG9yOnZhcigtLW1pbnQpfQouYmFyc3tkaXNwbGF5OmlubGluZS1mbGV4O2dhcDoycHh9Ci5iYXJzIGl7d2lkdGg6NHB4O2hlaWdodDoxMHB4O2JvcmRlci1yYWRpdXM6MnB4O2JhY2tncm91bmQ6dmFyKC0tbGluZS0yKX0KLmJhcnMgaS5vbntiYWNrZ3JvdW5kOnZhcigtLW1pbnQpfQoubW9kZWwgLmNtZHtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo4cHg7cGFkZGluZzo2cHggMTBweDtib3JkZXItcmFkaXVzOjEwcHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtmb250Oi43OHJlbSB2YXIoLS1tb25vKTtjb2xvcjp2YXIoLS1zb2Z0KX0KLm1vZGVsIC5jbWQgY29kZXtmbGV4OjE7b3ZlcmZsb3c6aGlkZGVuO3RleHQtb3ZlcmZsb3c6ZWxsaXBzaXM7d2hpdGUtc3BhY2U6bm93cmFwfQoubW9kZWwgLmNtZCBidXR0b257ZGlzcGxheTpncmlkO3BsYWNlLWl0ZW1zOmNlbnRlcjt3aWR0aDoyNnB4O2hlaWdodDoyNnB4O2JvcmRlci1yYWRpdXM6OHB4fQoubW9kZWwgLmNtZCBidXR0b246aG92ZXJ7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlLTIpO2NvbG9yOnZhcigtLXRleHQpfQoKI3NldHRpbmdze3dpZHRoOm1pbig1NjBweCxjYWxjKDEwMCUgLSAyNHB4KSk7cGFkZGluZzowfQojc2V0dGluZ3MgZm9ybXtkaXNwbGF5OmZsZXg7ZmxleC1kaXJlY3Rpb246Y29sdW1uO21heC1oZWlnaHQ6OTBkdmh9CiNzZXR0aW5ncyBoMntwYWRkaW5nOjIwcHggMjJweCAwO21hcmdpbi1ib3R0b206MTBweH0KLnRhYnN7ZGlzcGxheTpmbGV4O2dhcDo0cHg7cGFkZGluZzowIDE2cHg7Ym9yZGVyLWJvdHRvbToxcHggc29saWQgdmFyKC0tbGluZSk7b3ZlcmZsb3cteDphdXRvO3Njcm9sbGJhci13aWR0aDpub25lfQoudGFiczo6LXdlYmtpdC1zY3JvbGxiYXJ7ZGlzcGxheTpub25lfQoudGFie2ZsZXg6bm9uZTtwYWRkaW5nOjEwcHggMTRweDtib3JkZXItYm90dG9tOjJweCBzb2xpZCB0cmFuc3BhcmVudDtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6LjlyZW07dHJhbnNpdGlvbjpjb2xvciAuMTVzLGJvcmRlci1jb2xvciAuMTVzfQoudGFiOmhvdmVye2NvbG9yOnZhcigtLXRleHQpfQoudGFiLm9ue2NvbG9yOnZhcigtLXRleHQpO2JvcmRlci1jb2xvcjp2YXIoLS12aW9sZXQpfQoucGFuZXtmbGV4OjE7bWluLWhlaWdodDowO292ZXJmbG93LXk6YXV0bztwYWRkaW5nOjE4cHggMjJweCA2cHg7bWluLWhlaWdodDozMDBweH0KLnBhbmVbaGlkZGVuXXtkaXNwbGF5Om5vbmV9CiNzZXR0aW5ncyAuYWN0aW9uc3twYWRkaW5nOjEycHggMjJweCAxOHB4O21hcmdpbjowO2JvcmRlci10b3A6MXB4IHNvbGlkIHZhcigtLWxpbmUpfQouc2Vne2Rpc3BsYXk6ZmxleDtnYXA6NnB4O21hcmdpbi10b3A6NnB4fQouc2VnIGJ1dHRvbntmbGV4OjE7cGFkZGluZzo4cHggNnB4O2JvcmRlci1yYWRpdXM6MTJweDtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2JhY2tncm91bmQ6dmFyKC0tYmcpO2ZvbnQtc2l6ZTouODhyZW07Zm9udC13ZWlnaHQ6NDAwfQouc2VnIGJ1dHRvbi5vbntib3JkZXItY29sb3I6dmFyKC0tdmlvbGV0KTtib3gtc2hhZG93OjAgMCAwIDNweCB2YXIoLS1nbG93LWEpO2ZvbnQtd2VpZ2h0OjUwMH0KLnN3YXRjaHtkaXNwbGF5OmZsZXg7Z2FwOjEwcHg7bWFyZ2luLXRvcDo4cHh9Ci5zd2F0Y2ggYnV0dG9ue3dpZHRoOjM0cHg7aGVpZ2h0OjM0cHg7Ym9yZGVyLXJhZGl1czo1MCU7Ym9yZGVyOjJweCBzb2xpZCB0cmFuc3BhcmVudDtiYWNrZ3JvdW5kOnZhcigtLWMpO3RyYW5zaXRpb246dHJhbnNmb3JtIC4xNXN9Ci5zd2F0Y2ggYnV0dG9uLm9ue2JvcmRlci1jb2xvcjp2YXIoLS10ZXh0KTt0cmFuc2Zvcm06c2NhbGUoMS4xMil9Ci5zYi10ZXN0e2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjEwcHg7bWFyZ2luOi00cHggMCAxNHB4O2ZvbnQtc2l6ZTouODZyZW07Y29sb3I6dmFyKC0tc29mdCl9Ci5yb3ctYnRuc3tkaXNwbGF5OmZsZXg7ZmxleC13cmFwOndyYXA7Z2FwOjhweDttYXJnaW4tYm90dG9tOjE0cHh9Ci5yb3ctYnRucyAuZ2hvc3R7cGFkZGluZzo3cHggMTRweDtmb250LXNpemU6Ljg4cmVtfQoucm93LWJ0bnMgLmRhbmdlcntjb2xvcjp2YXIoLS1yZWQpfQoKI3dze3Bvc2l0aW9uOmZpeGVkO3RvcDowO3JpZ2h0OjA7Ym90dG9tOjA7ei1pbmRleDo1O2Rpc3BsYXk6ZmxleDtmbGV4LWRpcmVjdGlvbjpjb2x1bW47Z2FwOjEwcHg7d2lkdGg6bWluKDQwMHB4LDEwMHZ3KTtwYWRkaW5nOjE0cHg7YmFja2dyb3VuZDp2YXIoLS1zaWRlKTtib3JkZXItbGVmdDoxcHggc29saWQgdmFyKC0tbGluZSk7Ym94LXNoYWRvdzp2YXIoLS1zaGFkb3cpO3RyYW5zZm9ybTp0cmFuc2xhdGVYKDEwNSUpO3Zpc2liaWxpdHk6aGlkZGVuO3RyYW5zaXRpb246dHJhbnNmb3JtIC4yMnMgY3ViaWMtYmV6aWVyKC4yLC44LC4yLDEpLHZpc2liaWxpdHkgLjIyc30KYm9keS53c29wZW4gI3dze3RyYW5zZm9ybTpub25lO3Zpc2liaWxpdHk6dmlzaWJsZX0KLndzLWhlYWR7ZGlzcGxheTpmbGV4O2FsaWduLWl0ZW1zOmNlbnRlcjtnYXA6OHB4fQoud3MtaGVhZCBoM3ttYXJnaW4tcmlnaHQ6YXV0bztmb250OjUwMCAxLjFyZW0gdmFyKC0taGVhZCl9Ci53cy1zdGF0ZXtkaXNwbGF5OmZsZXg7YWxpZ24taXRlbXM6Y2VudGVyO2dhcDo4cHg7cGFkZGluZzo4cHggMTJweDtib3JkZXItcmFkaXVzOjEycHg7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtmb250LXNpemU6Ljg0cmVtO2NvbG9yOnZhcigtLXNvZnQpfQoud3MtdG9vbHN7ZGlzcGxheTpmbGV4O2dhcDo2cHg7ZmxleC13cmFwOndyYXB9Ci53cy10b29scyAuZ2hvc3R7cGFkZGluZzo2cHggMTJweDtmb250LXNpemU6Ljg0cmVtO2JvcmRlci1yYWRpdXM6MTFweH0KI3dzTGlzdHtmbGV4OjE7bWluLWhlaWdodDowO292ZXJmbG93LXk6YXV0bztsaXN0LXN0eWxlOm5vbmU7bWFyZ2luOjAgLTRweDtwYWRkaW5nOjAgNHB4fQojd3NMaXN0IGxpe2Rpc3BsYXk6ZmxleDthbGlnbi1pdGVtczpjZW50ZXI7Z2FwOjZweDtwYWRkaW5nOjZweCA2cHggNnB4IDEwcHg7Ym9yZGVyLXJhZGl1czoxMnB4O2FuaW1hdGlvbjpyaXNlIC4ycyBlYXNlLW91dH0KI3dzTGlzdCBsaTpob3ZlcntiYWNrZ3JvdW5kOnZhcigtLXN1cmZhY2UpfQojd3NMaXN0IC5maXtkaXNwbGF5OmdyaWQ7cGxhY2UtaXRlbXM6Y2VudGVyO2ZsZXg6bm9uZTt3aWR0aDozMnB4O2hlaWdodDozMnB4O2JvcmRlci1yYWRpdXM6OXB4O2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZS0yKTtjb2xvcjp2YXIoLS1hY2NlbnQpfQojd3NMaXN0IC5ubXtmbGV4OjE7bWluLXdpZHRoOjA7dGV4dC1hbGlnbjpsZWZ0fQojd3NMaXN0IC5ubSBie2Rpc3BsYXk6YmxvY2s7b3ZlcmZsb3c6aGlkZGVuO3RleHQtb3ZlcmZsb3c6ZWxsaXBzaXM7d2hpdGUtc3BhY2U6bm93cmFwO2ZvbnQtd2VpZ2h0OjUwMDtmb250LXNpemU6LjlyZW19CiN3c0xpc3QgLm5tIHNtYWxse2NvbG9yOnZhcigtLWRpbSk7Zm9udC1zaXplOi43NHJlbX0KI3dzTGlzdCAuYWN0c3tkaXNwbGF5OmZsZXh9CiN3c0xpc3QgLmFjdHMgYnV0dG9ue2Rpc3BsYXk6Z3JpZDtwbGFjZS1pdGVtczpjZW50ZXI7d2lkdGg6MzBweDtoZWlnaHQ6MzBweDtib3JkZXItcmFkaXVzOjlweDtjb2xvcjp2YXIoLS1zb2Z0KX0KI3dzTGlzdCAuYWN0cyBidXR0b246aG92ZXJ7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlLTMpO2NvbG9yOnZhcigtLXRleHQpfQojd3NMaXN0IC5hY3RzIC5kZWw6aG92ZXJ7Y29sb3I6dmFyKC0tcmVkKX0KLndzLWRyb3B7cGFkZGluZzoxOHB4O2JvcmRlcjoycHggZGFzaGVkIHZhcigtLWxpbmUpO2JvcmRlci1yYWRpdXM6MTZweDt0ZXh0LWFsaWduOmNlbnRlcjtjb2xvcjp2YXIoLS1zb2Z0KTtmb250LXNpemU6Ljg4cmVtfQoud3MtZHJvcC5vdmVye2JvcmRlci1jb2xvcjp2YXIoLS12aW9sZXQpO2JhY2tncm91bmQ6dmFyKC0tc3VyZmFjZSl9Cgouc2hhZGV7ZGlzcGxheTpub25lfQpAbWVkaWEgKG1heC13aWR0aDo3NjBweCl7CiAgLmFwcHtncmlkLXRlbXBsYXRlLWNvbHVtbnM6bWlubWF4KDAsMWZyKX0KICBhc2lkZSNzaWRle3Bvc2l0aW9uOmZpeGVkO2luc2V0OjAgYXV0byAwIDA7ei1pbmRleDozO3dpZHRoOm1pbigzMTBweCw4NnZ3KTt0cmFuc2Zvcm06dHJhbnNsYXRlWCgtMTAwJSk7dmlzaWJpbGl0eTpoaWRkZW47dHJhbnNpdGlvbjp0cmFuc2Zvcm0gLjJzLHZpc2liaWxpdHkgLjJzfQogIGJvZHkubmF2IGFzaWRlI3NpZGV7dHJhbnNmb3JtOm5vbmU7dmlzaWJpbGl0eTp2aXNpYmxlfQogIGJvZHkubmF2IC5zaGFkZSxib2R5Lndzb3BlbiAuc2hhZGV7ZGlzcGxheTpibG9jaztwb3NpdGlvbjpmaXhlZDtpbnNldDowO3otaW5kZXg6MjtiYWNrZ3JvdW5kOnJnYmEoMTAsNiwzMCwuNTUpfQogIGJvZHkud3NvcGVuIC5zaGFkZXt6LWluZGV4OjR9CiAgLm1lbnV7ZGlzcGxheTpncmlkfQogIGhlYWRlcntnYXA6NnB4O3BhZGRpbmc6MTBweH0KICAucGlsbHtwYWRkaW5nOjAgMTFweH0KICAjdHJhY2V7d2lkdGg6MzRweH0KICAubXNnLmFzc2lzdGFudHtncmlkLXRlbXBsYXRlLWNvbHVtbnM6bWlubWF4KDAsMWZyKTtnYXA6OHB4fQogIC5tc2cuYXNzaXN0YW50OjpiZWZvcmV7d2lkdGg6MjJweDtoZWlnaHQ6MjJweH0KICAuY29kZSAuYmFyIGJ1dHRvbiBzcGFue2Rpc3BsYXk6bm9uZX0KICAuY29kZSAuYmFyIGJ1dHRvbi5kb25lIHNwYW57ZGlzcGxheTppbmxpbmV9CiAgLnN0YXJ0ZXJ7cGFkZGluZzoxMnB4fQogICNtb2RlbExpc3R7Z3JpZC10ZW1wbGF0ZS1jb2x1bW5zOm1pbm1heCgwLDFmcil9CiAgI3dze3dpZHRoOjEwMHZ3O3RvcDphdXRvO2hlaWdodDo4MmR2aDtib3JkZXItbGVmdDowO2JvcmRlci10b3A6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2JvcmRlci1yYWRpdXM6MjJweCAyMnB4IDAgMDt0cmFuc2Zvcm06dHJhbnNsYXRlWSgxMDUlKX0KICAuY2hhdCAucm93LWFjdHtvcGFjaXR5OjF9CiAgZGlhbG9ne3BhZGRpbmc6MThweH0KfQpAbWVkaWEgKG1heC13aWR0aDo0MzBweCl7I3RyYWNle2Rpc3BsYXk6bm9uZX19CmJ1dHRvbixzdW1tYXJ5e3RvdWNoLWFjdGlvbjptYW5pcHVsYXRpb247LXdlYmtpdC10YXAtaGlnaGxpZ2h0LWNvbG9yOnRyYW5zcGFyZW50fQojbG9nLC5jaGF0cyxkaWFsb2csI3dzTGlzdHtvdmVyc2Nyb2xsLWJlaGF2aW9yOmNvbnRhaW59Ci5tc2c6bnRoLWxhc3QtY2hpbGQobis5KXtjb250ZW50LXZpc2liaWxpdHk6YXV0bztjb250YWluLWludHJpbnNpYy1zaXplOmF1dG8gMTYwcHh9CmJ1dHRvbi5zdGF0dXN7Y3Vyc29yOnBvaW50ZXJ9CmJ1dHRvbi5zdGF0dXM6aG92ZXJ7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlLTIpO2NvbG9yOnZhcigtLXRleHQpfQpidXR0b24uc3RhdHVzIC5pe3dpZHRoOjE0cHg7aGVpZ2h0OjE0cHh9CiN0b0JvdHRvbXtwb3NpdGlvbjphYnNvbHV0ZTtyaWdodDoxNnB4O2JvdHRvbToxNTBweDt6LWluZGV4OjE7YmFja2dyb3VuZDp2YXIoLS1zdXJmYWNlKTtib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUpO2JveC1zaGFkb3c6dmFyKC0tc2hhZG93KTthbmltYXRpb246cmlzZSAuMnMgZWFzZS1vdXR9CmJvZHkuYnVzeSAuY29kZSAuYmFyIGJ1dHRvbi5ydW57b3BhY2l0eTouMzU7cG9pbnRlci1ldmVudHM6bm9uZX0KQG1lZGlhKG1heC13aWR0aDo0ODBweCl7LnJ1bi1vdXQgaGVhZGVyIGJ1dHRvbiBzcGFue2Rpc3BsYXk6bm9uZX0ucnVuLW91dCBoZWFkZXIgYnV0dG9uW2RhdGEtcnVuPWFza10gc3BhbiwucnVuLW91dCBoZWFkZXIgYnV0dG9uW2RhdGEtcnVuPXN0b3BdIHNwYW57ZGlzcGxheTppbmxpbmV9fQpAa2V5ZnJhbWVzIHNwaW57dG97dHJhbnNmb3JtOnJvdGF0ZSgxdHVybil9fQpAa2V5ZnJhbWVzIGZsb2F0ezUwJXt0cmFuc2Zvcm06dHJhbnNsYXRlWSgtNnB4KX19CkBrZXlmcmFtZXMgcmlzZXtmcm9te29wYWNpdHk6MDt0cmFuc2Zvcm06dHJhbnNsYXRlWSgxMHB4KX19CkBrZXlmcmFtZXMgc2xpZGV7ZnJvbXt0cmFuc2Zvcm06dHJhbnNsYXRlWCgtMTAwJSl9dG97dHJhbnNmb3JtOnRyYW5zbGF0ZVgoMjUwJSl9fQpAa2V5ZnJhbWVzIHB7dG97b3BhY2l0eTouMzU7dHJhbnNmb3JtOnRyYW5zbGF0ZVkoLTRweCl9fQpAa2V5ZnJhbWVzIGJsaW5re3Rve29wYWNpdHk6LjQ1fX0KQG1lZGlhIChwcmVmZXJzLXJlZHVjZWQtbW90aW9uOnJlZHVjZSl7KiwqOjpiZWZvcmUsKjo6YWZ0ZXJ7YW5pbWF0aW9uOm5vbmUhaW1wb3J0YW50O3RyYW5zaXRpb246bm9uZSFpbXBvcnRhbnR9fQo6cm9vdFtkYXRhLXJlZHVjZT10cnVlXSAqLDpyb290W2RhdGEtcmVkdWNlPXRydWVdICo6OmJlZm9yZSw6cm9vdFtkYXRhLXJlZHVjZT10cnVlXSAqOjphZnRlcnthbmltYXRpb246bm9uZSFpbXBvcnRhbnQ7dHJhbnNpdGlvbjpub25lIWltcG9ydGFudH0KCi8qID09PSBMb2NhbEFJIHY5IEJhY2tlbmQgSW50ZWdyYXRpb24gPT09ICovCi5sYXMtYnRuIHsgZGlzcGxheTppbmxpbmUtZmxleDsgYWxpZ24taXRlbXM6Y2VudGVyOyBnYXA6NXB4OyBoZWlnaHQ6MzBweDsgcGFkZGluZzowIDEwcHg7IGJvcmRlci1yYWRpdXM6OTk5cHg7IGJvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSwgcmdiYSgxMjgsMTI4LDEyOCwuMjUpKTsgYmFja2dyb3VuZDp2YXIoLS1wYW5lbCwgcmdiYSgxMjgsMTI4LDEyOCwuMDgpKTsgY29sb3I6dmFyKC0tZmcsIGluaGVyaXQpOyBmb250OmluaGVyaXQ7IGZvbnQtc2l6ZToxMnB4OyBmb250LXdlaWdodDo2MDA7IGN1cnNvcjpwb2ludGVyOyB3aGl0ZS1zcGFjZTpub3dyYXA7IHRyYW5zaXRpb246YWxsIC4xNXM7IH0KLmxhcy1idG46aG92ZXIgeyBib3JkZXItY29sb3I6dmFyKC0tYWNjZW50LCAjMjU2M2ViKTsgfQoubGFzLWJ0bi5hdXRvIHsgYmFja2dyb3VuZDojZGMyNjI2OyBjb2xvcjojZmZmOyBib3JkZXItY29sb3I6I2RjMjYyNjsgfQoubGFzLWJ0bi5zYWZlIHsgYmFja2dyb3VuZDojMDU5NjY5OyBjb2xvcjojZmZmOyBib3JkZXItY29sb3I6IzA1OTY2OTsgfQoubGFzLWJ0bi50dXJibyB7IGJhY2tncm91bmQ6I2Q5NzcwNjsgY29sb3I6I2ZmZjsgYm9yZGVyLWNvbG9yOiNkOTc3MDY7IH0KLmxhcy1idG4uaHlwZXIgeyBiYWNrZ3JvdW5kOmxpbmVhci1ncmFkaWVudCgxMzVkZWcsIzdjM2FlZCwjZWM0ODk5KTsgY29sb3I6I2ZmZjsgYm9yZGVyLWNvbG9yOiNlYzQ4OTk7IH0KLmxhcy1vdmVybGF5IHsgcG9zaXRpb246Zml4ZWQ7IGluc2V0OjA7IHotaW5kZXg6OTk5OTsgYmFja2dyb3VuZDpyZ2JhKDEwLDEyLDE4LC43Mik7IGJhY2tkcm9wLWZpbHRlcjpibHVyKDZweCk7IGRpc3BsYXk6ZmxleDsgYWxpZ24taXRlbXM6Y2VudGVyOyBqdXN0aWZ5LWNvbnRlbnQ6Y2VudGVyOyBwYWRkaW5nOjE2cHg7IH0KLmxhcy1vdmVybGF5W2hpZGRlbl0geyBkaXNwbGF5Om5vbmUgIWltcG9ydGFudDsgfQoubGFzLWNhcmQgeyB3aWR0aDptaW4oNTYwcHgsIDEwMCUpOyBtYXgtaGVpZ2h0Ojg2dmg7IG92ZXJmbG93OmF1dG87IGJhY2tncm91bmQ6dmFyKC0tYmcsICMxMTE4MjcpOyBjb2xvcjp2YXIoLS1mZywgI2YzZjRmNik7IGJvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSwgcmdiYSgxMjgsMTI4LDEyOCwuMjgpKTsgYm9yZGVyLXJhZGl1czoxNnB4OyBwYWRkaW5nOjIwcHg7IGJveC1zaGFkb3c6MCAyMHB4IDYwcHggcmdiYSgwLDAsMCwuNDUpOyB9Ci5sYXMtY2FyZCBoMyB7IG1hcmdpbjowIDAgMTJweDsgZm9udC1zaXplOjE2cHg7IGRpc3BsYXk6ZmxleDsgYWxpZ24taXRlbXM6Y2VudGVyOyBqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjsgfQoubGFzLWNhcmQgaW5wdXQsIC5sYXMtY2FyZCB0ZXh0YXJlYSB7IHdpZHRoOjEwMCU7IGJveC1zaXppbmc6Ym9yZGVyLWJveDsgcGFkZGluZzo5cHggMTFweDsgYm9yZGVyLXJhZGl1czoxMHB4OyBib3JkZXI6MXB4IHNvbGlkIHZhcigtLWxpbmUsIHJnYmEoMTI4LDEyOCwxMjgsLjMpKTsgYmFja2dyb3VuZDp2YXIoLS1wYW5lbCwgcmdiYSgxMjgsMTI4LDEyOCwuMDgpKTsgY29sb3I6aW5oZXJpdDsgZm9udDppbmhlcml0OyBmb250LXNpemU6MTNweDsgbWFyZ2luLWJvdHRvbToxMHB4OyB9Ci5sYXMtbGlzdC1pdGVtIHsgcGFkZGluZzoxMHB4IDEycHg7IGJvcmRlcjoxcHggc29saWQgdmFyKC0tbGluZSwgcmdiYSgxMjgsMTI4LDEyOCwuMjIpKTsgYm9yZGVyLXJhZGl1czoxMHB4OyBtYXJnaW4tYm90dG9tOjhweDsgZGlzcGxheTpmbGV4OyBqdXN0aWZ5LWNvbnRlbnQ6c3BhY2UtYmV0d2VlbjsgZ2FwOjEwcHg7IGFsaWduLWl0ZW1zOmZsZXgtc3RhcnQ7IH0KLmxhcy1saXN0LWl0ZW0gc21hbGwgeyBvcGFjaXR5Oi43MjsgZGlzcGxheTpibG9jazsgbWFyZ2luLXRvcDoycHg7IH0KLmxhcy1yb3cgeyBkaXNwbGF5OmZsZXg7IGdhcDo4cHg7IGFsaWduLWl0ZW1zOmNlbnRlcjsganVzdGlmeS1jb250ZW50OmZsZXgtZW5kOyBtYXJnaW4tdG9wOjhweDsgfQpAbWVkaWEgKG1heC13aWR0aDogNjgwcHgpIHsgLmxhcy1oaWRlLXNtIHsgZGlzcGxheTpub25lICFpbXBvcnRhbnQ7IH0gfQoKCi8qID09PSBMb2NhbEFJIHYxMDogU3RpY2t5IEFsd2F5cy1UeXBlYWJsZSBDb21wb3NlciAmIE1pbmVjcmFmdC1zdHlsZSBTbGFzaCBNZW51ID09PSAqLwouY29tcG9zZXIgeyBwb3NpdGlvbjogc3RpY2t5OyBib3R0b206IDA7IHotaW5kZXg6IDI1OyBmbGV4LXNocmluazogMDsgYmFja2dyb3VuZDogdmFyKC0tYmcpOyB9CiNpbnB1dCB7IHVzZXItc2VsZWN0OiB0ZXh0OyBwb2ludGVyLWV2ZW50czogYXV0bzsgfQoubGFzLXNsYXNoLXBvcCB7IHBvc2l0aW9uOiBhYnNvbHV0ZTsgbGVmdDogMTBweDsgcmlnaHQ6IDEwcHg7IGJvdHRvbTogY2FsYygxMDAlICsgOHB4KTsgei1pbmRleDogNDA7IG1heC1oZWlnaHQ6IDI2MHB4OyBvdmVyZmxvdy15OiBhdXRvOyBwYWRkaW5nOiA2cHg7IGJvcmRlci1yYWRpdXM6IDE0cHg7IGJhY2tncm91bmQ6IHZhcigtLXN1cmZhY2UsICMxNTE5MjIpOyBib3JkZXI6IDFweCBzb2xpZCB2YXIoLS1saW5lLTIsIHJnYmEoMTI4LDEyOCwxMjgsLjM1KSk7IGJveC1zaGFkb3c6IDAgMTRweCAzNnB4IHJnYmEoMCwwLDAsLjQyKTsgfQoubGFzLXNsYXNoLXBvcFtoaWRkZW5dIHsgZGlzcGxheTogbm9uZSAhaW1wb3J0YW50OyB9Ci5sYXMtc2xhc2gtaXRlbSB7IGRpc3BsYXk6IGZsZXg7IGFsaWduLWl0ZW1zOiBjZW50ZXI7IGp1c3RpZnktY29udGVudDogc3BhY2UtYmV0d2VlbjsgZ2FwOiAxMHB4OyB3aWR0aDogMTAwJTsgcGFkZGluZzogOHB4IDExcHg7IGJvcmRlci1yYWRpdXM6IDlweDsgYm9yZGVyOiAwOyBiYWNrZ3JvdW5kOiB0cmFuc3BhcmVudDsgY29sb3I6IHZhcigtLXRleHQsIGluaGVyaXQpOyBmb250OiBpbmhlcml0OyBmb250LXNpemU6IDEzcHg7IHRleHQtYWxpZ246IGxlZnQ7IGN1cnNvcjogcG9pbnRlcjsgfQoubGFzLXNsYXNoLWl0ZW06aG92ZXIsIC5sYXMtc2xhc2gtaXRlbS5hY3RpdmUgeyBiYWNrZ3JvdW5kOiB2YXIoLS1zdXJmYWNlLTIsIHJnYmEoNTksMTMwLDI0NiwuMjIpKTsgb3V0bGluZTogMXB4IHNvbGlkIHZhcigtLXZpb2xldCwgcmdiYSg5OSwxMDIsMjQxLC41KSk7IH0KLmxhcy1zbGFzaC1jbWQgeyBmb250LWZhbWlseTogdWktbW9ub3NwYWNlLCBTRk1vbm8tUmVndWxhciwgTWVubG8sIG1vbm9zcGFjZTsgZm9udC13ZWlnaHQ6IDcwMDsgY29sb3I6IHZhcigtLWFjY2VudCwgIzYwYTVmYSk7IHdoaXRlLXNwYWNlOiBub3dyYXA7IH0KLmxhcy1zbGFzaC1kZXNjIHsgY29sb3I6IHZhcigtLXNvZnQsICM5Y2EzYWYpOyBmb250LXNpemU6IDEycHg7IG92ZXJmbG93OiBoaWRkZW47IHRleHQtb3ZlcmZsb3c6IGVsbGlwc2lzOyB3aGl0ZS1zcGFjZTogbm93cmFwOyB9Ci5sYXMtcXVldWUtYmFkZ2UgeyBkaXNwbGF5OiBpbmxpbmUtZmxleDsgYWxpZ24taXRlbXM6IGNlbnRlcjsgZ2FwOiA2cHg7IGZvbnQtc2l6ZTogMTFweDsgY29sb3I6IHZhcigtLWFjY2VudCwgIzYwYTVmYSk7IG1hcmdpbjogMCAwIDZweCA4cHg7IH0KCgovKiA9PT0gTG9jYWxBSSB2MTI6IENsYXVkZSBDb2RlIFN5c3RlbSBTdHJpcCA9PT0gKi8KLmxhcy1zeXNiYXIgeyBkaXNwbGF5OiBmbGV4OyBmbGV4LXdyYXA6IHdyYXA7IGFsaWduLWl0ZW1zOiBjZW50ZXI7IGdhcDogMTBweDsgcGFkZGluZzogNXB4IDE2cHg7IGZvbnQtZmFtaWx5OiB1aS1tb25vc3BhY2UsIFNGTW9uby1SZWd1bGFyLCBNZW5sbywgQ29uc29sYXMsIG1vbm9zcGFjZTsgZm9udC1zaXplOiAxMXB4OyBjb2xvcjogdmFyKC0tc29mdCwgIzljYTNhZik7IGJhY2tncm91bmQ6IHZhcigtLXBhbmVsLCByZ2JhKDEyOCwxMjgsMTI4LC4wNikpOyBib3JkZXItYm90dG9tOiAxcHggc29saWQgdmFyKC0tbGluZSwgcmdiYSgxMjgsMTI4LDEyOCwuMTgpKTsgfQoubGFzLXN5c2JhciBiIHsgY29sb3I6IHZhcigtLXRleHQsICNlNWU3ZWIpOyBmb250LXdlaWdodDogNjAwOyB9Ci5sYXMtc3lzYmFyIC5vayB7IGNvbG9yOiAjMTBiOTgxOyBmb250LXdlaWdodDogNzAwOyB9Ci5sYXMtc3lzYmFyIC53YXJuIHsgY29sb3I6ICNmNTllMGI7IGZvbnQtd2VpZ2h0OiA3MDA7IH0KCjwvc3R5bGU+CjwvaGVhZD4KPGJvZHk+CjxzdmcgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIiBzdHlsZT0iZGlzcGxheTpub25lIj4KICA8c3ltYm9sIGlkPSJpLWNoZXYiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0ibTcgMTAgNSA1IDUtNSIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktcGx1cyIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNMTIgNXYxNE01IDEyaDE0Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1tZW51IiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik00IDdoMTZNNCAxMmgxNk00IDE3aDEwIi8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1jbGlwIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Im0yMCAxMS41LTggOGE1IDUgMCAwIDEtNy03bDguNS04LjVhMy4zIDMuMyAwIDAgMSA0LjcgNC43bC04LjUgOC41YTEuNyAxLjcgMCAwIDEtMi40LTIuNEwxNSA3Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS11cCIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNMTIgMTlWNU02IDExbDYtNiA2IDYiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXN0b3AiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iNyIgeT0iNyIgd2lkdGg9IjEwIiBoZWlnaHQ9IjEwIiByeD0iMiIgZmlsbD0iY3VycmVudENvbG9yIi8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1zbGlkZXJzIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik00IDdoOU0xNyA3aDNNNCAxN2gzTTExIDE3aDkiLz48Y2lyY2xlIGN4PSIxNSIgY3k9IjciIHI9IjIiLz48Y2lyY2xlIGN4PSI5IiBjeT0iMTciIHI9IjIiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXN1biIgdmlld0JveD0iMCAwIDI0IDI0Ij48Y2lyY2xlIGN4PSIxMiIgY3k9IjEyIiByPSI0Ii8+PHBhdGggZD0iTTEyIDJ2Mk0xMiAyMHYyTTQuOSA0LjlsMS40IDEuNE0xNy43IDE3LjdsMS40IDEuNE0yIDEyaDJNMjAgMTJoMk00LjkgMTkuMWwxLjQtMS40TTE3LjcgNi4zbDEuNC0xLjQiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLW1vb24iIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTIwIDE0LjVBOC41IDguNSAwIDAgMSA5LjUgNGE4LjUgOC41IDAgMSAwIDEwLjUgMTAuNVoiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXgiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTYgNmwxMiAxMk0xOCA2IDYgMTgiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLWNvcHkiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iOSIgeT0iOSIgd2lkdGg9IjExIiBoZWlnaHQ9IjExIiByeD0iMi41Ii8+PHBhdGggZD0iTTE1IDUuNUEyLjUgMi41IDAgMCAwIDEyLjUgNGgtNkEyLjUgMi41IDAgMCAwIDQgNi41djZBMi41IDIuNSAwIDAgMCA1LjUgMTUiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLWRvd24iIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTEyIDR2MTFNNyAxMC41bDUgNSA1LTVNNSAyMGgxNCIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktZXllIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik0yIDEyczMuNS03IDEwLTcgMTAgNyAxMCA3LTMuNSA3LTEwIDdTMiAxMiAyIDEyWiIvPjxjaXJjbGUgY3g9IjEyIiBjeT0iMTIiIHI9IjMiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXJlZG8iIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTIwIDExYTggOCAwIDEgMC0yLjMgNk0yMCA1djZoLTYiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLWNvZGUiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0ibTggNy01IDUgNSA1TTE2IDdsNSA1LTUgNSIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9Imktd2luZG93IiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxyZWN0IHg9IjMiIHk9IjQiIHdpZHRoPSIxOCIgaGVpZ2h0PSIxNiIgcng9IjMiLz48cGF0aCBkPSJNMyA5aDE4TTcgNi41aC4wMSIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktYm9vayIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNMTIgNmMtMi0xLjUtNS0yLTktMS41VjE5YzQtLjUgNyAwIDkgMS41IDItMS41IDUtMiA5LTEuNVY0LjVjLTQtLjUtNyAwLTkgMS41Wm0wIDB2MTQuNSIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9Imktc2VhcmNoIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxjaXJjbGUgY3g9IjExIiBjeT0iMTEiIHI9IjYuNSIvPjxwYXRoIGQ9Im0yMCAyMC00LjItNC4yIi8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1maWxlIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik02IDNoOGw1IDV2MTNINnpNMTQgM3Y1aDUiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLWZvbGRlciIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNMyA3YTIgMiAwIDAgMSAyLTJoNGwyIDIuNWg4YTIgMiAwIDAgMSAyIDJWMThhMiAyIDAgMCAxLTIgMkg1YTIgMiAwIDAgMS0yLTJ6Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1wbGF5IiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik04IDUuNXYxM2wxMS02LjV6IiBmaWxsPSJjdXJyZW50Q29sb3IiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXRyYXNoIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik00IDdoMTZNMTAgMTF2Nk0xNCAxMXY2TTYgN2wxIDEyLjVhMS41IDEuNSAwIDAgMCAxLjUgMS41aDdhMS41IDEuNSAwIDAgMCAxLjUtMS41TDE4IDdNOSA3VjQuNWg2VjciLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXBlbmNpbCIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJtNCAyMCAxLTRMMTYuNSA0LjVhMi4xIDIuMSAwIDAgMSAzIDNMOCAxOXoiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXppcCIgdmlld0JveD0iMCAwIDI0IDI0Ij48cGF0aCBkPSJNNSAzaDEwbDQgNHYxNEg1ek0xMSAzdjNoMlY0TTExIDhoMnYyaC0yek0xMSAxMmgydjJoLTJ6Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS11cGxvYWQiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTEyIDE1VjRNNyA5bDUtNSA1IDVNNSAyMGgxNCIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktdGVybWluYWwiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHJlY3QgeD0iMyIgeT0iNCIgd2lkdGg9IjE4IiBoZWlnaHQ9IjE2IiByeD0iMyIvPjxwYXRoIGQ9Im03IDkgMyAzLTMgM00xMyAxNWg0Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1jaGF0IiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik00IDUuNUEyLjUgMi41IDAgMCAxIDYuNSAzaDExQTIuNSAyLjUgMCAwIDEgMjAgNS41djhhMi41IDIuNSAwIDAgMS0yLjUgMi41SDExbC00LjUgNHYtNGgwQTIuNSAyLjUgMCAwIDEgNCAxMy41eiIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktdHJhbnNsYXRlIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik00IDVoOU04LjUgM3YyTTYgNWMuNSAzLjUgMyA2LjUwMCA2IDhNMTIgNWMtLjUgMy41MDAtMy41MDAgNi41MDAtOCA4LjUwME0xMyAyMGw0LTkgNCA5TTE0LjUwMCAxN2g1Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1saXN0IiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik05IDZoMTFNOSAxMmgxMU05IDE4aDExTTQuNTAwIDZoLjAxTTQuNTAwIDEyaC4wMU00LjUwMCAxOGguMDEiLz48L3N5bWJvbD4KICA8c3ltYm9sIGlkPSJpLXNwYXJrIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik0xMiAzdjRNMTIgMTd2NE0zIDEyaDRNMTcgMTJoNE02IDZsMi41MDAgMi41MDBNMTUuNTAwIDE1LjUwMCAxOCAxOE0xOCA2bC0yLjUwMCAyLjUwME04LjUwMCAxNS41MDAgNiAxOCIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktY2hlY2siIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0ibTUgMTIuNTAwIDQuNTAwIDQuNTAwTDE5IDcuNTAwIi8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1yZWZyZXNoIiB2aWV3Qm94PSIwIDAgMjQgMjQiPjxwYXRoIGQ9Ik0yMCAxMmE4IDggMCAxIDEtMi4zLTUuNjAwTTIwIDR2NWgtNSIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktZ2F1Z2UiIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTQgMTZhOCA4IDAgMSAxIDE2IDBNMTIgMTZsNC01Ii8+PC9zeW1ib2w+CiAgPHN5bWJvbCBpZD0iaS1pbWFnZSIgdmlld0JveD0iMCAwIDI0IDI0Ij48cmVjdCB4PSIzIiB5PSI0IiB3aWR0aD0iMTgiIGhlaWdodD0iMTYiIHJ4PSIzIi8+PGNpcmNsZSBjeD0iOSIgY3k9IjEwIiByPSIxLjgwMCIvPjxwYXRoIGQ9Im00IDE4IDUtNSA0IDQgMy0zIDQgNCIvPjwvc3ltYm9sPgogIDxzeW1ib2wgaWQ9ImktY2hpcCIgdmlld0JveD0iMCAwIDI0IDI0Ij48cmVjdCB4PSI2IiB5PSI2IiB3aWR0aD0iMTIiIGhlaWdodD0iMTIiIHJ4PSIyLjUwMCIvPjxwYXRoIGQ9Ik05IDJ2NE0xNSAydjRNOSAxOHY0TTE1IDE4djRNMiA5aDRNMiAxNWg0TTE4IDloNE0xOCAxNWg0Ii8+PC9zeW1ib2w+Cjwvc3ZnPgoKPGRpdiBjbGFzcz0iYXBwIj4KICA8YXNpZGUgaWQ9InNpZGUiPgogICAgPGRpdiBjbGFzcz0iYnJhbmQiPjxpIGNsYXNzPSJtYXJrIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PC9pPkxvY2FsIEFJIFN0dWRpbzxzbWFsbCBpZD0idmVyIj48L3NtYWxsPjwvZGl2PgogICAgPGJ1dHRvbiBjbGFzcz0ibmV3IiBpZD0ibmV3Q2hhdCI+PHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktcGx1cyIvPjwvc3ZnPuC5gOC4o+C4tOC5iOC4oeC5geC4iuC4leC5g+C4q+C4oeC5iDwvYnV0dG9uPgogICAgPGRpdiBjbGFzcz0ic2VhcmNoIj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1zZWFyY2giLz48L3N2Zz48aW5wdXQgaWQ9InNlYXJjaCIgdHlwZT0ic2VhcmNoIiBwbGFjZWhvbGRlcj0i4LiE4LmJ4LiZ4Lir4Liy4LmB4LiK4LiVIiBhcmlhLWxhYmVsPSLguITguYnguJnguKvguLLguYHguIrguJUiIGF1dG9jb21wbGV0ZT0ib2ZmIj48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgaWQ9InNlYXJjaENsZWFyIiBhcmlhLWxhYmVsPSLguKXguYnguLLguIfguITguLPguITguYnguJkiIGhpZGRlbj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS14Ii8+PC9zdmc+PC9idXR0b24+PC9kaXY+CiAgICA8ZGl2IGNsYXNzPSJjaGF0cyIgaWQ9ImNoYXRzIj48L2Rpdj4KICAgIDxkaXYgY2xhc3M9InNpZGUtZm9vdCI+CiAgICAgIDxidXR0b24gY2xhc3M9Imdob3N0IiBpZD0ib3BlblNldHRpbmdzIj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1zbGlkZXJzIi8+PC9zdmc+4LiV4Lix4LmJ4LiH4LiE4LmI4LiyPC9idXR0b24+CiAgICAgIDxidXR0b24gY2xhc3M9Imdob3N0IiBpZD0ib3Blbk1vZGVscyI+PHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktY2hpcCIvPjwvc3ZnPuC5guC4oeC5gOC4lOC4pTwvYnV0dG9uPgogICAgPC9kaXY+CiAgPC9hc2lkZT4KICA8ZGl2IGNsYXNzPSJzaGFkZSIgaWQ9InNoYWRlIj48L2Rpdj4KICA8bWFpbj4KICAgIDxoZWFkZXI+CiAgICAgIDxidXR0b24gY2xhc3M9Imljb24tYnRuIG1lbnUiIGlkPSJtZW51IiBhcmlhLWxhYmVsPSLguYDguJvguLTguJTguKPguLLguKLguIHguLLguKPguYHguIrguJUiPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLW1lbnUiLz48L3N2Zz48L2J1dHRvbj4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJwaWxsIHN0YXR1cyIgaWQ9Im1vZGVsQnRuIiB0aXRsZT0i4LmA4Lil4Li34Lit4LiB4LmC4Lih4LmA4LiU4LilIj48aSBjbGFzcz0iZG90IHdhaXQiIGlkPSJkb3QiPjwvaT48c3BhbiBpZD0ic3RhdHVzVGV4dCIgcm9sZT0ic3RhdHVzIj7guIHguLPguKXguLHguIfguYDguIrguLfguYjguK3guKHguJXguYjguK08L3NwYW4+PHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktY2hldiIvPjwvc3ZnPjwvYnV0dG9uPgogICAgICA8ZGl2IGNsYXNzPSJzcGFjZXIiPjwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJwaWxsIG1ldGVyIj48Y2FudmFzIGlkPSJ0cmFjZSIgYXJpYS1oaWRkZW49InRydWUiPjwvY2FudmFzPjxkaXYgY2xhc3M9InNwZWVkIiBpZD0ic3BlZWQiPjwvZGl2PjwvZGl2PgogICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imxhcy1idG4gc2FmZSIgaWQ9Imxhc01vZGVCdG4iIHRpdGxlPSLguKrguKXguLHguJrguYLguKvguKHguJQgU0FGRSAvIEFVVE8iPlNBRkU8L2J1dHRvbj4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJsYXMtYnRuIiBpZD0ibGFzU3BlZWRCdG4iIHRpdGxlPSLguKrguKXguLHguJrguYLguKvguKHguJTguITguKfguLLguKHguYDguKPguYfguKcgTk9STUFMIC8gVFVSQk8gKOC4o+C4seC4mSB0b29sIOC4guC4meC4suC4mSArIOC4leC4seC4lOC4muC4o+C4tOC4muC4l+C5hOC4pykiPkZBU1Q8L2J1dHRvbj4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJsYXMtYnRuIGxhcy1oaWRlLXNtIiBpZD0ibGFzU2tpbGxzQnRuIiB0aXRsZT0i4LiI4Lix4LiU4LiB4Liy4LijIFNraWxscyDguJfguLXguYjguYDguKPguLXguKLguJnguKPguLnguYnguYHguKXguLDguK3guLHguJvguYDguJTguJXguYTguJTguYkiPlNraWxsczwvYnV0dG9uPgogICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imxhcy1idG4gbGFzLWhpZGUtc20iIGlkPSJsYXNTeXNCdG4iIHRpdGxlPSLguKrguJbguLLguJnguLDguKPguLDguJrguJogJiBEb2N0b3IgKOC5gOC4q+C4oeC4t+C4reC4mSBDbGF1ZGUgQ29kZSkiPlN5czwvYnV0dG9uPgogICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imxhcy1idG4gbGFzLWhpZGUtc20iIGlkPSJsYXNSc2FCdG4iIHRpdGxlPSLguYDguILguYnguLLguKPguKvguLHguKrguYHguIrguJcgUlNBLTIwNDggJiDguJXguLHguKfguJbguK3guJTguKPguKvguLHguKoiPlJTQTwvYnV0dG9uPgogICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imxhcy1idG4gbGFzLWhpZGUtc20iIGlkPSJsYXNUYXNrc0J0biIgdGl0bGU9IuC4lOC4ueC4h+C4suC4meC4reC4seC4leC5guC4meC4oeC4seC4leC4tC/guILguYnguLLguKHguITguLfguJkiPlRhc2tzPC9idXR0b24+CiAgICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0ibGFzLWJ0biIgaWQ9Imxhc0xvZ291dEJ0biIgdGl0bGU9IuC4reC4reC4geC4iOC4suC4geC4o+C4sOC4muC4miIgaGlkZGVuPuC4reC4reC4gTwvYnV0dG9uPgogICAgICA8YnV0dG9uIGNsYXNzPSJpY29uLWJ0biIgaWQ9IndzQnRuIiBhcmlhLWxhYmVsPSLguYLguJ/guKXguYDguJTguK3guKPguYzguIfguLLguJnguYHguKXguLDguYTguJ/guKXguYwiIHRpdGxlPSLguYLguJ/guKXguYDguJTguK3guKPguYzguIfguLLguJkgKHdvcmtzcGFjZSkiPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLWZvbGRlciIvPjwvc3ZnPjxpIGNsYXNzPSJzYi1kb3QiIGlkPSJzYkRvdCI+PC9pPjxiIGNsYXNzPSJiYWRnZS1uIiBpZD0id3NCYWRnZSIgaGlkZGVuPjwvYj48L2J1dHRvbj4KICAgICAgPGJ1dHRvbiBjbGFzcz0iaWNvbi1idG4iIGlkPSJ0aGVtZSIgYXJpYS1sYWJlbD0i4Liq4Lil4Lix4Lia4LiY4Li14Lih4Liq4Lin4LmI4Liy4LiH4LmB4Lil4Liw4Lih4Li34LiUIiB0aXRsZT0i4Liq4Lil4Lix4Lia4LiY4Li14LihIj48c3ZnIGNsYXNzPSJpIHN1biIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktc3VuIi8+PC9zdmc+PHN2ZyBjbGFzcz0iaSBtb29uIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1tb29uIi8+PC9zdmc+PC9idXR0b24+CiAgICA8L2hlYWRlcj4KICAgIDxkaXYgY2xhc3M9Imxhcy1zeXNiYXIiIGlkPSJsYXNTeXNCYXIiPjxzcGFuPk1PREU6IDxiIGlkPSJzYk1vZGUiPlNBRkU8L2I+PC9zcGFuPjxzcGFuPsK3PC9zcGFuPjxzcGFuPlNQRUVEOiA8YiBpZD0ic2JTcGVlZCI+Tk9STUFMPC9iPjwvc3Bhbj48c3Bhbj7Ctzwvc3Bhbj48c3Bhbj5NT0RFTDogPGIgaWQ9InNiTW9kZWwiPi08L2I+PC9zcGFuPjxzcGFuPsK3PC9zcGFuPjxzcGFuPlJTQTogPGIgaWQ9InNiUnNhIj4tPC9iPjwvc3Bhbj48c3Bhbj7Ctzwvc3Bhbj48c3Bhbj5TS0lMTFM6IDxiIGlkPSJzYlNraWxscyI+MDwvYj48L3NwYW4+PHNwYW4+wrc8L3NwYW4+PHNwYW4gY2xhc3M9Im9rIj52MTMgwrcgVE9LRU4tU0FWRVI6IE9OPC9zcGFuPjwvZGl2PgogICAgPGRpdiBpZD0ibG9nIj48ZGl2IGNsYXNzPSJjb2wiIGlkPSJjb2wiPjwvZGl2PjwvZGl2PgogICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJpY29uLWJ0biIgaWQ9InRvQm90dG9tIiBhcmlhLWxhYmVsPSLguYDguKXguLfguYjguK3guJnguKXguIfguKXguYjguLLguIfguKrguLjguJQiIGhpZGRlbj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1kb3duIi8+PC9zdmc+PC9idXR0b24+CiAgICA8cCBpZD0ibm90aWNlIiByb2xlPSJhbGVydCIgaGlkZGVuPjwvcD4KICAgIDxmb3JtIGNsYXNzPSJjb21wb3NlciIgaWQ9ImZvcm0iPgogICAgICA8ZGl2IGNsYXNzPSJjb2wgbW9kZXMiIGlkPSJtb2RlcyIgcm9sZT0iZ3JvdXAiIGFyaWEtbGFiZWw9IuC5guC4q+C4oeC4lOC4hOC4uOC4oiI+PC9kaXY+CiAgICAgIDxkaXYgY2xhc3M9ImNvbCBtb2RlLWhpbnQiIGlkPSJtb2RlSGludCIgaGlkZGVuPjwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJjb2wiIGlkPSJwZW5kaW5nIj48L2Rpdj4KICAgICAgPGRpdiBjbGFzcz0iY29sIj48ZGl2IGlkPSJsYXNRdWV1ZUJhZGdlIiBjbGFzcz0ibGFzLXF1ZXVlLWJhZGdlIiBoaWRkZW4+PC9kaXY+PC9kaXY+CiAgICAgIDxkaXYgY2xhc3M9ImNvbCBib3giPgogICAgICAgIDxkaXYgaWQ9Imxhc1NsYXNoTWVudSIgY2xhc3M9Imxhcy1zbGFzaC1wb3AiIHJvbGU9Imxpc3Rib3giIGFyaWEtbGFiZWw9IuC4hOC4s+C4quC4seC5iOC4h+C4lOC5iOC4p+C4mSIgaGlkZGVuPjwvZGl2PgogICAgICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0iaWNvbi1idG4iIGlkPSJhdHRhY2giIGFyaWEtbGFiZWw9IuC5geC4meC4muC5hOC4n+C4peC5jCIgdGl0bGU9IuC5geC4meC4muC5hOC4n+C4peC5jCIgYXJpYS1oYXNwb3B1cD0idHJ1ZSIgYXJpYS1leHBhbmRlZD0iZmFsc2UiPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLWNsaXAiLz48L3N2Zz48L2J1dHRvbj4KICAgICAgICA8ZGl2IGNsYXNzPSJwb3AiIGlkPSJhdHRhY2hNZW51IiBoaWRkZW4+CiAgICAgICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgaWQ9InBpY2tSZWFkIj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1maWxlIi8+PC9zdmc+PHNwYW4+4LmB4LiZ4Lia4LmD4Lir4LmJIEFJIOC4reC5iOC4suC4mTxzbWFsbD7guILguYnguK3guITguKfguLLguKEg4LmC4LiE4LmJ4LiUIENTViDguKPguLnguJvguKDguLLguJ48L3NtYWxsPjwvc3Bhbj48L2J1dHRvbj4KICAgICAgICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBpZD0icGlja1dvcmsiPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLXVwbG9hZCIvPjwvc3ZnPjxzcGFuPuC4reC4seC4m+C5guC4q+C4peC4lOC5gOC4guC5ieC4siB3b3Jrc3BhY2U8c21hbGw+4LmD4Lir4LmJ4LmC4LiE4LmJ4LiU4LiX4Li14LmI4Lij4Lix4LiZ4LmA4Lij4Li14Lii4LiB4LmD4LiK4LmJ4LmE4Lif4Lil4LmM4LiZ4Li14LmJ4LmE4LiU4LmJPC9zbWFsbD48L3NwYW4+PC9idXR0b24+CiAgICAgICAgPC9kaXY+CiAgICAgICAgPGlucHV0IHR5cGU9ImZpbGUiIGlkPSJmaWxlIiBtdWx0aXBsZSBoaWRkZW4+CiAgICAgICAgPGlucHV0IHR5cGU9ImZpbGUiIGlkPSJ3c0ZpbGUiIG11bHRpcGxlIGhpZGRlbj4KICAgICAgICA8dGV4dGFyZWEgaWQ9ImlucHV0IiByb3dzPSIxIiBwbGFjZWhvbGRlcj0i4Lie4Li04Lih4Lie4LmM4LiC4LmJ4Lit4LiE4Lin4Liy4LihIiBhcmlhLWxhYmVsPSLguILguYnguK3guITguKfguLLguKEiPjwvdGV4dGFyZWE+CiAgICAgICAgPGJ1dHRvbiBpZD0ic2VuZCIgdHlwZT0ic3VibWl0IiBhcmlhLWxhYmVsPSLguKrguYjguIciPjxzdmcgY2xhc3M9Imkgc2VuZC1pIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS11cCIvPjwvc3ZnPjxzdmcgY2xhc3M9Imkgc3RvcC1pIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS1zdG9wIi8+PC9zdmc+PC9idXR0b24+CiAgICAgIDwvZGl2PgogICAgPC9mb3JtPgogIDwvbWFpbj4KPC9kaXY+Cgo8YXNpZGUgaWQ9IndzIiBhcmlhLWxhYmVsPSLguYLguJ/guKXguYDguJTguK3guKPguYzguIfguLLguJkiPgogIDxkaXYgY2xhc3M9IndzLWhlYWQiPjxoMz5Xb3Jrc3BhY2U8L2gzPjxidXR0b24gY2xhc3M9Imljb24tYnRuIiBpZD0id3NDbG9zZSIgYXJpYS1sYWJlbD0i4Lib4Li04LiUIj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS14Ii8+PC9zdmc+PC9idXR0b24+PC9kaXY+CiAgPGRpdiBjbGFzcz0id3Mtc3RhdGUiIGlkPSJ3c1N0YXRlIj48L2Rpdj4KICA8ZGl2IGNsYXNzPSJ3cy10b29scyI+CiAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imdob3N0IiBpZD0id3NVcGxvYWQiPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLXVwbG9hZCIvPjwvc3ZnPuC4reC4seC4m+C5guC4q+C4peC4lDwvYnV0dG9uPgogICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJnaG9zdCIgaWQ9IndzUmVmcmVzaCI+PHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktcmVmcmVzaCIvPjwvc3ZnPuC4o+C4teC5gOC4n+C4o+C4ijwvYnV0dG9uPgogICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJnaG9zdCIgaWQ9IndzWmlwIj48c3ZnIGNsYXNzPSJpIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PHVzZSBocmVmPSIjaS16aXAiLz48L3N2Zz5aSVAg4LiX4Lix4LmJ4LiH4Lir4Lih4LiUPC9idXR0b24+CiAgPC9kaXY+CiAgPHVsIGlkPSJ3c0xpc3QiPjwvdWw+CiAgPGRpdiBjbGFzcz0id3MtZHJvcCIgaWQ9IndzRHJvcCI+4Lil4Liy4LiB4LmE4Lif4Lil4LmM4Lih4Liy4Lin4Liy4LiH4LiX4Li14LmI4LiZ4Li14LmI4LmA4Lie4Li34LmI4Lit4Lit4Lix4Lib4LmC4Lir4Lil4LiUPC9kaXY+CjwvYXNpZGU+Cgo8ZGlhbG9nIGlkPSJwcmV2aWV3Ij4KICA8Zm9ybSBtZXRob2Q9ImRpYWxvZyI+PHN0cm9uZyBpZD0icHJldmlld05hbWUiPjwvc3Ryb25nPjxidXR0b24gY2xhc3M9Imdob3N0Ij7guJvguLTguJQ8L2J1dHRvbj48L2Zvcm0+CiAgPGlmcmFtZSBpZD0iZnJhbWUiIHNhbmRib3g9ImFsbG93LXNjcmlwdHMiIHRpdGxlPSLguJXguLHguKfguK3guKLguYjguLLguIfguJzguKXguKXguLHguJ7guJjguYwiPjwvaWZyYW1lPgo8L2RpYWxvZz4KCjxkaWFsb2cgaWQ9InZpZXdlciI+CiAgPGRpdiBjbGFzcz0idmlld2VyLWJhciI+PHN0cm9uZyBpZD0idmlld05hbWUiPjwvc3Ryb25nPgogICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJnaG9zdCIgaWQ9InZpZXdBc2siPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLWNoYXQiLz48L3N2Zz7guKrguYjguIfguYPguKvguYkgQUk8L2J1dHRvbj4KICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0iZ2hvc3QiIGlkPSJ2aWV3RG93biI+PHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktZG93biIvPjwvc3ZnPuC4lOC4suC4p+C4meC5jOC5guC4q+C4peC4lDwvYnV0dG9uPgogICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJnaG9zdCIgaWQ9InZpZXdDbG9zZSI+4Lib4Li04LiUPC9idXR0b24+PC9kaXY+CiAgPGRpdiBpZD0idmlld0JvZHkiPjwvZGl2Pgo8L2RpYWxvZz4KCjxkaWFsb2cgaWQ9Im1vZGVscyI+CiAgPGZvcm0gbWV0aG9kPSJkaWFsb2ciPgogICAgPGgyPuC5gOC4peC4t+C4reC4geC5guC4oeC5gOC4lOC4pTwvaDI+CiAgICA8ZGl2IGlkPSJtb2RlbExpc3QiPjwvZGl2PgogICAgPHAgY2xhc3M9ImhpbnQiIGlkPSJtb2RlbEhpbnQiPuC5guC4q+C4peC4lOC4q+C4o+C4t+C4reC4peC4muC5guC4oeC5gOC4lOC4pTog4Lie4Li04Lih4Lie4LmMIDxjb2RlPmxvY2FsYWlfbW9kZWw8L2NvZGU+IOC5g+C4mSBUZXJtdXggwrcg4Lin4Lix4LiU4LiE4Lin4Liy4Lih4LmA4Lij4LmH4Lin4LmA4LiE4Lij4Li34LmI4Lit4LiH4LiZ4Li14LmJOiA8Y29kZT5sb2NhbGFpX3R1bmU8L2NvZGU+PC9wPgogICAgPGRpdiBjbGFzcz0iYWN0aW9ucyI+PGJ1dHRvbiBjbGFzcz0iZ2hvc3QiPuC4m+C4tOC4lDwvYnV0dG9uPjwvZGl2PgogIDwvZm9ybT4KPC9kaWFsb2c+Cgo8ZGlhbG9nIGlkPSJzZXR0aW5ncyI+CiAgPGZvcm0gbWV0aG9kPSJkaWFsb2ciPgogICAgPGgyPuC4leC4seC5ieC4h+C4hOC5iOC4sjwvaDI+CiAgICA8ZGl2IGNsYXNzPSJ0YWJzIiByb2xlPSJ0YWJsaXN0Ij4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJ0YWIgb24iIHJvbGU9InRhYiIgZGF0YS10YWI9ImdlbmVyYWwiPuC4l+C4seC5iOC4p+C5hOC4mzwvYnV0dG9uPgogICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9InRhYiIgcm9sZT0idGFiIiBkYXRhLXRhYj0ibW9kZWwiPuC5guC4oeC5gOC4lOC4pTwvYnV0dG9uPgogICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9InRhYiIgcm9sZT0idGFiIiBkYXRhLXRhYj0ibG9vayI+4Lir4LiZ4LmJ4Liy4LiV4LiyPC9idXR0b24+CiAgICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0idGFiIiByb2xlPSJ0YWIiIGRhdGEtdGFiPSJzYW5kYm94Ij5TYW5kYm94PC9idXR0b24+CiAgICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0idGFiIiByb2xlPSJ0YWIiIGRhdGEtdGFiPSJhZHYiPuC4guC4seC5ieC4meC4quC4ueC4hzwvYnV0dG9uPgogICAgPC9kaXY+CiAgICA8c2VjdGlvbiBjbGFzcz0icGFuZSIgZGF0YS1wYW5lPSJnZW5lcmFsIj4KICAgICAgPGxhYmVsIGNsYXNzPSJmIj7guITguLPguKrguLHguYjguIfguYDguJ7guLTguYjguKHguYDguJXguLTguKHguJbguLbguIcgQUkgKOC5g+C4iuC5ieC4geC4seC4muC4l+C4uOC4geC5guC4q+C4oeC4lCk8c21hbGw+4LmA4LiK4LmI4LiZICLguYDguKPguLXguKLguIHguInguLHguJnguKfguYjguLLguJ7guLXguYgiIOC4q+C4o+C4t+C4rSAi4LiV4Lit4Lia4Liq4Lix4LmJ4LiZ4LmGIjwvc21hbGw+PHRleHRhcmVhIGlkPSJzeXN0ZW0iIHJvd3M9IjQiIHBsYWNlaG9sZGVyPSLguYDguKfguYnguJnguKfguYjguLLguIfguYTguJTguYkiPjwvdGV4dGFyZWE+PC9sYWJlbD4KICAgICAgPGxhYmVsIGNsYXNzPSJjaGVjayI+PGlucHV0IHR5cGU9ImNoZWNrYm94IiBpZD0iZW50ZXIiPuC4geC4lCBFbnRlciDguYDguJ7guLfguYjguK3guKrguYjguIcgKOC4hOC4reC4oeC4nuC4tOC4p+C5gOC4leC4reC4o+C5jCkgwrcgU2hpZnQrRW50ZXIg4LiC4Li24LmJ4LiZ4Lia4Lij4Lij4LiX4Lix4LiU4LmD4Lir4Lih4LmIPC9sYWJlbD4KICAgICAgPGxhYmVsIGNsYXNzPSJjaGVjayI+PGlucHV0IHR5cGU9ImNoZWNrYm94IiBpZD0iYXV0b01vZGUiPuC5geC4meC4sOC4meC4s+C5guC4oeC5gOC4lOC4peC5guC4hOC5ieC4lOC5gOC4oeC4t+C5iOC4reC5gOC4peC4t+C4reC4geC5guC4q+C4oeC4lOC5guC4hOC5ieC4lDwvbGFiZWw+CiAgICA8L3NlY3Rpb24+CiAgICA8c2VjdGlvbiBjbGFzcz0icGFuZSIgZGF0YS1wYW5lPSJtb2RlbCIgaGlkZGVuPgogICAgICA8bGFiZWwgY2xhc3M9ImNoZWNrIj48aW5wdXQgdHlwZT0iY2hlY2tib3giIGlkPSJ0ZW1wQXV0byI+4Lib4Lij4Lix4Lia4LiE4Lin4Liy4Lih4Liq4Lij4LmJ4Liy4LiH4Liq4Lij4Lij4LiE4LmM4LiV4Liy4Lih4LmC4Lir4Lih4LiU4Lit4Lix4LiV4LmC4LiZ4Lih4Lix4LiV4Li0PC9sYWJlbD4KICAgICAgPGxhYmVsIGNsYXNzPSJmIj7guITguKfguLLguKHguKrguKPguYnguLLguIfguKrguKPguKPguITguYwgKHRlbXBlcmF0dXJlKSA8b3V0cHV0IGlkPSJ0ZW1wT3V0Ij48L291dHB1dD48aW5wdXQgdHlwZT0icmFuZ2UiIGlkPSJ0ZW1wIiBtaW49IjAiIG1heD0iMS41IiBzdGVwPSIwLjA1Ij48L2xhYmVsPgogICAgICA8bGFiZWwgY2xhc3M9ImYiPuC4hOC4p+C4suC4oeC4q+C4peC4suC4geC4q+C4peC4suC4ouC4guC4reC4h+C4hOC4syAodG9wLXApIDxvdXRwdXQgaWQ9InRvcE91dCI+PC9vdXRwdXQ+PGlucHV0IHR5cGU9InJhbmdlIiBpZD0idG9wUCIgbWluPSIwLjEiIG1heD0iMSIgc3RlcD0iMC4wNSI+PC9sYWJlbD4KICAgICAgPGxhYmVsIGNsYXNzPSJmIj7guITguKfguLLguKHguKLguLLguKfguITguLPguJXguK3guJrguKrguLnguIfguKrguLjguJQgKHRva2Vucyk8c21hbGw+4LiV4Lix4LmJ4LiH4LiZ4LmJ4Lit4Lii4Lil4LiHID0g4LiI4Lia4LmA4Lij4LmH4Lin4LiC4Li24LmJ4LiZPC9zbWFsbD48aW5wdXQgdHlwZT0ibnVtYmVyIiBpZD0ibWF4VG9rZW5zIiBtaW49IjE2IiBtYXg9IjMyNzY4IiBzdGVwPSIxNiI+PC9sYWJlbD4KICAgICAgPGxhYmVsIGNsYXNzPSJjaGVjayI+PGlucHV0IHR5cGU9ImNoZWNrYm94IiBpZD0idGhpbmsiPuC4hOC4tOC4lOC4geC5iOC4reC4meC4leC4reC4miAo4LiK4LmJ4Liy4Lil4LiHIOC5geC4leC5iOC4peC4sOC5gOC4reC4teC4ouC4lOC4guC4tuC5ieC4mSk8L2xhYmVsPgogICAgPC9zZWN0aW9uPgogICAgPHNlY3Rpb24gY2xhc3M9InBhbmUiIGRhdGEtcGFuZT0ibG9vayIgaGlkZGVuPgogICAgICA8ZGl2IGNsYXNzPSJmIj7guJjguLXguKE8ZGl2IGNsYXNzPSJzZWciIGlkPSJ0aGVtZVNlZyI+PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdj0iYXV0byI+4LiV4Liy4Lih4LmA4LiE4Lij4Li34LmI4Lit4LiHPC9idXR0b24+PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdj0iZGFyayI+4Lih4Li34LiUPC9idXR0b24+PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdj0ibGlnaHQiPuC4quC4p+C5iOC4suC4hzwvYnV0dG9uPjwvZGl2PjwvZGl2PgogICAgICA8ZGl2IGNsYXNzPSJmIj7guKrguLXguYDguJnguYnguJk8ZGl2IGNsYXNzPSJzd2F0Y2giIGlkPSJhY2NlbnRTd2F0Y2giPjxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLXY9InZpb2xldCIgc3R5bGU9Ii0tYzojOWM4NmZmIiBhcmlhLWxhYmVsPSLguKHguYjguKfguIciPjwvYnV0dG9uPjxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLXY9Im1pbnQiIHN0eWxlPSItLWM6IzM1Y2ZhZSIgYXJpYS1sYWJlbD0i4LmA4LiC4Li14Lii4Lin4Lih4Li04LmJ4LiZ4LiV4LmMIj48L2J1dHRvbj48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS12PSJwaW5rIiBzdHlsZT0iLS1jOiNmZjdlYjkiIGFyaWEtbGFiZWw9IuC4iuC4oeC4nuC4uSI+PC9idXR0b24+PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdj0iYW1iZXIiIHN0eWxlPSItLWM6I2ZmYjg0ZCIgYXJpYS1sYWJlbD0i4Liq4LmJ4Lih4LiX4Lit4LiHIj48L2J1dHRvbj48L2Rpdj48L2Rpdj4KICAgICAgPGRpdiBjbGFzcz0iZiI+4LiC4LiZ4Liy4LiU4LiV4Lix4Lin4Lit4Lix4LiB4Lip4LijPGRpdiBjbGFzcz0ic2VnIiBpZD0iZm9udFNlZyI+PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdj0iMC45MiI+4LmA4Lil4LmH4LiBPC9idXR0b24+PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdj0iMSI+4LiB4Lil4Liy4LiHPC9idXR0b24+PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdj0iMS4xIj7guYPguKvguI3guYg8L2J1dHRvbj48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS12PSIxLjIiPuC5g+C4q+C4jeC5iOC4oeC4suC4gTwvYnV0dG9uPjwvZGl2PjwvZGl2PgogICAgICA8bGFiZWwgY2xhc3M9ImNoZWNrIj48aW5wdXQgdHlwZT0iY2hlY2tib3giIGlkPSJyZWR1Y2UiPuC4peC4lOC5geC4reC4meC4tOC5gOC4oeC4iuC4seC4mSAo4Lib4Lij4Liw4Lir4Lii4Lix4LiU4LmB4Lia4LiV4LmB4Lil4Liw4LmA4LiE4Lij4Li34LmI4Lit4LiH4LiK4LmJ4LiyKTwvbGFiZWw+CiAgICA8L3NlY3Rpb24+CiAgICA8c2VjdGlvbiBjbGFzcz0icGFuZSIgZGF0YS1wYW5lPSJzYW5kYm94IiBoaWRkZW4+CiAgICAgIDxwIGNsYXNzPSJoaW50Ij5TYW5kYm94IOC4o+C4seC4meC5guC4hOC5ieC4lCBQeXRob24sIEJhc2gsIEMvQysrICjguYHguKXguLAgTm9kZSDguJbguYnguLLguJXguLTguJTguJXguLHguYnguIcpIOC4muC4meC4oeC4t+C4reC4luC4t+C4rSDguYTguJ/guKXguYzguK3guKLguLnguYjguYPguJkgd29ya3NwYWNlIOC4peC4tOC4h+C4geC5jOC4l+C4teC5iCA8Y29kZT5sb2NhbGFpX3N0YXJ0PC9jb2RlPiDguJ7guLTguKHguJ7guYzguYPguKvguYnguKHguLXguKPguKvguLHguKrguYHguJnguJrguKHguLLguJTguYnguKfguKIg4LiB4LiU4LmB4Lil4LmJ4Lin4LmA4LiK4Li34LmI4Lit4Lih4LmA4Lit4LiHPC9wPgogICAgICA8bGFiZWwgY2xhc3M9ImYiPuC4l+C4teC5iOC4reC4ouC4ueC5iCBzYW5kYm94PHNtYWxsPuC5gOC4p+C5ieC4meC4p+C5iOC4suC4hyA9IGh0dHA6Ly8xMjcuMC4wLjE64Lie4Lit4Lij4LmM4LiV4LiX4Li14LmI4LiV4Lix4LmJ4LiH4LmE4Lin4LmJPC9zbWFsbD48aW5wdXQgdHlwZT0idGV4dCIgaWQ9InNiVXJsIiBpbnB1dG1vZGU9InVybCIgYXV0b2NvbXBsZXRlPSJvZmYiPjwvbGFiZWw+CiAgICAgIDxsYWJlbCBjbGFzcz0iZiI+4Lij4Lir4Lix4LiqICh0b2tlbik8c21hbGw+4LiU4Li54LmE4LiU4LmJ4LiU4LmJ4Lin4Lii4LiE4Liz4Liq4Lix4LmI4LiHIDxjb2RlPmNhdCB+L2xvY2FsLWFpL3NhbmRib3gudG9rZW48L2NvZGU+PC9zbWFsbD48aW5wdXQgdHlwZT0icGFzc3dvcmQiIGlkPSJzYlRva2VuIiBhdXRvY29tcGxldGU9Im9mZiI+PC9sYWJlbD4KICAgICAgPGxhYmVsIGNsYXNzPSJmIj7guYDguKfguKXguLLguKPguLHguJnguKrguLnguIfguKrguLjguJQgKOC4p+C4tOC4meC4suC4l+C4tSk8aW5wdXQgdHlwZT0ibnVtYmVyIiBpZD0ic2JUaW1lb3V0IiBtaW49IjEiIG1heD0iMTIwIiBzdGVwPSIxIj48L2xhYmVsPgogICAgICA8ZGl2IGNsYXNzPSJzYi10ZXN0Ij48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imdob3N0IiBpZD0ic2JUZXN0Ij7guJfguJTguKrguK3guJrguIHguLLguKPguYDguIrguLfguYjguK3guKHguJXguYjguK08L2J1dHRvbj48c3BhbiBpZD0ic2JSZXN1bHQiPjwvc3Bhbj48L2Rpdj4KICAgICAgPHAgY2xhc3M9ImhpbnQiPuC5gOC4leC4t+C4reC4mTog4LmC4LiE4LmJ4LiU4Lij4Lix4LiZ4LiU4LmJ4Lin4Lii4Liq4Li04LiX4LiY4Li04LmM4Lic4Li54LmJ4LmD4LiK4LmJIFRlcm11eCDguYDguJTguLXguKLguKfguIHguLHguJrguITguLjguJMg4LmE4Lih4LmI4LmD4LiK4LmI4LiB4Lil4LmI4Lit4LiH4Lib4Li04LiU4Liq4LiZ4Li04LiXIOC4o+C4seC4meC5gOC4ieC4nuC4suC4sOC5guC4hOC5ieC4lOC4l+C4teC5iOC4reC5iOC4suC4meC5geC4peC5ieC4p+C5gOC4iuC4t+C5iOC4reC5g+C4iOC5hOC4lOC5iTwvcD4KICAgIDwvc2VjdGlvbj4KICAgIDxzZWN0aW9uIGNsYXNzPSJwYW5lIiBkYXRhLXBhbmU9ImFkdiIgaGlkZGVuPgogICAgICA8bGFiZWwgY2xhc3M9ImYiPuC4l+C4teC5iOC4reC4ouC4ueC5iCBsbGFtYS1zZXJ2ZXI8c21hbGw+4LmA4Lin4LmJ4LiZ4Lin4LmI4Liy4LiHID0g4LiX4Li14LmI4LmA4LiU4Li14Lii4Lin4LiB4Lix4Lia4Lir4LiZ4LmJ4Liy4LiZ4Li14LmJPC9zbWFsbD48aW5wdXQgdHlwZT0idGV4dCIgaWQ9InVybCIgaW5wdXRtb2RlPSJ1cmwiIGF1dG9jb21wbGV0ZT0ib2ZmIj48L2xhYmVsPgogICAgICA8bGFiZWwgY2xhc3M9ImYiPkFQSSBrZXkgKOC4luC5ieC4suC4leC4seC5ieC4h+C5hOC4p+C5iSk8aW5wdXQgdHlwZT0icGFzc3dvcmQiIGlkPSJrZXkiIGF1dG9jb21wbGV0ZT0ib2ZmIj48L2xhYmVsPgogICAgICA8ZGl2IGNsYXNzPSJmIj7guILguYnguK3guKHguLnguKXguYHguIrguJUKICAgICAgICA8ZGl2IGNsYXNzPSJyb3ctYnRucyI+CiAgICAgICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imdob3N0IiBpZD0iZXhwb3J0Q2hhdHMiPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLWRvd24iLz48L3N2Zz7guKrguYjguIfguK3guK3guIE8L2J1dHRvbj4KICAgICAgICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0iZ2hvc3QiIGlkPSJpbXBvcnRDaGF0cyI+PHN2ZyBjbGFzcz0iaSIgYXJpYS1oaWRkZW49InRydWUiPjx1c2UgaHJlZj0iI2ktdXBsb2FkIi8+PC9zdmc+4LiZ4Liz4LmA4LiC4LmJ4LiyPC9idXR0b24+CiAgICAgICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imdob3N0IGRhbmdlciIgaWQ9ImNsZWFyQ2hhdHMiPjxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLXRyYXNoIi8+PC9zdmc+4Lil4Lia4LmB4LiK4LiV4LiX4Lix4LmJ4LiH4Lir4Lih4LiUPC9idXR0b24+CiAgICAgICAgPC9kaXY+CiAgICAgICAgPGlucHV0IHR5cGU9ImZpbGUiIGlkPSJpbXBvcnRGaWxlIiBhY2NlcHQ9ImFwcGxpY2F0aW9uL2pzb24sLmpzb24iIGhpZGRlbj4KICAgICAgPC9kaXY+CiAgICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0iZ2hvc3QgZGFuZ2VyIiBpZD0icmVzZXRDZmciPuC4hOC4t+C4meC4hOC5iOC4suC4leC4seC5ieC4h+C4leC5ieC4meC4l+C4seC5ieC4h+C4q+C4oeC4lDwvYnV0dG9uPgogICAgPC9zZWN0aW9uPgogICAgPGRpdiBjbGFzcz0iYWN0aW9ucyI+CiAgICAgIDxidXR0b24gY2xhc3M9Imdob3N0IiB2YWx1ZT0iY2FuY2VsIj7guKLguIHguYDguKXguLTguIE8L2J1dHRvbj4KICAgICAgPGJ1dHRvbiBjbGFzcz0ibmV3IiB2YWx1ZT0ic2F2ZSI+4Lia4Lix4LiZ4LiX4Li24LiBPC9idXR0b24+CiAgICA8L2Rpdj4KICA8L2Zvcm0+CjwvZGlhbG9nPgoKPGRpdiBjbGFzcz0ibGFzLW92ZXJsYXkiIGlkPSJsYXNMb2dpbk92ZXJsYXkiIGhpZGRlbj4KICA8Zm9ybSBjbGFzcz0ibGFzLWNhcmQiIGlkPSJsYXNMb2dpbkZvcm0iIGFjdGlvbj0iamF2YXNjcmlwdDp2b2lkKDApIiBub3ZhbGlkYXRlIHN0eWxlPSJtYXgtd2lkdGg6MzgwcHgiPgogICAgPGgzPuC5gOC4guC5ieC4suC4quC4ueC5iOC4o+C4sOC4muC4miBMb2NhbEFJPC9oMz4KICAgIDxwIHN0eWxlPSJmb250LXNpemU6MTNweDtvcGFjaXR5Oi44O21hcmdpbjowIDAgMTJweCI+QUkg4Liq4Lij4LmJ4Liy4LiH4Lij4Lir4Lix4Liq4Lic4LmI4Liy4LiZ4LmD4Lir4Lih4LmI4LiX4Li44LiB4LiE4Lij4Lix4LmJ4LiH4LiX4Li14LmI4LmA4Lib4Li04LiU4LmC4Lib4Lij4LmB4LiB4Lij4LihIOKAlCDguJTguLnguKPguKvguLHguKrguYTguJTguYnguIjguLLguIHguKvguJnguYnguLLguJXguYjguLLguIcgQ29uc29sZSAvIExvZzwvcD4KICAgIDxpbnB1dCB0eXBlPSJwYXNzd29yZCIgaWQ9Imxhc0xvZ2luUHciIHBsYWNlaG9sZGVyPSLguKPguKvguLHguKrguJzguYjguLLguJkiIGF1dG9jb21wbGV0ZT0iY3VycmVudC1wYXNzd29yZCIgcmVxdWlyZWQ+CiAgICA8cCBpZD0ibGFzTG9naW5FcnIiIHN0eWxlPSJjb2xvcjojZWY0NDQ0O2ZvbnQtc2l6ZToxMnB4O21hcmdpbjowIDAgOHB4IiBoaWRkZW4+PC9wPgogICAgPGRpdiBjbGFzcz0ibGFzLXJvdyI+CiAgICAgIDxidXR0b24gdHlwZT0ic3VibWl0IiBjbGFzcz0ibGFzLWJ0biBzYWZlIj7guYDguILguYnguLLguKrguLnguYjguKPguLDguJrguJo8L2J1dHRvbj4KICAgIDwvZGl2PgogIDwvZm9ybT4KPC9kaXY+CjxkaXYgY2xhc3M9Imxhcy1vdmVybGF5IiBpZD0ibGFzU2tpbGxzT3ZlcmxheSIgaGlkZGVuPgogIDxkaXYgY2xhc3M9Imxhcy1jYXJkIj4KICAgIDxoMz5Ta2lsbHMgKOC4leC4tOC4lOC4leC4seC4pyAmIOC5gOC4o+C4teC4ouC4meC4o+C4ueC5ieC5gOC4nuC4tOC5iOC4oSkgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJsYXMtYnRuIiBpZD0ibGFzU2tpbGxzQ2xvc2UiPuC4m+C4tOC4lDwvYnV0dG9uPjwvaDM+CiAgICA8cCBzdHlsZT0iZm9udC1zaXplOjEycHg7b3BhY2l0eTouNzg7bWFyZ2luOjAgMCAxMnB4Ij5Ta2lsbCA8Y29kZT50b2tlbi1zYXZlci1xdWFsaXR5PC9jb2RlPiDguJXguLTguJTguJXguLHguKfguJfguLjguIHguITguLPguKrguLHguYjguIcg4Liq4LmI4Lin4LiZIEtCIOC5geC4peC4sCBTa2lsbCDguK3guLfguYjguJkgQUkg4LiI4Liw4LmC4Lir4Lil4LiU4LmB4Lil4Liw4Lit4Lix4Lib4LmA4LiU4LiV4LmE4LiU4LmJ4LmA4Lit4LiHPC9wPgogICAgPGRpdiBpZD0ibGFzU2tpbGxzTGlzdCIgc3R5bGU9Im1hcmdpbi1ib3R0b206MTRweCI+PC9kaXY+CiAgICA8Zm9ybSBpZD0ibGFzU2tpbGxGb3JtIiBzdHlsZT0iYm9yZGVyLXRvcDoxcHggc29saWQgdmFyKC0tbGluZSwgcmdiYSgxMjgsMTI4LDEyOCwuMjIpKTtwYWRkaW5nLXRvcDoxMnB4Ij4KICAgICAgPGRpdiBzdHlsZT0iZm9udC1zaXplOjEzcHg7Zm9udC13ZWlnaHQ6NjAwO21hcmdpbi1ib3R0b206OHB4Ij7guYDguJ7guLTguYjguKEgLyDguK3guLHguJvguYDguJTguJUgU2tpbGw8L2Rpdj4KICAgICAgPGlucHV0IHR5cGU9InRleHQiIGlkPSJsYXNTa2lsbE5hbWUiIHBsYWNlaG9sZGVyPSLguIrguLfguYjguK0gc2tpbGwgKOC5gOC4iuC5iOC4mSB3aW5kb3dzLXRpcHMpIiByZXF1aXJlZD4KICAgICAgPGlucHV0IHR5cGU9InRleHQiIGlkPSJsYXNTa2lsbERlc2MiIHBsYWNlaG9sZGVyPSLguITguLPguK3guJjguLTguJrguLLguKLguKrguLHguYnguJkg4LmGIiByZXF1aXJlZD4KICAgICAgPHRleHRhcmVhIGlkPSJsYXNTa2lsbEJvZHkiIHJvd3M9IjQiIHBsYWNlaG9sZGVyPSLguYDguJnguLfguYnguK3guKvguLIv4LiB4LiOL+C4p+C4tOC4mOC4teC4l+C4s+C4h+C4suC4mSAoTWFya2Rvd24pIiByZXF1aXJlZD48L3RleHRhcmVhPgogICAgICA8ZGl2IGNsYXNzPSJsYXMtcm93Ij4KICAgICAgICA8YnV0dG9uIHR5cGU9InN1Ym1pdCIgY2xhc3M9Imxhcy1idG4gc2FmZSI+4Lia4Lix4LiZ4LiX4Li24LiBIFNraWxsPC9idXR0b24+CiAgICAgIDwvZGl2PgogICAgPC9mb3JtPgogIDwvZGl2Pgo8L2Rpdj4KPGRpdiBjbGFzcz0ibGFzLW92ZXJsYXkiIGlkPSJsYXNUYXNrc092ZXJsYXkiIGhpZGRlbj4KICA8ZGl2IGNsYXNzPSJsYXMtY2FyZCI+CiAgICA8aDM+4LiH4Liy4LiZ4Lit4Lix4LiV4LmC4LiZ4Lih4Lix4LiV4Li0IC8g4LiC4LmJ4Liy4Lih4LiE4Li34LiZIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0ibGFzLWJ0biIgaWQ9Imxhc1Rhc2tzQ2xvc2UiPuC4m+C4tOC4lDwvYnV0dG9uPjwvaDM+CiAgICA8ZGl2IGlkPSJsYXNUYXNrc0xpc3QiPjwvZGl2PgogIDwvZGl2Pgo8L2Rpdj4KPGRpdiBjbGFzcz0ibGFzLW92ZXJsYXkiIGlkPSJsYXNSc2FPdmVybGF5IiBoaWRkZW4+CiAgPGRpdiBjbGFzcz0ibGFzLWNhcmQiPgogICAgPGgzPuC4geC4suC4o+C5gOC4guC5ieC4suC4o+C4q+C4seC4quC5geC4iuC4lyBSU0EtMjA0OCA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imxhcy1idG4iIGlkPSJsYXNSc2FDbG9zZSI+4Lib4Li04LiUPC9idXR0b24+PC9oMz4KICAgIDxkaXYgaWQ9Imxhc1JzYVN0YXR1cyIgc3R5bGU9ImZvbnQtc2l6ZToxMnB4O2xpbmUtaGVpZ2h0OjEuNjttYXJnaW4tYm90dG9tOjEwcHg7b3BhY2l0eTouOSI+PC9kaXY+CiAgICA8ZGl2IGNsYXNzPSJsYXMtcm93IiBzdHlsZT0ianVzdGlmeS1jb250ZW50OmZsZXgtc3RhcnQ7bWFyZ2luLWJvdHRvbToxNHB4Ij4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJsYXMtYnRuIHNhZmUiIGlkPSJsYXNSc2FVcGdyYWRlQnRuIj7guK3guLHguJvguYDguIHguKPguJTguYHguIrguJXguYDguJTguLTguKHguJfguLHguYnguIfguKvguKHguJTguYDguJvguYfguJkgUlNBPC9idXR0b24+CiAgICA8L2Rpdj4KICAgIDxkaXYgc3R5bGU9ImJvcmRlci10b3A6MXB4IHNvbGlkIHZhcigtLWxpbmUsIHJnYmEoMTI4LDEyOCwxMjgsLjIyKSk7cGFkZGluZy10b3A6MTJweCI+CiAgICAgIDxkaXYgc3R5bGU9ImZvbnQtc2l6ZToxM3B4O2ZvbnQtd2VpZ2h0OjYwMDttYXJnaW4tYm90dG9tOjZweCI+4LiV4Lix4Lin4LiW4Lit4LiU4Lij4Lir4Lix4Liq4LmB4LiK4LiXIChSU0EgRGVjcnlwdG9yKTwvZGl2PgogICAgICA8dGV4dGFyZWEgaWQ9Imxhc1JzYUlucHV0IiByb3dzPSI0IiBwbGFjZWhvbGRlcj0n4Lin4Liy4LiH4LmE4Lif4Lil4LmMIEpTT04g4LiX4Li14LmI4LmA4LiC4LmJ4Liy4Lij4Lir4Lix4LiqICh7ImVuYyI6InJzYS1oeWJyaWQtdjEiLC4uLn0pIOC5gOC4nuC4t+C5iOC4reC4luC4reC4lOC4o+C4q+C4seC4qic+PC90ZXh0YXJlYT4KICAgICAgPGRpdiBjbGFzcz0ibGFzLXJvdyIgc3R5bGU9Imp1c3RpZnktY29udGVudDpzcGFjZS1iZXR3ZWVuIj4KICAgICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imxhcy1idG4iIGlkPSJsYXNSc2FDb3B5T3V0Ij7guITguLHguJTguKXguK3guIHguJzguKXguKXguLHguJ7guJjguYw8L2J1dHRvbj4KICAgICAgICA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Imxhcy1idG4gc2FmZSIgaWQ9Imxhc1JzYURlY3J5cHRCdG4iPuC4luC4reC4lOC4o+C4q+C4seC4qjwvYnV0dG9uPgogICAgICA8L2Rpdj4KICAgICAgPHRleHRhcmVhIGlkPSJsYXNSc2FPdXRwdXQiIHJvd3M9IjUiIHBsYWNlaG9sZGVyPSLguJzguKXguKXguLHguJ7guJjguYzguKvguKXguLHguIfguJbguK3guJTguKPguKvguLHguKrguIjguLDguYHguKrguJTguIfguJfguLXguYjguJnguLXguYgiIHJlYWRvbmx5IHN0eWxlPSJtYXJnaW4tdG9wOjEwcHgiPjwvdGV4dGFyZWE+CiAgICA8L2Rpdj4KICA8L2Rpdj4KPC9kaXY+CjxkaXYgY2xhc3M9Imxhcy1vdmVybGF5IiBpZD0ibGFzU3lzT3ZlcmxheSIgaGlkZGVuPgogIDxkaXYgY2xhc3M9Imxhcy1jYXJkIj4KICAgIDxoMz5TeXN0ZW0gLyBEb2N0b3IgKENsYXVkZSBDb2RlIE1vZGUpIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0ibGFzLWJ0biIgaWQ9Imxhc1N5c0Nsb3NlIj7guJvguLTguJQ8L2J1dHRvbj48L2gzPgogICAgPGRpdiBpZD0ibGFzU3lzQm9keSIgc3R5bGU9ImZvbnQtZmFtaWx5OnVpLW1vbm9zcGFjZSxTRk1vbm8tUmVndWxhcixNZW5sbyxDb25zb2xhcyxtb25vc3BhY2U7Zm9udC1zaXplOjEycHg7bGluZS1oZWlnaHQ6MS42NTt3aGl0ZS1zcGFjZTpwcmUtd3JhcCI+PC9kaXY+CiAgICA8ZGl2IGNsYXNzPSJsYXMtcm93Ij4KICAgICAgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGNsYXNzPSJsYXMtYnRuIHNhZmUiIGlkPSJsYXNTeXNSZWZyZXNoIj7guJXguKPguKfguIjguKPguLDguJrguJrguYPguKvguKHguYg8L2J1dHRvbj4KICAgIDwvZGl2PgogIDwvZGl2Pgo8L2Rpdj4KPHNjcmlwdD4KInVzZSBzdHJpY3QiOwovKiA9PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0KICAgQUkgQ09OTkVDVE9SICDigJQgIOC4quC5iOC4p+C4meC5gOC4lOC4teC4ouC4p+C4l+C4teC5iOC4leC5ieC4reC4h+C5geC4geC5ieC5gOC4oeC4t+C5iOC4reC4iOC4sOC4leC5iOC4rSBBSSDguJXguLHguKfguK3guLfguYjguJkKICAg4LiE4LmI4Liy4LmA4Lij4Li04LmI4Lih4LiV4LmJ4LiZ4LiE4Li44Lii4LiB4Lix4LiaIGxsYW1hLXNlcnZlciAoQVBJIOC5geC4muC4miBPcGVuQUkpCgogICBjaGVja0FJKGNmZykgLT4gUHJvbWlzZTx7IHN0YXRlOiAib2siIHwgIndhaXQiIHwgIm9mZiIsIGxhYmVsOiBzdHJpbmcgfT4KCiAgIGFza0FJKHsgbWVzc2FnZXMsIGNmZywgc2lnbmFsLCBvblRleHQsIG9uVGhpbmsgfSkgLT4gUHJvbWlzZTx7IHRwcz86IG51bWJlciB9PgogICAgIG1lc3NhZ2VzIDogW3sgcm9sZTogInN5c3RlbSJ8InVzZXIifCJhc3Npc3RhbnQiLCBjb250ZW50IH1dCiAgICAgICAgICAgICAgICBjb250ZW50IOC5gOC4m+C5h+C4mSBzdHJpbmcg4Lir4Lij4Li34LitIGFycmF5IOC4guC4reC4hwogICAgICAgICAgICAgICAgeyB0eXBlOiJ0ZXh0IiwgdGV4dCB9IOC5geC4peC4sCB7IHR5cGU6ImltYWdlX3VybCIsIGltYWdlX3VybDp7IHVybDoiZGF0YTouLi4iIH0gfQogICAgIG9uVGV4dChzKSAg4LmA4Lij4Li14Lii4LiB4LiX4Li44LiB4LiE4Lij4Lix4LmJ4LiH4LiX4Li14LmI4LmE4LiU4LmJ4LiC4LmJ4Lit4LiE4Lin4Liy4Lih4LiE4Liz4LiV4Lit4Lia4LiK4Li04LmJ4LiZ4LmD4Lir4Lih4LmICiAgICAgb25UaGluayhzKSDguILguYnguK3guITguKfguLLguKHguILguLHguYnguJnguJXguK3guJnguIHguLLguKPguITguLTguJQgKOC5hOC4oeC5iOC4oeC4teC4geC5h+C5hOC4oeC5iOC4leC5ieC4reC4h+C5gOC4o+C4teC4ouC4gSkKICAgICBzaWduYWwgICAgIEFib3J0U2lnbmFsIOC4guC4reC4h+C4m+C4uOC5iOC4oSAi4Lir4Lii4Li44LiUIgogICAgIOC4luC5ieC4suC4nuC4peC4suC4lOC5g+C4q+C5iSB0aHJvdyBFcnJvciDguJ7guKPguYnguK3guKHguILguYnguK3guITguKfguLLguKHguJfguLXguYjguIjguLDguYHguKrguJTguIfguYPguKvguYnguJzguLnguYnguYPguIrguYkKICAgPT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09ICovCmNvbnN0IGFwaUJhc2UgPSBjZmcgPT4gKGNmZy51cmwudHJpbSgpIHx8IGRlZmF1bHRVcmwpLnJlcGxhY2UoL1wvKyQvLCAiIik7CmNvbnN0IGhlYWRlcnMgPSAoY2ZnLCBiYXNlID0ge30pID0+IGNmZy5rZXkgPyB7IC4uLmJhc2UsIEF1dGhvcml6YXRpb246IGBCZWFyZXIgJHtjZmcua2V5fWAgfSA6IGJhc2U7CmFzeW5jIGZ1bmN0aW9uIGdldEpTT04oY2ZnLCBwYXRoKSB7CiAgY29uc3QgcmVzID0gYXdhaXQgZmV0Y2goYXBpQmFzZShjZmcpICsgcGF0aCwgeyBoZWFkZXJzOiBoZWFkZXJzKGNmZyksIGNyZWRlbnRpYWxzOiAiaW5jbHVkZSIsIGNhY2hlOiAibm8tc3RvcmUiLCBzaWduYWw6IEFib3J0U2lnbmFsLnRpbWVvdXQoNDAwMCkgfSk7CiAgaWYgKCFyZXMub2spIHRocm93IE9iamVjdC5hc3NpZ24obmV3IEVycm9yKGBIVFRQICR7cmVzLnN0YXR1c31gKSwgeyBzdGF0dXM6IHJlcy5zdGF0dXMgfSk7CiAgcmV0dXJuIHJlcy5qc29uKCk7Cn0KCmFzeW5jIGZ1bmN0aW9uIGxpc3RNb2RlbHMoY2ZnKSB7CiAgY29uc3QgW3NlcnZlciwgY2F0YWxvZ10gPSBhd2FpdCBQcm9taXNlLmFsbChbZ2V0SlNPTihjZmcsICIvdjEvbW9kZWxzIiksIGdldEpTT04oY2ZnLCAiL21vZGVscy5qc29uIikuY2F0Y2goKCkgPT4gbnVsbCldKTsKICBjb25zdCBsaXZlID0gbmV3IE1hcCgoc2VydmVyLmRhdGEgfHwgW10pLm1hcChtID0+IFttLmlkLCBtXSkpOwogIGNvbnN0IHN0YXRlT2YgPSBtID0+IG0/LnN0YXR1cz8uZmFpbGVkID8gImZhaWxlZCIgOiBtPy5zdGF0dXM/LnZhbHVlIHx8ICJsb2FkZWQiOwogIGNvbnN0IG1vZGVscyA9IChjYXRhbG9nPy5tb2RlbHMgfHwgW10pLm1hcChjID0+ICh7IC4uLmMsIGluc3RhbGxlZDogbGl2ZS5oYXMoYy5pZCksIHN0YXR1czogc3RhdGVPZihsaXZlLmdldChjLmlkKSkgfSkpOwogIGNvbnN0IHNlZW4gPSBuZXcgU2V0KG1vZGVscy5tYXAobSA9PiBtLmlkKSk7CiAgZm9yIChjb25zdCBbaWQsIG1dIG9mIGxpdmUpIHsKICAgIGlmICghc2Vlbi5oYXMoaWQpKSBtb2RlbHMucHVzaCh7IGlkLCBuYW1lOiBpZC5zcGxpdCgvW1xcL10vKS5wb3AoKS5yZXBsYWNlKC9cLmdndWYkL2ksICIiKSwgc2l6ZTogIiIsIG5vdGU6ICIiLCBpbnN0YWxsZWQ6IHRydWUsCiAgICAgIHZpc2lvbjogISFtLmFyY2hpdGVjdHVyZT8uaW5wdXRfbW9kYWxpdGllcz8uaW5jbHVkZXMoImltYWdlIiksIHN0YXR1czogc3RhdGVPZihtKSB9KTsKICB9CiAgcmV0dXJuIHsgbW9kZWxzLCBmYWxsYmFjazogY2F0YWxvZz8uZGVmYXVsdCwgY2F0YWxvZyB9Owp9Cgphc3luYyBmdW5jdGlvbiBsb2FkTW9kZWwoY2ZnLCBpZCkgewogIGF3YWl0IGZldGNoKGFwaUJhc2UoY2ZnKSArICIvbW9kZWxzL2xvYWQiLCB7IG1ldGhvZDogIlBPU1QiLCBjcmVkZW50aWFsczogImluY2x1ZGUiLCBoZWFkZXJzOiBoZWFkZXJzKGNmZywgeyAiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24iIH0pLCBib2R5OiBKU09OLnN0cmluZ2lmeSh7IG1vZGVsOiBpZCB9KSB9KS5jYXRjaCgoKSA9PiB7fSk7Cn0KCmFzeW5jIGZ1bmN0aW9uIGNoZWNrQUkoY2ZnKSB7CiAgdHJ5IHsKICAgIGNvbnN0IHJlcyA9IGF3YWl0IGZldGNoKGFwaUJhc2UoY2ZnKSArICIvaGVhbHRoIiwgeyBzaWduYWw6IEFib3J0U2lnbmFsLnRpbWVvdXQoMzAwMCkgfSk7CiAgICBpZiAocmVzLnN0YXR1cyA9PT0gNTAzKSByZXR1cm4geyBzdGF0ZTogIndhaXQiLCBsYWJlbDogIuC4geC4s+C4peC4seC4h+C5gOC4o+C4tOC5iOC4oeC4o+C4sOC4muC4miIsIG1vZGVsczogW10gfTsKICAgIGlmICghcmVzLm9rKSByZXR1cm4geyBzdGF0ZTogIm9mZiIsIGxhYmVsOiBg4LmA4LiL4Li04Lij4LmM4Lif4LmA4Lin4Lit4Lij4LmM4LiV4Lit4LiaIEhUVFAgJHtyZXMuc3RhdHVzfWAsIG1vZGVsczogW10gfTsKICAgIGNvbnN0IHsgbW9kZWxzLCBmYWxsYmFjaywgY2F0YWxvZyB9ID0gYXdhaXQgbGlzdE1vZGVscyhjZmcpOwogICAgY29uc3QgcmVhZHkgPSBtb2RlbHMuZmlsdGVyKG0gPT4gbS5pbnN0YWxsZWQpOwogICAgY29uc3QgbW9kZWwgPSByZWFkeS5maW5kKG0gPT4gbS5pZCA9PT0gY2ZnLm1vZGVsKSB8fCByZWFkeS5maW5kKG0gPT4gbS5pZCA9PT0gZmFsbGJhY2spIHx8IHJlYWR5WzBdOwogICAgaWYgKCFtb2RlbCkgcmV0dXJuIHsgc3RhdGU6ICJvZmYiLCBsYWJlbDogIuC4ouC4seC4h+C5hOC4oeC5iOC4oeC4teC5guC4oeC5gOC4lOC4pSIsIG1vZGVscywgY2F0YWxvZywgZmFsbGJhY2sgfTsKICAgIGNvbnN0IFtzdGF0ZSwgdGFpbF0gPSBtb2RlbC5zdGF0dXMgPT09ICJmYWlsZWQiID8gWyJvZmYiLCAiIOC5guC4q+C4peC4lOC5hOC4oeC5iOC5hOC4lOC5iSJdIDogbW9kZWwuc3RhdHVzID09PSAibG9hZGluZyIgPyBbIndhaXQiLCAiIOC4geC4s+C4peC4seC4h+C5guC4q+C4peC4lCJdIDogWyJvayIsICIiXTsKICAgIHJldHVybiB7IHN0YXRlLCBsYWJlbDogYCR7bW9kZWwubmFtZX0gJHttb2RlbC5zaXplfWAudHJpbSgpICsgdGFpbCwgbW9kZWxzLCBtb2RlbCwgY2F0YWxvZywgZmFsbGJhY2sgfTsKICB9IGNhdGNoIChlKSB7CiAgICByZXR1cm4geyBzdGF0ZTogIm9mZiIsIGxhYmVsOiBlLnN0YXR1cyA9PT0gNDAxID8gIuC5g+C4quC5iCBBUEkga2V5IOC5g+C4meC4leC4seC5ieC4h+C4hOC5iOC4siIgOiAi4Lii4Lix4LiH4LmE4Lih4LmI4LmE4LiU4LmJ4LiV4LmI4LitIEFJIiwgbW9kZWxzOiBbXSB9OwogIH0KfQoKYXN5bmMgZnVuY3Rpb24gYXNrQUkoeyBtZXNzYWdlcywgY2ZnLCBtb2RlbCwgc2lnbmFsLCBvblRleHQsIG9uVGhpbmsgfSkgewogIGxldCByZXM7CiAgdHJ5IHsKICAgIGNvbnN0IF9sYXNUb2sgPSAoKCkgPT4geyB0cnkgeyByZXR1cm4gc2Vzc2lvblN0b3JhZ2UuZ2V0SXRlbSgibGFzX3Rva2VuIikgfHwgIiI7IH0gY2F0Y2ggeyByZXR1cm4gIiI7IH0gfSkoKTsKICAgIGNvbnN0IF9hc2tIZHJzID0gaGVhZGVycyhjZmcsIHsgIkNvbnRlbnQtVHlwZSI6ICJhcHBsaWNhdGlvbi9qc29uIiB9KTsKICAgIGlmIChfbGFzVG9rICYmICFfYXNrSGRycy5BdXRob3JpemF0aW9uKSBfYXNrSGRycy5BdXRob3JpemF0aW9uID0gYEJlYXJlciAke19sYXNUb2t9YDsKICAgIHJlcyA9IGF3YWl0IGZldGNoKGFwaUJhc2UoY2ZnKSArICIvdjEvY2hhdC9jb21wbGV0aW9ucyIsIHsKICAgICAgbWV0aG9kOiAiUE9TVCIsCiAgICAgIGNyZWRlbnRpYWxzOiAiaW5jbHVkZSIsCiAgICAgIGhlYWRlcnM6IF9hc2tIZHJzLAogICAgICBib2R5OiBKU09OLnN0cmluZ2lmeSh7IG1vZGVsLCBtZXNzYWdlcywgdGVtcGVyYXR1cmU6IGNmZy50ZW1wLCB0b3BfcDogY2ZnLnRvcFAsIG1heF90b2tlbnM6IGNmZy5tYXhUb2tlbnMsIHN0cmVhbTogdHJ1ZSwgY2hhdF90ZW1wbGF0ZV9rd2FyZ3M6IHsgZW5hYmxlX3RoaW5raW5nOiBjZmcudGhpbmsgfSB9KSwKICAgICAgc2lnbmFsCiAgICB9KTsKICB9IGNhdGNoIChlKSB7CiAgICBpZiAoZS5uYW1lID09PSAiQWJvcnRFcnJvciIpIHRocm93IGU7CiAgICB0aHJvdyBuZXcgRXJyb3IoYOC4leC4tOC4lOC4leC5iOC4rSAke2FwaUJhc2UoY2ZnKX0g4LmE4Lih4LmI4LmE4LiU4LmJIOC4leC4o+C4p+C4iOC4p+C5iOC4suC4nuC4tOC4oeC4nuC5jCBsb2NhbGFpX3N0YXJ0IOC5geC4peC5ieC4p2ApOwogIH0KICBpZiAoIXJlcy5vaykgewogICAgY29uc3QgZGV0YWlsID0gYXdhaXQgcmVzLmpzb24oKS5jYXRjaCgoKSA9PiBudWxsKTsKICAgIGlmIChkZXRhaWw/LmVycm9yPy50eXBlID09PSAiZXhjZWVkX2NvbnRleHRfc2l6ZV9lcnJvciIpIHRocm93IE9iamVjdC5hc3NpZ24obmV3IEVycm9yKCLguILguYnguK3guITguKfguLLguKHguKvguKPguLfguK3guYTguJ/guKXguYzguKLguLLguKfguYDguIHguLTguJnguITguKfguLLguKHguIjguLPguILguK3guIfguYLguKHguYDguJTguKUgKOC5gOC4nuC4tOC5iOC4oSBDVFgg4LmD4LiZIH4vbG9jYWwtYWkvY29uZmlnKSIpLCB7IGNvZGU6ICJjdHgiIH0pOwogICAgaWYgKHJlcy5zdGF0dXMgPT09IDQwMSkgdGhyb3cgbmV3IEVycm9yKCJBUEkga2V5IOC5hOC4oeC5iOC4luC4ueC4geC4leC5ieC4reC4hyIpOwogICAgdGhyb3cgbmV3IEVycm9yKGRldGFpbD8uZXJyb3I/Lm1lc3NhZ2UgfHwgYOC5gOC4i+C4tOC4o+C5jOC4n+C5gOC4p+C4reC4o+C5jOC4leC4reC4miBIVFRQICR7cmVzLnN0YXR1c31gKTsKICB9CiAgY29uc3QgcmVhZGVyID0gcmVzLmJvZHkuZ2V0UmVhZGVyKCksIGRlY29kZXIgPSBuZXcgVGV4dERlY29kZXIoKTsKICBsZXQgYnVmZmVyID0gIiIsIHRwczsKICBmb3IgKDs7KSB7CiAgICBjb25zdCB7IHZhbHVlLCBkb25lIH0gPSBhd2FpdCByZWFkZXIucmVhZCgpOwogICAgYnVmZmVyICs9IGRvbmUgPyBkZWNvZGVyLmRlY29kZSgpICsgIlxuIiA6IGRlY29kZXIuZGVjb2RlKHZhbHVlLCB7IHN0cmVhbTogdHJ1ZSB9KTsKICAgIGNvbnN0IGxpbmVzID0gYnVmZmVyLnNwbGl0KCJcbiIpOwogICAgYnVmZmVyID0gbGluZXMucG9wKCk7CiAgICBmb3IgKGNvbnN0IGxpbmUgb2YgbGluZXMpIHsKICAgICAgaWYgKCFsaW5lLnN0YXJ0c1dpdGgoImRhdGE6IikpIGNvbnRpbnVlOwogICAgICBjb25zdCBwYXlsb2FkID0gbGluZS5zbGljZSg1KS50cmltKCk7CiAgICAgIGlmICghcGF5bG9hZCB8fCBwYXlsb2FkID09PSAiW0RPTkVdIikgY29udGludWU7CiAgICAgIGNvbnN0IGpzb24gPSBKU09OLnBhcnNlKHBheWxvYWQpOwogICAgICBpZiAoanNvbi5lcnJvcikgdGhyb3cgbmV3IEVycm9yKGpzb24uZXJyb3IubWVzc2FnZSB8fCAi4LmC4Lih4LmA4LiU4Lil4LiV4Lit4Lia4LiB4Lil4Lix4Lia4LmE4Lih4LmI4Liq4Liz4LmA4Lij4LmH4LiIIik7CiAgICAgIGNvbnN0IGRlbHRhID0ganNvbi5jaG9pY2VzPy5bMF0/LmRlbHRhIHx8IHt9OwogICAgICBpZiAoZGVsdGEucmVhc29uaW5nX2NvbnRlbnQpIG9uVGhpbmsoZGVsdGEucmVhc29uaW5nX2NvbnRlbnQpOwogICAgICBpZiAoZGVsdGEuY29udGVudCkgb25UZXh0KGRlbHRhLmNvbnRlbnQpOwogICAgICBpZiAoanNvbi50aW1pbmdzPy5wcmVkaWN0ZWRfcGVyX3NlY29uZCkgdHBzID0ganNvbi50aW1pbmdzLnByZWRpY3RlZF9wZXJfc2Vjb25kOwogICAgfQogICAgaWYgKGRvbmUpIHJldHVybiB7IHRwcyB9OwogIH0KfQovKiA9PT09PT09PT09PT09PT09PT09PT09PSDguIjguJrguKrguYjguKfguJkgQUkgQ09OTkVDVE9SID09PT09PT09PT09PT09PT09PT09PT09PSAqLwoKY29uc3QgJCA9IGlkID0+IGRvY3VtZW50LmdldEVsZW1lbnRCeUlkKGlkKTsKY29uc3QgZXNjID0gcyA9PiBTdHJpbmcocykucmVwbGFjZSgvWyY8PiInXS9nLCBjID0+ICh7IiYiOiImYW1wOyIsIjwiOiImbHQ7IiwiPiI6IiZndDsiLCciJzoiJnF1b3Q7IiwiJyI6IiYjMzk7In1bY10pKTsKY29uc3QgbG9hZCA9IChrLCBkKSA9PiB7IHRyeSB7IHJldHVybiBKU09OLnBhcnNlKGxvY2FsU3RvcmFnZS5nZXRJdGVtKGspKSA/PyBkOyB9IGNhdGNoIHsgcmV0dXJuIGQ7IH0gfTsKY29uc3Qgc2F2ZSA9IChrLCB2KSA9PiB7IHRyeSB7IGxvY2FsU3RvcmFnZS5zZXRJdGVtKGssIEpTT04uc3RyaW5naWZ5KHYpKTsgcmV0dXJuIHRydWU7IH0gY2F0Y2ggeyByZXR1cm4gZmFsc2U7IH0gfTsKY29uc3QgaWNvbiA9IG4gPT4gYDxzdmcgY2xhc3M9ImkiIGFyaWEtaGlkZGVuPSJ0cnVlIj48dXNlIGhyZWY9IiNpLSR7bn0iLz48L3N2Zz5gOwpjb25zdCBzbGVlcCA9IG1zID0+IG5ldyBQcm9taXNlKHIgPT4gc2V0VGltZW91dChyLCBtcykpOwpjb25zdCBmbXRTaXplID0gbiA9PiBuIDwgMTAyNCA/IGAke259IEJgIDogbiA8IDEwNDg1NzYgPyBgJHsobiAvIDEwMjQpLnRvRml4ZWQoMSl9IEtCYCA6IGAkeyhuIC8gMTA0ODU3NikudG9GaXhlZCgxKX0gTUJgOwoKY29uc3QgTUFYX1RFWFQgPSAyMDAwMDAsIE1BWF9JTUFHRSA9IDggKiAxMDI0ICogMTAyNDsKY29uc3QgZGVmYXVsdFVybCA9IGxvY2F0aW9uLnByb3RvY29sLnN0YXJ0c1dpdGgoImh0dHAiKSA/IGxvY2F0aW9uLm9yaWdpbiA6ICJodHRwOi8vMTI3LjAuMC4xOjgwODAiOwpjb25zdCBERUZBVUxUUyA9IHsgdXJsOiAiIiwga2V5OiAiIiwgc3lzdGVtOiAiIiwgdGVtcDogMC43LCB0b3BQOiAwLjksIG1heFRva2VuczogMTAyNCwgbW9kZWw6ICIiLCB0aGluazogZmFsc2UsCiAgdGVtcEF1dG86IHRydWUsIHRoZW1lOiAiYXV0byIsIGFjY2VudDogInZpb2xldCIsIGZvbnQ6IDEsIHJlZHVjZTogZmFsc2UsIGVudGVyOiB0cnVlLCBhdXRvTW9kZTogdHJ1ZSwgc2JVcmw6ICIiLCBzYlRva2VuOiAiIiwgc2JUaW1lb3V0OiAzMCB9Owpjb25zdCBjZmcgPSBPYmplY3QuYXNzaWduKHt9LCBERUZBVUxUUywgbG9hZCgibGFzLmNmZyIsIHt9KSk7CmlmIChjZmcudXJsID09PSBkZWZhdWx0VXJsKSBjZmcudXJsID0gIiI7CmNvbnN0IHNpdGUgPSB7IHNhbmRib3hPbjogdHJ1ZSwgc2FuZGJveFBvcnQ6IDgwODEsIHZlcnNpb246ICIiIH07CgooKCkgPT4gewogIGNvbnN0IG0gPSBsb2NhdGlvbi5oYXNoLm1hdGNoKC9bIyZdc2I9KFtcdy1dezE2LH0pLyk7CiAgaWYgKCFtKSByZXR1cm47CiAgY2ZnLnNiVG9rZW4gPSBtWzFdOwogIHNhdmUoImxhcy5jZmciLCBjZmcpOwogIGhpc3RvcnkucmVwbGFjZVN0YXRlKG51bGwsICIiLCBsb2NhdGlvbi5wYXRobmFtZSArIGxvY2F0aW9uLnNlYXJjaCk7Cn0pKCk7CgpmdW5jdGlvbiBkb3dubG9hZEJsb2IobmFtZSwgYmxvYikgewogIGNvbnN0IGEgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJhIik7CiAgYS5ocmVmID0gVVJMLmNyZWF0ZU9iamVjdFVSTChibG9iKTsKICBhLmRvd25sb2FkID0gbmFtZTsKICBkb2N1bWVudC5ib2R5LmFwcGVuZChhKTsKICBhLmNsaWNrKCk7CiAgYS5yZW1vdmUoKTsKICBzZXRUaW1lb3V0KCgpID0+IFVSTC5yZXZva2VPYmplY3RVUkwoYS5ocmVmKSwgMTAwMDApOwp9CmNvbnN0IGRvd25sb2FkID0gKG5hbWUsIHRleHQpID0+IGRvd25sb2FkQmxvYihuYW1lLCBuZXcgQmxvYihbdGV4dF0sIHsgdHlwZTogInRleHQvcGxhaW47Y2hhcnNldD11dGYtOCIgfSkpOwoKY29uc3QgQ1JDID0gKCgpID0+IHsKICBjb25zdCB0ID0gbmV3IFVpbnQzMkFycmF5KDI1Nik7CiAgZm9yIChsZXQgbiA9IDA7IG4gPCAyNTY7IG4rKykgeyBsZXQgYyA9IG47IGZvciAobGV0IGsgPSAwOyBrIDwgODsgaysrKSBjID0gYyAmIDEgPyAweEVEQjg4MzIwIF4gKGMgPj4+IDEpIDogYyA+Pj4gMTsgdFtuXSA9IGMgPj4+IDA7IH0KICByZXR1cm4gdDsKfSkoKTsKY29uc3QgY3JjMzIgPSB1OCA9PiB7IGxldCBjID0gLTE7IGZvciAobGV0IGkgPSAwOyBpIDwgdTgubGVuZ3RoOyBpKyspIGMgPSBDUkNbKGMgXiB1OFtpXSkgJiAyNTVdIF4gKGMgPj4+IDgpOyByZXR1cm4gfmMgPj4+IDA7IH07CmZ1bmN0aW9uIG1ha2VaaXAoZmlsZXMpIHsKICBjb25zdCBlbmMgPSBuZXcgVGV4dEVuY29kZXIoKSwgcGFydHMgPSBbXSwgY2VudHJhbCA9IFtdOwogIGNvbnN0IG5vdyA9IG5ldyBEYXRlKCk7CiAgY29uc3QgdGltZSA9IChub3cuZ2V0SG91cnMoKSA8PCAxMSkgfCAobm93LmdldE1pbnV0ZXMoKSA8PCA1KSB8IChub3cuZ2V0U2Vjb25kcygpID4+IDEpOwogIGNvbnN0IGRhdGUgPSAoKG5vdy5nZXRGdWxsWWVhcigpIC0gMTk4MCkgPDwgOSkgfCAoKG5vdy5nZXRNb250aCgpICsgMSkgPDwgNSkgfCBub3cuZ2V0RGF0ZSgpOwogIGxldCBvZmZzZXQgPSAwOwogIGZvciAoY29uc3QgZiBvZiBmaWxlcykgewogICAgY29uc3QgbmFtZSA9IGVuYy5lbmNvZGUoZi5uYW1lKSwgY3JjID0gY3JjMzIoZi5kYXRhKSwgc2l6ZSA9IGYuZGF0YS5sZW5ndGg7CiAgICBjb25zdCBsaCA9IG5ldyBEYXRhVmlldyhuZXcgQXJyYXlCdWZmZXIoMzApKTsKICAgIGxoLnNldFVpbnQzMigwLCAweDA0MDM0YjUwLCB0cnVlKTsgbGguc2V0VWludDE2KDQsIDIwLCB0cnVlKTsgbGguc2V0VWludDE2KDYsIDB4MDgwMCwgdHJ1ZSk7CiAgICBsaC5zZXRVaW50MTYoMTAsIHRpbWUsIHRydWUpOyBsaC5zZXRVaW50MTYoMTIsIGRhdGUsIHRydWUpOyBsaC5zZXRVaW50MzIoMTQsIGNyYywgdHJ1ZSk7CiAgICBsaC5zZXRVaW50MzIoMTgsIHNpemUsIHRydWUpOyBsaC5zZXRVaW50MzIoMjIsIHNpemUsIHRydWUpOyBsaC5zZXRVaW50MTYoMjYsIG5hbWUubGVuZ3RoLCB0cnVlKTsKICAgIHBhcnRzLnB1c2gobmV3IFVpbnQ4QXJyYXkobGguYnVmZmVyKSwgbmFtZSwgZi5kYXRhKTsKICAgIGNvbnN0IGNoID0gbmV3IERhdGFWaWV3KG5ldyBBcnJheUJ1ZmZlcig0NikpOwogICAgY2guc2V0VWludDMyKDAsIDB4MDIwMTRiNTAsIHRydWUpOyBjaC5zZXRVaW50MTYoNCwgMjAsIHRydWUpOyBjaC5zZXRVaW50MTYoNiwgMjAsIHRydWUpOyBjaC5zZXRVaW50MTYoOCwgMHgwODAwLCB0cnVlKTsKICAgIGNoLnNldFVpbnQxNigxMiwgdGltZSwgdHJ1ZSk7IGNoLnNldFVpbnQxNigxNCwgZGF0ZSwgdHJ1ZSk7IGNoLnNldFVpbnQzMigxNiwgY3JjLCB0cnVlKTsKICAgIGNoLnNldFVpbnQzMigyMCwgc2l6ZSwgdHJ1ZSk7IGNoLnNldFVpbnQzMigyNCwgc2l6ZSwgdHJ1ZSk7IGNoLnNldFVpbnQxNigyOCwgbmFtZS5sZW5ndGgsIHRydWUpOyBjaC5zZXRVaW50MzIoNDIsIG9mZnNldCwgdHJ1ZSk7CiAgICBjZW50cmFsLnB1c2gobmV3IFVpbnQ4QXJyYXkoY2guYnVmZmVyKSwgbmFtZSk7CiAgICBvZmZzZXQgKz0gMzAgKyBuYW1lLmxlbmd0aCArIHNpemU7CiAgfQogIGNvbnN0IGVuZCA9IG5ldyBEYXRhVmlldyhuZXcgQXJyYXlCdWZmZXIoMjIpKTsKICBlbmQuc2V0VWludDMyKDAsIDB4MDYwNTRiNTAsIHRydWUpOyBlbmQuc2V0VWludDE2KDgsIGZpbGVzLmxlbmd0aCwgdHJ1ZSk7IGVuZC5zZXRVaW50MTYoMTAsIGZpbGVzLmxlbmd0aCwgdHJ1ZSk7CiAgZW5kLnNldFVpbnQzMigxMiwgY2VudHJhbC5yZWR1Y2UoKG4sIHApID0+IG4gKyBwLmxlbmd0aCwgMCksIHRydWUpOyBlbmQuc2V0VWludDMyKDE2LCBvZmZzZXQsIHRydWUpOwogIHJldHVybiBuZXcgQmxvYihbLi4ucGFydHMsIC4uLmNlbnRyYWwsIG5ldyBVaW50OEFycmF5KGVuZC5idWZmZXIpXSwgeyB0eXBlOiAiYXBwbGljYXRpb24vemlwIiB9KTsKfQoKY29uc3QgU0IgPSB7CiAgc3RhdGU6ICJvZmYiLAogIGluZm86IG51bGwsCiAgcmVhc29uOiAiIiwKICBiYXNlKCkgeyByZXR1cm4gKGNmZy5zYlVybC50cmltKCkgfHwgYXBpQmFzZShjZmcpKS5yZXBsYWNlKC9cLyskLywgIiIpOyB9LAogIGF1dGgoZXh0cmEgPSB7fSkgeyByZXR1cm4gY2ZnLnNiVG9rZW4gPyB7IEF1dGhvcml6YXRpb246IGBCZWFyZXIgJHtjZmcuc2JUb2tlbn1gLCAuLi5leHRyYSB9IDogeyAuLi5leHRyYSB9OyB9LAogIGFzeW5jIGZhaWwocmVzKSB7CiAgICBjb25zdCBkID0gYXdhaXQgcmVzLmpzb24oKS5jYXRjaCgoKSA9PiBudWxsKTsKICAgIGlmIChyZXMuc3RhdHVzID09PSA0MDEpIHsgdGhpcy5zdGF0ZSA9ICJsb2NrZWQiOyB9CiAgICB0aHJvdyBuZXcgRXJyb3IoZD8ubWVzc2FnZSB8fCAocmVzLnN0YXR1cyA9PT0gNDAxID8gIuC4o+C4q+C4seC4qiBzYW5kYm94IOC5hOC4oeC5iOC4luC4ueC4geC4leC5ieC4reC4hyIgOiBgc2FuZGJveCDguJXguK3guJogSFRUUCAke3Jlcy5zdGF0dXN9YCkpOwogIH0sCiAgYXN5bmMgY2hlY2soKSB7CiAgICBpZiAoIXNpdGUuc2FuZGJveE9uKSB7IHRoaXMuc3RhdGUgPSAib2ZmIjsgdGhpcy5yZWFzb24gPSAi4Lib4Li04LiU4Lit4Lii4Li54LmIIChTQU5EQk9YPTAg4LmD4LiZIH4vbG9jYWwtYWkvY29uZmlnKSI7IHJldHVybiB0aGlzLnN0YXRlOyB9CiAgICB0cnkgewogICAgICBjb25zdCBwaW5nID0gYXdhaXQgZmV0Y2godGhpcy5iYXNlKCkgKyAiL3BpbmciLCB7IHNpZ25hbDogQWJvcnRTaWduYWwudGltZW91dCgyMDAwKSwgY2FjaGU6ICJuby1zdG9yZSIgfSk7CiAgICAgIGlmICghcGluZy5vaykgdGhyb3cgbmV3IEVycm9yKCJwaW5nIik7CiAgICB9IGNhdGNoIHsKICAgICAgdGhpcy5zdGF0ZSA9ICJvZmYiOyB0aGlzLmluZm8gPSBudWxsOwogICAgICB0aGlzLnJlYXNvbiA9ICLguYTguKHguYjguJ7guJogc2FuZGJveDog4Lie4Li04Lih4Lie4LmMIGxvY2FsYWlfc3RhcnQg4Lir4Lij4Li34Lit4LmD4LiK4LmJ4LmE4LiU4LmJ4LmA4LiJ4Lie4Liy4Liw4LmD4LiZ4Lih4Li34Lit4LiW4Li34Lit4LmA4LiE4Lij4Li34LmI4Lit4LiH4LiZ4Li14LmJIjsKICAgICAgcmV0dXJuIHRoaXMuc3RhdGU7CiAgICB9CiAgICB0cnkgewogICAgICBjb25zdCByZXMgPSBhd2FpdCBmZXRjaCh0aGlzLmJhc2UoKSArICIvaW5mbyIsIHsgaGVhZGVyczogdGhpcy5hdXRoKCksIGNyZWRlbnRpYWxzOiAiaW5jbHVkZSIsIHNpZ25hbDogQWJvcnRTaWduYWwudGltZW91dCgzMDAwKSwgY2FjaGU6ICJuby1zdG9yZSIgfSk7CiAgICAgIGlmIChyZXMuc3RhdHVzID09PSA0MDEpIHsgdGhpcy5zdGF0ZSA9ICJsb2NrZWQiOyB0aGlzLnJlYXNvbiA9ICLguKPguKvguLHguKrguYTguKHguYjguJbguLnguIHguJXguYnguK3guIciOyByZXR1cm4gdGhpcy5zdGF0ZTsgfQogICAgICBpZiAoIXJlcy5vaykgdGhyb3cgbmV3IEVycm9yKHJlcy5zdGF0dXMpOwogICAgICB0aGlzLmluZm8gPSBhd2FpdCByZXMuanNvbigpOwogICAgICB0aGlzLnN0YXRlID0gInJlYWR5IjsgdGhpcy5yZWFzb24gPSAiIjsKICAgIH0gY2F0Y2ggewogICAgICB0aGlzLnN0YXRlID0gIm9mZiI7IHRoaXMucmVhc29uID0gIuC5gOC4iuC4t+C5iOC4reC4oSBzYW5kYm94IOC5hOC4oeC5iOC5hOC4lOC5iSI7CiAgICB9CiAgICByZXR1cm4gdGhpcy5zdGF0ZTsKICB9LAogIGdldCByZWFkeSgpIHsgcmV0dXJuIHRoaXMuc3RhdGUgPT09ICJyZWFkeSI7IH0sCiAgY2FuKGtpbmQpIHsgcmV0dXJuIHRoaXMucmVhZHkgJiYgISF0aGlzLmluZm8/LnJ1bnRpbWVzPy5ba2luZF07IH0sCiAgYXN5bmMgcnVuKG9wdHMsIG9uRXZlbnQsIHNpZ25hbCkgewogICAgY29uc3QgcmVzID0gYXdhaXQgZmV0Y2godGhpcy5iYXNlKCkgKyAiL3J1biIsIHsgbWV0aG9kOiAiUE9TVCIsIGNyZWRlbnRpYWxzOiAiaW5jbHVkZSIsIGhlYWRlcnM6IHRoaXMuYXV0aCh7ICJDb250ZW50LVR5cGUiOiAiYXBwbGljYXRpb24vanNvbiIgfSksIGJvZHk6IEpTT04uc3RyaW5naWZ5KG9wdHMpLCBzaWduYWwgfSk7CiAgICBpZiAoIXJlcy5vaykgYXdhaXQgdGhpcy5mYWlsKHJlcyk7CiAgICBjb25zdCByZWFkZXIgPSByZXMuYm9keS5nZXRSZWFkZXIoKSwgZGVjID0gbmV3IFRleHREZWNvZGVyKCk7CiAgICBsZXQgYnVmID0gIiI7CiAgICBmb3IgKDs7KSB7CiAgICAgIGNvbnN0IHsgdmFsdWUsIGRvbmUgfSA9IGF3YWl0IHJlYWRlci5yZWFkKCk7CiAgICAgIGJ1ZiArPSBkb25lID8gZGVjLmRlY29kZSgpICsgIlxuIiA6IGRlYy5kZWNvZGUodmFsdWUsIHsgc3RyZWFtOiB0cnVlIH0pOwogICAgICBjb25zdCBsaW5lcyA9IGJ1Zi5zcGxpdCgiXG4iKTsKICAgICAgYnVmID0gbGluZXMucG9wKCk7CiAgICAgIGZvciAoY29uc3QgbCBvZiBsaW5lcykgaWYgKGwudHJpbSgpKSBvbkV2ZW50KEpTT04ucGFyc2UobCkpOwogICAgICBpZiAoZG9uZSkgcmV0dXJuOwogICAgfQogIH0sCiAgYXN5bmMgZmlsZXMoKSB7CiAgICBjb25zdCByZXMgPSBhd2FpdCBmZXRjaCh0aGlzLmJhc2UoKSArICIvZmlsZXMiLCB7IGNyZWRlbnRpYWxzOiAiaW5jbHVkZSIsIGhlYWRlcnM6IHRoaXMuYXV0aCgpLCBjYWNoZTogIm5vLXN0b3JlIiB9KTsKICAgIGlmICghcmVzLm9rKSBhd2FpdCB0aGlzLmZhaWwocmVzKTsKICAgIHJldHVybiAoYXdhaXQgcmVzLmpzb24oKSkuZmlsZXM7CiAgfSwKICBhc3luYyBnZXQocGF0aCkgewogICAgY29uc3QgcmVzID0gYXdhaXQgZmV0Y2goYCR7dGhpcy5iYXNlKCl9L2ZpbGU/cGF0aD0ke2VuY29kZVVSSUNvbXBvbmVudChwYXRoKX1gLCB7IGNyZWRlbnRpYWxzOiAiaW5jbHVkZSIsIGhlYWRlcnM6IHRoaXMuYXV0aCgpLCBjYWNoZTogIm5vLXN0b3JlIiB9KTsKICAgIGlmICghcmVzLm9rKSBhd2FpdCB0aGlzLmZhaWwocmVzKTsKICAgIHJldHVybiByZXMuYmxvYigpOwogIH0sCiAgYXN5bmMgcHV0KHBhdGgsIGJvZHkpIHsKICAgIGNvbnN0IHJlcyA9IGF3YWl0IGZldGNoKGAke3RoaXMuYmFzZSgpfS9maWxlP3BhdGg9JHtlbmNvZGVVUklDb21wb25lbnQocGF0aCl9YCwgeyBtZXRob2Q6ICJQVVQiLCBjcmVkZW50aWFsczogImluY2x1ZGUiLCBoZWFkZXJzOiB0aGlzLmF1dGgoKSwgYm9keSB9KTsKICAgIGlmICghcmVzLm9rKSBhd2FpdCB0aGlzLmZhaWwocmVzKTsKICAgIHJldHVybiByZXMuanNvbigpOwogIH0sCiAgYXN5bmMgZGVsKHBhdGgpIHsKICAgIGNvbnN0IHJlcyA9IGF3YWl0IGZldGNoKGAke3RoaXMuYmFzZSgpfS9maWxlP3BhdGg9JHtlbmNvZGVVUklDb21wb25lbnQocGF0aCl9YCwgeyBtZXRob2Q6ICJERUxFVEUiLCBjcmVkZW50aWFsczogImluY2x1ZGUiLCBoZWFkZXJzOiB0aGlzLmF1dGgoKSB9KTsKICAgIGlmICghcmVzLm9rKSBhd2FpdCB0aGlzLmZhaWwocmVzKTsKICB9Cn07CmNvbnN0IHdvcmRzID0gcyA9PiBuZXcgU2V0KHMuc3BsaXQoIiAiKSk7CmNvbnN0IENMSUtFID0gewogIHJlOiAvKD88Yz5cL1wvW15cbl0qfFwvXCpbXHNcU10qP1wqXC8pfCg/PHM+Iig/OlxcLnxbXiJcXFxuXSkqInwnKD86XFwufFteJ1xcXG5dKSonfGAoPzpcXC58W15gXFxdKSpgKXwoPzxrPl5bIFx0XSojW2Etel0rKXwoPzxuPlxiKD86MHhbXGRhLWZdK3xcZCsoPzpcLlxkKyk/KVthLXpdKlxiKXwoPzx3PltBLVphLXpfXVx3KikvZ2ltLAogIHdvcmRzOiB3b3JkcygiYWJzdHJhY3QgYXNzZXJ0IGFzeW5jIGF1dG8gYXdhaXQgYm9vbCBib29sZWFuIGJyZWFrIGJ5dGUgY2FzZSBjYXRjaCBjaGFyIGNsYXNzIGNvbnN0IGNvbnN0ZXhwciBjb250aW51ZSBkZWZhdWx0IGRlbGV0ZSBkbyBkb3VibGUgZWxzZSBlbnVtIGV4cG9ydCBleHRlbmRzIGV4dGVybiBmYWxzZSBmaW5hbCBmaW5hbGx5IGZsb2F0IGZuIGZvciBmcm9tIGZ1bmMgZnVuY3Rpb24gZ290byBpZiBpbXBsIGltcGxlbWVudHMgaW1wb3J0IGluIGlubGluZSBpbnN0YW5jZW9mIGludCBpbnRlcmZhY2UgbGV0IGxvbmcgbWF0Y2ggbW9kIG11dCBuYW1lc3BhY2UgbmV3IG5pbCBudWxsIG51bGxwdHIgb2YgcGFja2FnZSBwcml2YXRlIHByb3RlY3RlZCBwdWIgcHVibGljIHJldHVybiBzaG9ydCBzaWduZWQgc2l6ZW9mIHN0YXRpYyBzdHJ1Y3Qgc3VwZXIgc3dpdGNoIHRlbXBsYXRlIHRoaXMgdGhyb3cgdGhyb3dzIHRydWUgdHJ5IHR5cGUgdHlwZWRlZiB0eXBlb2YgdW5kZWZpbmVkIHVuaW9uIHVuc2lnbmVkIHVzZSB1c2luZyB2YXIgdmlydHVhbCB2b2lkIHZvbGF0aWxlIHdoaWxlIHlpZWxkIikKfTsKY29uc3QgUFkgPSB7CiAgcmU6IC8oPzxjPiNbXlxuXSopfCg/PHM+IiIiW1xzXFNdKj8iIiJ8XCdcJ1wnW1xzXFNdKj9cJ1wnXCd8Iig/OlxcLnxbXiJcXFxuXSkqInwnKD86XFwufFteJ1xcXG5dKSonKXwoPzxuPlxiXGQrKD86XC5cZCspP1xiKXwoPzx3PltBLVphLXpfXVx3KikvZywKICB3b3Jkczogd29yZHMoImFuZCBhcyBhc3NlcnQgYXN5bmMgYXdhaXQgYnJlYWsgY2xhc3MgY29udGludWUgZGVmIGRlbCBlbGlmIGVsc2UgZXhjZXB0IEZhbHNlIGZpbmFsbHkgZm9yIGZyb20gZ2xvYmFsIGlmIGltcG9ydCBpbiBpcyBsYW1iZGEgTm9uZSBub25sb2NhbCBub3Qgb3IgcGFzcyByYWlzZSByZXR1cm4gc2VsZiBUcnVlIHRyeSB3aGlsZSB3aXRoIHlpZWxkIikKfTsKY29uc3QgU0ggPSB7CiAgcmU6IC8oPzxjPig/PCFcUykjW15cbl0qKXwoPzxzPiIoPzpcXC58W14iXFxdKSoifCdbXiddKicpfCg/PG4+XGJcZCtcYil8KD88dz5bQS1aYS16X11cdyopL2csCiAgd29yZHM6IHdvcmRzKCJjYXNlIGNkIGRvIGRvbmUgZWNobyBlbGlmIGVsc2UgZXNhYyBleGl0IGV4cG9ydCBmaSBmb3IgZnVuY3Rpb24gaWYgaW4gbG9jYWwgcmV0dXJuIHRoZW4gd2hpbGUiKQp9Owpjb25zdCBBU00gPSB7CiAgcmU6IC8oPzxjPjtbXlxuXSopfCg/PHM+IlteIlxuXSoifCdbXidcbl0qJyl8KD88bj5cYig/OjB4W1xkYS1mXSt8XGRbXGRhLWZdKmg/KVxiKXwoPzx3PltBLVphLXpfLl1cdyopL2dpLAogIGZvbGQ6IHRydWUsCiAgd29yZHM6IHdvcmRzKCJtb3YgbW92enggbW92c3ggcHVzaCBwb3AgYWRkIHN1YiBtdWwgaW11bCBkaXYgaWRpdiBpbmMgZGVjIGFuZCBvciB4b3Igbm90IG5lZyBzaGwgc2hyIHNhciBjbXAgdGVzdCBqbXAgamUgam5lIGp6IGpueiBqZyBqZ2UgamwgamxlIGphIGphZSBqYiBqYmUgY2FsbCByZXQgbGVhIG5vcCBpbnQgc3lzY2FsbCBsb29wIHNlY3Rpb24gZ2xvYmFsIGV4dGVybiBiaXRzIG9yZyBkYiBkdyBkZCBkcSByZXNiIHJlc3cgcmVzZCByZXNxIGVxdSByYXggcmJ4IHJjeCByZHggcnNpIHJkaSByYnAgcnNwIHI4IHI5IHIxMCByMTEgcjEyIHIxMyByMTQgcjE1IGVheCBlYnggZWN4IGVkeCBlc2kgZWRpIGVicCBlc3AgYXggYnggY3ggZHggYWwgYWggYmwgYmggY2wgY2ggZGwgZGgiKQp9Owpjb25zdCBDU1NMQU5HID0geyByZTogLyg/PGM+XC9cKltcc1xTXSo/XCpcLyl8KD88cz4iW14iXG5dKiJ8J1teJ1xuXSonKXwoPzxmPltcdy1dKyg/PVxzKjpbXnt9XG5dKls7fV0pKXwoPzxuPiNbXGRhLWZdezMsOH1cYnxcYlxkKyg/OlwuXGQrKT8oPzpweHxyZW18ZW18dm1heHx2aHx2d3xkdmh8bXN8c3xkZWd8ZnJ8JSk/KS9naSB9Owpjb25zdCBNQVJLVVAgPSB7IHJlOiAvKD88Yz48IS0tW1xzXFNdKj8tLT4pfCg/PGs+PFwvP1tBLVphLXohXVtcdzotXSp8XC8/Pil8KD88cz4oPzw9PSkoPzoiW14iXSoifCdbXiddKicpKXwoPzxmPig/PD1ccylbQS1aYS16XzpdW1x3Oi4tXSooPz09KSkvZyB9Owpjb25zdCBGQU1JTFkgPSB7IHB5OiBQWSwgc2g6IFNILCBhc206IEFTTSwgY3NzOiBDU1NMQU5HLCBqczogQ0xJS0UsIHRzOiBDTElLRSwgamF2YTogQ0xJS0UsIGM6IENMSUtFLCBjcHA6IENMSUtFLCBoOiBDTElLRSwgcnM6IENMSUtFLCBnbzogQ0xJS0UsIGpzb246IENMSUtFIH07CgpmdW5jdGlvbiB0aW50KHRleHQsIGxhbmcpIHsKICBsZXQgb3V0ID0gIiIsIGxhc3QgPSAwOwogIGZvciAoY29uc3QgbSBvZiB0ZXh0Lm1hdGNoQWxsKGxhbmcucmUpKSB7CiAgICBjb25zdCB0ID0gbVswXSwgZyA9IG0uZ3JvdXBzOwogICAgbGV0IHR5cGUgPSBbImMiLCAicyIsICJuIiwgImsiLCAiZiJdLmZpbmQoeCA9PiBnW3hdICE9PSB1bmRlZmluZWQpOwogICAgaWYgKCF0eXBlKSB0eXBlID0gbGFuZy53b3Jkcy5oYXMobGFuZy5mb2xkID8gdC50b0xvd2VyQ2FzZSgpIDogdCkgPyAiayIgOiB0ZXh0W20uaW5kZXggKyB0Lmxlbmd0aF0gPT09ICIoIiA/ICJmIiA6ICIiOwogICAgaWYgKCF0eXBlKSBjb250aW51ZTsKICAgIG91dCArPSBlc2ModGV4dC5zbGljZShsYXN0LCBtLmluZGV4KSkgKyBgPHNwYW4gY2xhc3M9InQtJHt0eXBlfSI+JHtlc2ModCl9PC9zcGFuPmA7CiAgICBsYXN0ID0gbS5pbmRleCArIHQubGVuZ3RoOwogIH0KICByZXR1cm4gb3V0ICsgZXNjKHRleHQuc2xpY2UobGFzdCkpOwp9CmZ1bmN0aW9uIGhpZ2hsaWdodChjb2RlLCBleHQpIHsKICBpZiAoY29kZS5sZW5ndGggPiAzMDAwMCkgcmV0dXJuIGVzYyhjb2RlKTsKICBpZiAoWyJodG1sIiwgImh0bSIsICJzdmciLCAieG1sIl0uaW5jbHVkZXMoZXh0KSkgewogICAgcmV0dXJuIGNvZGUuc3BsaXQoLyg8c2NyaXB0XGJbXj5dKj5bXHNcU10qPzxcL3NjcmlwdD58PHN0eWxlXGJbXj5dKj5bXHNcU10qPzxcL3N0eWxlPikvaSkubWFwKChwYXJ0LCBpKSA9PiB7CiAgICAgIGlmIChpICUgMiA9PT0gMCkgcmV0dXJuIHRpbnQocGFydCwgTUFSS1VQKTsKICAgICAgY29uc3Qgb3BlbiA9IHBhcnQuaW5kZXhPZigiPiIpICsgMSwgY2xvc2UgPSBwYXJ0Lmxhc3RJbmRleE9mKCI8LyIpOwogICAgICByZXR1cm4gdGludChwYXJ0LnNsaWNlKDAsIG9wZW4pLCBNQVJLVVApICsgdGludChwYXJ0LnNsaWNlKG9wZW4sIGNsb3NlKSwgL148c3R5bGUvaS50ZXN0KHBhcnQpID8gQ1NTTEFORyA6IENMSUtFKSArIHRpbnQocGFydC5zbGljZShjbG9zZSksIE1BUktVUCk7CiAgICB9KS5qb2luKCIiKTsKICB9CiAgcmV0dXJuIE9iamVjdC5oYXNPd24oRkFNSUxZLCBleHQpID8gdGludChjb2RlLCBGQU1JTFlbZXh0XSkgOiBlc2MoY29kZSk7Cn0KCmZ1bmN0aW9uIGlubGluZShzKSB7CiAgcmV0dXJuIGVzYyhzKS5zcGxpdCgvKGBbXmBdK2ApLykubWFwKHBhcnQgPT4KICAgIHBhcnQuc3RhcnRzV2l0aCgiYCIpICYmIHBhcnQuZW5kc1dpdGgoImAiKSAmJiBwYXJ0Lmxlbmd0aCA+IDIKICAgICAgPyBgPGNvZGU+JHtwYXJ0LnNsaWNlKDEsIC0xKX08L2NvZGU+YAogICAgICA6IHBhcnQKICAgICAgICAucmVwbGFjZSgvXFsoW15cXVxuXSspXF1cKChodHRwcz86XC9cL1teXHMpXSspXCkvZywgJzxhIGhyZWY9IiQyIiB0YXJnZXQ9Il9ibGFuayIgcmVsPSJub29wZW5lciBub3JlZmVycmVyIj4kMTwvYT4nKQogICAgICAgIC5yZXBsYWNlKC9cKlwqKFteKl0rKVwqXCovZywgIjxzdHJvbmc+JDE8L3N0cm9uZz4iKQogICAgICAgIC5yZXBsYWNlKC8oPzwhWypcd10pXCooPyFccykoW14qXG5dKz8pKD88IVxzKVwqKD8hWypcd10pL2csICI8ZW0+JDE8L2VtPiIpCiAgICAgICAgLnJlcGxhY2UoL35+KFteflxuXSspfn4vZywgIjxkZWw+JDE8L2RlbD4iKQogICkuam9pbigiIik7Cn0KY29uc3QgY2VsbHMgPSBsaW5lID0+IGxpbmUudHJpbSgpLnJlcGxhY2UoL15cfHxcfCQvZywgIiIpLnNwbGl0KCJ8IikubWFwKGMgPT4gaW5saW5lKGMudHJpbSgpKSk7CmZ1bmN0aW9uIHRleHRCbG9ja3MobGluZXMpIHsKICBsZXQgb3V0ID0gIiIsIHBhcmEgPSBbXSwgcXVvdGUgPSBbXSwgbGlzdCA9IG51bGw7CiAgY29uc3QgZmx1c2hQYXJhID0gKCkgPT4geyBpZiAocGFyYS5sZW5ndGgpIG91dCArPSBgPHA+JHtwYXJhLm1hcChpbmxpbmUpLmpvaW4oIlxuIil9PC9wPmA7IHBhcmEgPSBbXTsgfTsKICBjb25zdCBmbHVzaFF1b3RlID0gKCkgPT4geyBpZiAocXVvdGUubGVuZ3RoKSBvdXQgKz0gYDxibG9ja3F1b3RlPjxwPiR7cXVvdGUubWFwKGlubGluZSkuam9pbigiXG4iKX08L3A+PC9ibG9ja3F1b3RlPmA7IHF1b3RlID0gW107IH07CiAgY29uc3QgZmx1c2hMaXN0ID0gKCkgPT4geyBpZiAobGlzdCkgb3V0ICs9IGA8LyR7bGlzdH0+YDsgbGlzdCA9IG51bGw7IH07CiAgY29uc3QgZmx1c2hBbGwgPSAoKSA9PiB7IGZsdXNoUGFyYSgpOyBmbHVzaFF1b3RlKCk7IGZsdXNoTGlzdCgpOyB9OwogIGZvciAobGV0IGkgPSAwOyBpIDwgbGluZXMubGVuZ3RoOyBpKyspIHsKICAgIGNvbnN0IGxpbmUgPSBsaW5lc1tpXTsKICAgIGNvbnN0IGhlYWQgPSBsaW5lLm1hdGNoKC9eKCN7MSw0fSlccysoLiopLyk7CiAgICBjb25zdCBpdGVtID0gbGluZS5tYXRjaCgvXlxzKig/OihbLSorXSl8KFxkKylbLildKVxzKyguKikvKTsKICAgIGNvbnN0IGJxID0gbGluZS5tYXRjaCgvXlxzezAsM30+XHM/KC4qKS8pOwogICAgaWYgKGxpbmUuaW5jbHVkZXMoInwiKSAmJiAvXlxzKlx8P1xzKjo/LXsyLH06P1xzKihcfFxzKjo/LXsyLH06P1xzKikqXHw/XHMqJC8udGVzdChsaW5lc1tpICsgMV0gfHwgIiIpICYmIGxpbmVzW2kgKyAxXS5pbmNsdWRlcygifCIpKSB7CiAgICAgIGZsdXNoQWxsKCk7CiAgICAgIGNvbnN0IHJvdyA9ICh0YWcsIGwpID0+IGA8dHI+JHtjZWxscyhsKS5tYXAoYyA9PiBgPCR7dGFnfT4ke2N9PC8ke3RhZ30+YCkuam9pbigiIil9PC90cj5gOwogICAgICBvdXQgKz0gYDxkaXYgY2xhc3M9InRhYmxlIj48dGFibGU+PHRoZWFkPiR7cm93KCJ0aCIsIGxpbmUpfTwvdGhlYWQ+PHRib2R5PmA7CiAgICAgIGZvciAoaSArPSAyOyBpIDwgbGluZXMubGVuZ3RoICYmIGxpbmVzW2ldLmluY2x1ZGVzKCJ8Iik7IGkrKykgb3V0ICs9IHJvdygidGQiLCBsaW5lc1tpXSk7CiAgICAgIGktLTsKICAgICAgb3V0ICs9IGA8L3Rib2R5PjwvdGFibGU+PC9kaXY+YDsKICAgIH0gZWxzZSBpZiAoL15ccyooWy0qX10pKFxzKlwxKXsyLH1ccyokLy50ZXN0KGxpbmUpKSB7CiAgICAgIGZsdXNoQWxsKCk7CiAgICAgIG91dCArPSAiPGhyPiI7CiAgICB9IGVsc2UgaWYgKGhlYWQpIHsKICAgICAgZmx1c2hBbGwoKTsKICAgICAgY29uc3QgbiA9IE1hdGgubWluKGhlYWRbMV0ubGVuZ3RoICsgMSwgNCk7CiAgICAgIG91dCArPSBgPGgke259PiR7aW5saW5lKGhlYWRbMl0pfTwvaCR7bn0+YDsKICAgIH0gZWxzZSBpZiAoYnEpIHsKICAgICAgZmx1c2hQYXJhKCk7IGZsdXNoTGlzdCgpOwogICAgICBxdW90ZS5wdXNoKGJxWzFdKTsKICAgIH0gZWxzZSBpZiAoaXRlbSkgewogICAgICBmbHVzaFBhcmEoKTsgZmx1c2hRdW90ZSgpOwogICAgICBjb25zdCB0YWcgPSBpdGVtWzFdID8gInVsIiA6ICJvbCI7CiAgICAgIGlmIChsaXN0ICE9PSB0YWcpIHsgZmx1c2hMaXN0KCk7IG91dCArPSB0YWcgPT09ICJvbCIgPyBgPG9sIHN0YXJ0PSIke2l0ZW1bMl19Ij5gIDogIjx1bD4iOyBsaXN0ID0gdGFnOyB9CiAgICAgIG91dCArPSBgPGxpPiR7aW5saW5lKGl0ZW1bM10pfTwvbGk+YDsKICAgIH0gZWxzZSBpZiAoIWxpbmUudHJpbSgpKSB7CiAgICAgIGZsdXNoQWxsKCk7CiAgICB9IGVsc2UgewogICAgICBmbHVzaExpc3QoKTsgZmx1c2hRdW90ZSgpOyBwYXJhLnB1c2gobGluZSk7CiAgICB9CiAgfQogIGZsdXNoQWxsKCk7CiAgcmV0dXJuIG91dDsKfQoKY29uc3QgRVhUID0geyBweXRob246ICJweSIsIHB5OiAicHkiLCBqYXZhc2NyaXB0OiAianMiLCBqczogImpzIiwgdHlwZXNjcmlwdDogInRzIiwgaHRtbDogImh0bWwiLCBjc3M6ICJjc3MiLCBqYXZhOiAiamF2YSIsCiAgYzogImMiLCBjcHA6ICJjcHAiLCAiYysrIjogImNwcCIsIGFzbTogImFzbSIsIG5hc206ICJhc20iLCBhc3NlbWJseTogImFzbSIsIGJhc2g6ICJzaCIsIHNoOiAic2giLCBzaGVsbDogInNoIiwKICBqc29uOiAianNvbiIsIGNzdjogImNzdiIsIHN2ZzogInN2ZyIsIG1hcmtkb3duOiAibWQiLCBtZDogIm1kIiwgcnVzdDogInJzIiwgZ286ICJnbyIsIGx1YTogImx1YSIsIHNxbDogInNxbCIsIHlhbWw6ICJ5bWwiIH07CmNvbnN0IFJVTktJTkQgPSB7IHB5OiAicHkiLCBweXRob246ICJweSIsIHB5dGhvbjM6ICJweSIsIGpzOiAianMiLCBtanM6ICJqcyIsIGphdmFzY3JpcHQ6ICJqcyIsIG5vZGU6ICJqcyIsIHNoOiAic2giLCBiYXNoOiAic2giLCBzaGVsbDogInNoIiwgenNoOiAic2giLCBjOiAiYyIsIGNwcDogImNwcCIsICJjKysiOiAiY3BwIiwgY2M6ICJjcHAiIH07CmNvbnN0IHNhZmVOYW1lID0gbiA9PiBuLnNwbGl0KC9bXFwvXS8pLnBvcCgpLnJlcGxhY2UoL1teXHB7TH1ccHtNfVxwe059Ll8gLV0vZ3UsICJfIik7CmNvbnN0IEJBREdFID0geyBweTogIiM3ZmM4ZmYiLCBqczogIiNmZmQ5NmEiLCB0czogIiM4Y2JjZmYiLCBodG1sOiAiI2ZmOWY3ZCIsIGNzczogIiM3ZmUzZDIiLCBqYXZhOiAiI2ZmYjU2ZSIsIGM6ICIjYTliYmZmIiwgY3BwOiAiI2E5YmJmZiIsIGFzbTogIiNmZjkzYmIiLCBzaDogIiNhM2U4OTAiLCBtZDogIiNkNmM4ZmYiLCBqc29uOiAiI2ZmZTA4YSIsIGNzdjogIiNhOGYwYzAiIH07CgpmdW5jdGlvbiBjb2RlSW5mbyhpbmZvKSB7CiAgY29uc3QgdG9rZW5zID0gaW5mby5zcGxpdCgvW1xzOl0rLykubWFwKHQgPT4gdC5yZXBsYWNlKC9eKGZpbGUobmFtZSk/fHRpdGxlKT0vaSwgIiIpLnJlcGxhY2UoL15bIiddfFsiJ10kL2csICIiKSkuZmlsdGVyKEJvb2xlYW4pOwogIGNvbnN0IGZpbGUgPSB0b2tlbnMuZmluZCh0ID0+IC9bXi5dXC5bQS1aYS16MC05XXsxLDh9JC8udGVzdCh0KSk7CiAgY29uc3QgbGFuZyA9ICh0b2tlbnNbMF0gJiYgdG9rZW5zWzBdICE9PSBmaWxlID8gdG9rZW5zWzBdIDogZmlsZT8uc3BsaXQoIi4iKS5wb3AoKSB8fCAiIikudG9Mb3dlckNhc2UoKTsKICBjb25zdCBuYW1lID0gc2FmZU5hbWUoZmlsZSB8fCBgY29kZS4ke09iamVjdC5oYXNPd24oRVhULCBsYW5nKSA/IEVYVFtsYW5nXSA6ICJ0eHQifWApOwogIGNvbnN0IGV4dCA9IG5hbWUuc3BsaXQoIi4iKS5wb3AoKS50b0xvd2VyQ2FzZSgpOwogIGNvbnN0IHJ1biA9IChPYmplY3QuaGFzT3duKFJVTktJTkQsIGV4dCkgJiYgUlVOS0lORFtleHRdKSB8fCAoT2JqZWN0Lmhhc093bihSVU5LSU5ELCBsYW5nKSAmJiBSVU5LSU5EW2xhbmddKSB8fCAiIjsKICByZXR1cm4geyBmaWxlLCBsYW5nLCBuYW1lLCBleHQsIHJ1biB9Owp9CmNvbnN0IGJhckJ1dHRvbiA9IChhY3QsIG5hbWUsIGxhYmVsLCBjbHMgPSAiIikgPT4gYDxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLWFjdD0iJHthY3R9IiR7Y2xzID8gYCBjbGFzcz0iJHtjbHN9ImAgOiAiIn0gYXJpYS1sYWJlbD0iJHtsYWJlbH0iIHRpdGxlPSIke2xhYmVsfSI+JHtpY29uKG5hbWUpfTxzcGFuPiR7bGFiZWx9PC9zcGFuPjwvYnV0dG9uPmA7CmZ1bmN0aW9uIGNvZGVCb3goaW5mbywgY29kZSwgY2xvc2VkKSB7CiAgY29uc3QgeyBmaWxlLCBsYW5nLCBuYW1lLCBleHQsIHJ1biB9ID0gY29kZUluZm8oaW5mbyk7CiAgY29uc3Qgdmlld2FibGUgPSBjbG9zZWQgJiYgKC9cLihodG1sP3xzdmcpJC9pLnRlc3QobmFtZSkgfHwgL15ccyooPCFkb2N0eXBlIGh0bWx8PGh0bWx8PHN2ZykvaS50ZXN0KGNvZGUpKTsKICBjb25zdCBidXR0b25zID0gY2xvc2VkCiAgICA/IChydW4gPyBiYXJCdXR0b24oInJ1biIsICJwbGF5IiwgIuC4o+C4seC4mSIsICJydW4iKSA6ICIiKSArICh2aWV3YWJsZSA/IGJhckJ1dHRvbigicHJldmlldyIsICJleWUiLCAi4LmB4Liq4LiU4LiH4Lic4LilIikgOiAiIikgKyBiYXJCdXR0b24oInRvd3MiLCAiZm9sZGVyIiwgIuC5gOC4geC5h+C4muC5gOC4guC5ieC4siB3b3Jrc3BhY2UiKSArIGJhckJ1dHRvbigiZG93bmxvYWQiLCAiZG93biIsICLguJTguLLguKfguJnguYzguYLguKvguKXguJQiKSArIGJhckJ1dHRvbigiY29weWNvZGUiLCAiY29weSIsICLguITguLHguJTguKXguK3guIEiKQogICAgOiAiIjsKICByZXR1cm4gYDxkaXYgY2xhc3M9ImNvZGUiIGRhdGEtbmFtZT0iJHtlc2MobmFtZSl9IiBkYXRhLXJ1bj0iJHtydW59Ij48ZGl2IGNsYXNzPSJiYXIiPjxiIGNsYXNzPSJiYWRnZSIgc3R5bGU9Ii0tYjoke09iamVjdC5oYXNPd24oQkFER0UsIGV4dCkgPyBCQURHRVtleHRdIDogIiNjNWJhZmYifSI+JHtlc2MoZXh0LnNsaWNlKDAsIDQpLnRvVXBwZXJDYXNlKCkpfTwvYj48c3BhbiBjbGFzcz0ibmFtZSI+JHtlc2MoZmlsZSA/IG5hbWUgOiBsYW5nIHx8ICJjb2RlIil9PC9zcGFuPiR7YnV0dG9uc308L2Rpdj48cHJlPjxjb2RlPiR7Y2xvc2VkID8gaGlnaGxpZ2h0KGNvZGUsIGV4dCkgOiBlc2MoY29kZSl9PC9jb2RlPjwvcHJlPjwvZGl2PmA7Cn0KZnVuY3Rpb24gcGFyc2VCbG9ja3Moc3JjKSB7CiAgY29uc3QgbGluZXMgPSBzcmMuc3BsaXQoIlxuIiksIG91dCA9IFtdOwogIGxldCB0ZXh0ID0gW107CiAgZm9yIChsZXQgaSA9IDA7IGkgPCBsaW5lcy5sZW5ndGg7IGkrKykgewogICAgY29uc3Qgb3BlbiA9IGxpbmVzW2ldLm1hdGNoKC9eWyBcdF0qKGB7Myx9fH57Myx9KShbXmBdKikkLyk7CiAgICBpZiAoIW9wZW4pIHsgdGV4dC5wdXNoKGxpbmVzW2ldKTsgY29udGludWU7IH0KICAgIGlmICh0ZXh0Lmxlbmd0aCkgb3V0LnB1c2goeyBsaW5lczogdGV4dCB9KTsKICAgIHRleHQgPSBbXTsKICAgIGNvbnN0IGNsb3NlID0gbmV3IFJlZ0V4cChgXlsgXFx0XSoke29wZW5bMV1bMF19eyR7b3BlblsxXS5sZW5ndGh9LH1bIFxcdF0qJGApOwogICAgY29uc3QgYm9keSA9IFtdOwogICAgZm9yIChpKys7IGkgPCBsaW5lcy5sZW5ndGggJiYgIWNsb3NlLnRlc3QobGluZXNbaV0pOyBpKyspIGJvZHkucHVzaChsaW5lc1tpXSk7CiAgICBvdXQucHVzaCh7IGluZm86IG9wZW5bMl0udHJpbSgpLCBjb2RlOiBib2R5LmpvaW4oIlxuIiksIGNsb3NlZDogaSA8IGxpbmVzLmxlbmd0aCB9KTsKICB9CiAgaWYgKHRleHQubGVuZ3RoKSBvdXQucHVzaCh7IGxpbmVzOiB0ZXh0IH0pOwogIHJldHVybiBvdXQ7Cn0KZnVuY3Rpb24gbWFya2Rvd24oc3JjKSB7CiAgcmV0dXJuIHBhcnNlQmxvY2tzKHNyYykubWFwKGIgPT4gYi5pbmZvID09PSB1bmRlZmluZWQgPyB0ZXh0QmxvY2tzKGIubGluZXMpIDogY29kZUJveChiLmluZm8sIGIuY29kZSwgYi5jbG9zZWQpKS5qb2luKCIiKTsKfQpmdW5jdGlvbiBuYW1lZEZpbGVzKHNyYykgewogIGNvbnN0IHNlZW4gPSBuZXcgTWFwKCksIG91dCA9IFtdOwogIGZvciAoY29uc3QgYiBvZiBwYXJzZUJsb2NrcyhzcmMpKSB7CiAgICBpZiAoYi5pbmZvID09PSB1bmRlZmluZWQgfHwgIWIuY2xvc2VkKSBjb250aW51ZTsKICAgIGNvbnN0IHsgZmlsZSwgbmFtZSB9ID0gY29kZUluZm8oYi5pbmZvKTsKICAgIGlmICghZmlsZSkgY29udGludWU7CiAgICBjb25zdCBuID0gc2Vlbi5nZXQobmFtZSkgfHwgMDsKICAgIHNlZW4uc2V0KG5hbWUsIG4gKyAxKTsKICAgIG91dC5wdXNoKHsgbmFtZTogbiA/IG5hbWUucmVwbGFjZSgvKFwuW14uXSopPyQvLCBgLSR7biArIDF9JDFgKSA6IG5hbWUsIGNvZGU6IGIuY29kZSB9KTsKICB9CiAgcmV0dXJuIG91dDsKfQpjb25zdCBGSUxFX0hJTlQgPSAi4LmA4Lih4Li34LmI4Lit4Liq4LmI4LiH4LmC4LiE4LmJ4LiU4Lir4Lij4Li34Lit4LmA4LiZ4Li34LmJ4Lit4Lir4Liy4LiX4Li14LmI4LmA4Lib4LmH4LiZ4LmE4Lif4Lil4LmMIOC5g+C4q+C5ieC5g+C4quC5iOC5g+C4meC4muC4peC5h+C4reC4geC5guC4hOC5ieC4lOC5geC4peC4sOC4o+C4sOC4muC4uOC4oOC4suC4qeC4suC4geC4seC4muC4iuC4t+C5iOC4reC5hOC4n+C4peC5jOC4l+C4teC5iOC4muC4o+C4o+C4l+C4seC4lOC5gOC4m+C4tOC4lCDguYDguIrguYjguJkgYGBgcHl0aG9uIG1haW4ucHkiOwpjb25zdCBNT0RFUyA9IFsKICB7IGlkOiAiY2hhdCIsIG5hbWU6ICLguITguLjguKLguYDguKXguYjguJkiLCBpY29uOiAiY2hhdCIsIHRlbXA6IDAuOCwgcGg6ICLguJ7guLTguKHguJ7guYzguILguYnguK3guITguKfguLLguKEiLAogICAgc3lzdGVtOiAi4LiE4Li44LiT4LmA4Lib4LmH4LiZ4Lic4Li54LmJ4LiK4LmI4Lin4Lii4LiX4Li14LmI4LiE4Li44Lii4LmA4Lib4LmH4LiZ4LiB4Lix4LiZ4LmA4Lit4LiHIOC4leC4reC4muC5gOC4m+C5h+C4meC4oOC4suC4qeC4suC5hOC4l+C4oiDguKrguLHguYnguJkg4LiB4Lij4Liw4LiK4Lix4LiaIOC4leC4o+C4h+C4m+C4o+C4sOC5gOC4lOC5h+C4mSIgfSwKICB7IGlkOiAidHJhbnNsYXRlIiwgbmFtZTogIuC5geC4m+C4pSIsIGljb246ICJ0cmFuc2xhdGUiLCB0ZW1wOiAwLjIsIHBoOiAi4Lin4Liy4LiH4LiC4LmJ4Lit4LiE4Lin4Liy4Lih4LiX4Li14LmI4LiV4LmJ4Lit4LiH4LiB4Liy4Lij4LmB4Lib4LilIiwKICAgIHN5c3RlbTogIuC4l+C4s+C4q+C4meC5ieC4suC4l+C4teC5iOC5geC4m+C4peC4oOC4suC4qeC4siDguILguYnguK3guITguKfguLLguKHguYTguJfguKLguYHguJvguKXguYDguJvguYfguJnguK3guLHguIfguIHguKTguKkg4LiC4LmJ4Lit4LiE4Lin4Liy4Lih4Lig4Liy4Lip4Liy4Lit4Li34LmI4LiZ4LmB4Lib4Lil4LmA4Lib4LmH4LiZ4LmE4LiX4LiiIOC4leC4reC4muC5gOC4ieC4nuC4suC4sOC4hOC4s+C5geC4m+C4pSDguYTguKHguYjguJXguYnguK3guIfguK3guJjguLTguJrguLLguKLguYDguJ7guLTguYjguKEiIH0sCiAgeyBpZDogInN1bW1hcnkiLCBuYW1lOiAi4Liq4Lij4Li44LibIiwgaWNvbjogImxpc3QiLCB0ZW1wOiAwLjMsIHBoOiAi4Lin4Liy4LiH4LiC4LmJ4Lit4LiE4Lin4Liy4Lih4Lir4Lij4Li34Lit4LmB4LiZ4Lia4LmE4Lif4Lil4LmM4LiX4Li14LmI4LiI4Liw4Liq4Lij4Li44LibIiwKICAgIHN5c3RlbTogIuC4quC4o+C4uOC4m+C4guC5ieC4reC4hOC4p+C4suC4oeC4q+C4o+C4t+C4reC5hOC4n+C4peC5jOC4l+C4teC5iOC5hOC4lOC5ieC4o+C4seC4muC5gOC4m+C5h+C4meC4oOC4suC4qeC4suC5hOC4l+C4oiDguYHguJrguYjguIfguYDguJvguYfguJnguKvguLHguKfguILguYnguK3guKrguLHguYnguJnguYYg4LmE4Lih4LmI4LmA4LiB4Li04LiZIDUg4LiC4LmJ4LitIOC5g+C4iuC5ieC4oOC4suC4qeC4suC4h+C5iOC4suC4oiIgfSwKICB7IGlkOiAiY29kZSIsIG5hbWU6ICLguYLguITguYnguJQiLCBpY29uOiAiY29kZSIsIHRlbXA6IDAuMiwgcHJlZmVyOiAiY29kZSIsIGZpbGVzOiB0cnVlLCBwaDogIuC4muC4reC4geC4p+C5iOC4suC4reC4ouC4suC4geC5g+C4q+C5ieC5gOC4guC4teC4ouC4meC4reC4sOC5hOC4oyDguKvguKPguLfguK3guYHguJnguJrguYLguITguYnguJTguJfguLXguYjguIjguLDguYPguKvguYnguYHguIHguYkiLAogICAgc3lzdGVtOiAi4LiE4Li44LiT4LmA4Lib4LmH4LiZ4LmC4Lib4Lij4LmB4LiB4Lij4Lih4LmA4Lih4Lit4Lij4LmMIOC4leC4reC4muC4quC4seC5ieC4mSDguYPguKrguYjguYLguITguYnguJTguYPguJnguJrguKXguYfguK3guIHguYDguKrguKHguK0g4Lit4LiY4Li04Lia4Liy4Lii4LmA4Lib4LmH4LiZ4Lig4Liy4Lip4Liy4LmE4LiX4Lii4LmA4LiJ4Lie4Liy4Liw4LiX4Li14LmI4LiI4Liz4LmA4Lib4LmH4LiZIiB9LAogIHsgaWQ6ICJlYXN5IiwgbmFtZTogIuC4reC4mOC4tOC4muC4suC4ouC4h+C5iOC4suC4ouC5hiIsIGljb246ICJib29rIiwgdGVtcDogMC42LCBwaDogIuC4reC4ouC4suC4geC5g+C4q+C5ieC4reC4mOC4tOC4muC4suC4ouC5gOC4o+C4t+C5iOC4reC4h+C4reC4sOC5hOC4oyIsCiAgICBzeXN0ZW06ICLguK3guJjguLTguJrguLLguKLguYPguKvguYnguYDguILguYnguLLguYPguIjguIfguYjguLLguKLguYDguKvguKHguLfguK3guJnguJ7guLnguJTguIHguLHguJrguYDguJTguYfguIHguKHguLHguJjguKLguKHguJXguYnguJkg4LmD4LiK4LmJ4LiV4Lix4Lin4Lit4Lii4LmI4Liy4LiH4LmD4LiB4Lil4LmJ4LiV4Lix4LinIOC4quC4seC5ieC4mSDguYTguKHguYjguYPguIrguYnguKjguLHguJ7guJfguYzguKLguLLguIEiIH0KXTsKY29uc3QgbW9kZU9mID0gaWQgPT4gTU9ERVMuZmluZChtID0+IG0uaWQgPT09IGlkKSB8fCBNT0RFU1swXTsKY29uc3QgU1RBUlRFUlMgPSB7CiAgY2hhdDogWwogICAgeyBpY29uOiAiY2hhdCIsIGNvbG9yOiAidmFyKC0tdmlvbGV0KSIsIHRpdGxlOiAi4LiE4Li44Lii4LiX4Lix4LmI4Lin4LmE4LibIiwgbm90ZTogIuC5geC4meC4sOC4meC4s+C4l+C4teC5iOC5gOC4l+C4teC5iOC4ouC4p+C4quC4uOC4lOC4quC4seC4m+C4lOC4suC4q+C5jOC4meC4teC5iSIsIHByb21wdDogIuC5geC4meC4sOC4meC4s+C5hOC4reC5gOC4lOC4teC4ouC5hOC4m+C5gOC4l+C4teC5iOC4ouC4p+C4quC4uOC4lOC4quC4seC4m+C4lOC4suC4q+C5jOC4meC4teC5ieC4q+C4meC5iOC4reC4oiIgfSwKICAgIHsgaWNvbjogImJvb2siLCBjb2xvcjogInZhcigtLXBlYWNoKSIsIHRpdGxlOiAi4LiW4Liy4Lih4LiE4Lin4Liy4Lih4Lij4Li54LmJIiwgbm90ZTogIuC4l+C4s+C5hOC4oeC4l+C5ieC4reC4h+C4n+C5ieC4suC4luC4tuC4h+C4quC4teC4n+C5ieC4siIsIHByb21wdDogIuC4l+C4s+C5hOC4oeC4l+C5ieC4reC4h+C4n+C5ieC4suC4luC4tuC4h+C5gOC4m+C5h+C4meC4quC4teC4n+C5ieC4siIgfSwKICAgIHsgaWNvbjogImxpc3QiLCBjb2xvcjogInZhcigtLW1pbnQpIiwgdGl0bGU6ICLguIrguYjguKfguKLguKfguLLguIfguYHguJzguJkiLCBub3RlOiAi4LiV4Liy4Lij4Liy4LiH4Lit4LmI4Liy4LiZ4Lir4LiZ4Lix4LiH4Liq4Li34LitIDEg4Liq4Lix4Lib4LiU4Liy4Lir4LmMIiwgcHJvbXB0OiAi4LiK4LmI4Lin4Lii4Lin4Liy4LiH4LiV4Liy4Lij4Liy4LiH4Lit4LmI4Liy4LiZ4Lir4LiZ4Lix4LiH4Liq4Li34LitIDEg4Liq4Lix4Lib4LiU4Liy4Lir4LmMIiB9LAogICAgeyBpY29uOiAic2VhcmNoIiwgY29sb3I6ICJ2YXIoLS1waW5rKSIsIHRpdGxlOiAi4LiK4LmI4Lin4Lii4LiE4Li04LiU4LiK4Li34LmI4LitIiwgbm90ZTogIuC4iuC4t+C5iOC4reC4o+C5ieC4suC4meC4geC4suC5geC4n+C4meC5iOC4suC4o+C4seC4geC5hiIsIHByb21wdDogIuC4iuC5iOC4p+C4ouC4hOC4tOC4lOC4iuC4t+C5iOC4reC4o+C5ieC4suC4meC4geC4suC5geC4n+C4meC5iOC4suC4o+C4seC4geC5hiAxMCDguIrguLfguYjguK0iIH0KICBdLAogIHRyYW5zbGF0ZTogWwogICAgeyBpY29uOiAidHJhbnNsYXRlIiwgY29sb3I6ICJ2YXIoLS12aW9sZXQpIiwgdGl0bGU6ICLguYTguJfguKIg4oaSIOC4reC4seC4h+C4geC4pOC4qSIsIG5vdGU6ICLguILguK3guJrguITguLjguJPguJfguLXguYjguIrguYjguKfguKLguYDguKvguKXguLfguK3guYDguKHguLfguYjguK3guKfguLLguJnguJnguLAiLCBwcm9tcHQ6ICLguILguK3guJrguITguLjguJPguJfguLXguYjguIrguYjguKfguKLguYDguKvguKXguLfguK3guYDguKHguLfguYjguK3guKfguLLguJnguJnguLDguITguKPguLHguJoiIH0sCiAgICB7IGljb246ICJ0cmFuc2xhdGUiLCBjb2xvcjogInZhcigtLW1pbnQpIiwgdGl0bGU6ICLguK3guLHguIfguIHguKTguKkg4oaSIOC5hOC4l+C4oiIsIG5vdGU6ICJTZWUgeW91IGF0IHRoZSBtZWV0aW5nIHRvbW9ycm93IiwgcHJvbXB0OiAiU2VlIHlvdSBhdCB0aGUgbWVldGluZyB0b21vcnJvdy4iIH0KICBdLAogIHN1bW1hcnk6IFsKICAgIHsgaWNvbjogImZpbGUiLCBjb2xvcjogInZhcigtLXZpb2xldCkiLCB0aXRsZTogIuC4quC4o+C4uOC4m+C5hOC4n+C4peC5jCIsIG5vdGU6ICLguYHguJnguJrguYTguJ/guKXguYzguILguYnguK3guITguKfguLLguKHguYHguKXguYnguKfguKrguKPguLjguJvguYPguKvguYkiLCBhY3Q6ICJhdHRhY2giIH0sCiAgICB7IGljb246ICJsaXN0IiwgY29sb3I6ICJ2YXIoLS1taW50KSIsIHRpdGxlOiAi4Liq4Lij4Li44Lib4LiC4LmJ4Lit4LiE4Lin4Liy4LihIiwgbm90ZTogIuC4p+C4suC4h+C4guC5ieC4reC4hOC4p+C4suC4oeC4ouC4suC4p+C5hiDguYHguKXguYnguKfguIHguJTguKrguYjguIciLCBhY3Q6ICJmb2N1cyIgfQogIF0sCiAgY29kZTogWwogICAgeyBpY29uOiAiY29kZSIsIGNvbG9yOiAidmFyKC0tdmlvbGV0KSIsIHRpdGxlOiAi4LmA4LiC4Li14Lii4LiZ4LmC4LiE4LmJ4LiUIiwgbm90ZTogIuC4reC5iOC4suC4meC5hOC4n+C4peC5jCBDU1Yg4LiU4LmJ4Lin4LiiIFB5dGhvbiDguYHguKXguYnguKfguKrguKPguLjguJvguJzguKUiLCBwcm9tcHQ6ICLguYDguILguLXguKLguJnguYLguITguYnguJQgUHl0aG9uIOC4reC5iOC4suC4meC5hOC4n+C4peC5jCBkYXRhLmNzdiDguYHguKXguYnguKfguKrguKPguLjguJvguJzguKXguIjguLPguJnguKfguJnguYHguJbguKfguYHguKXguLDguITguYjguLLguYDguInguKXguLXguYjguKLguILguK3guIfguYHguJXguYjguKXguLDguITguK3guKXguLHguKHguJnguYwg4LiV4Lix4LmJ4LiH4LiK4Li34LmI4Lit4LmE4Lif4Lil4LmMIG1haW4ucHkiIH0sCiAgICB7IGljb246ICJ3aW5kb3ciLCBjb2xvcjogInZhcigtLW1pbnQpIiwgdGl0bGU6ICLguJfguLPguKvguJnguYnguLLguYDguKfguYfguJoiLCBub3RlOiAi4LiZ4Liy4Lis4Li04LiB4Liy4LiI4Lix4Lia4LmA4Lin4Lil4Liy4LmA4Lib4LmH4LiZ4LmE4Lif4Lil4LmMIEhUTUwiLCBwcm9tcHQ6ICLguJfguLPguKvguJnguYnguLLguYDguKfguYfguJrguJnguLLguKzguLTguIHguLLguIjguLHguJrguYDguKfguKXguLLguYDguJvguYfguJnguYTguJ/guKXguYwgSFRNTCDguIrguLfguYjguK0gdGltZXIuaHRtbCIgfSwKICAgIHsgaWNvbjogInRlcm1pbmFsIiwgY29sb3I6ICJ2YXIoLS1wZWFjaCkiLCB0aXRsZTogIuC4quC4hOC4o+C4tOC4m+C4leC5jCBCYXNoIiwgbm90ZTogIuC4meC4seC4muC5hOC4n+C4peC5jOC5g+C4meC5guC4n+C4peC5gOC4lOC4reC4o+C5jOC5geC4ouC4geC4leC4suC4oeC4meC4suC4oeC4quC4geC4uOC4pSIsIHByb21wdDogIuC5gOC4guC4teC4ouC4meC4quC4hOC4o+C4tOC4m+C4leC5jCBiYXNoIOC4meC4seC4muC5hOC4n+C4peC5jOC5g+C4meC5guC4n+C4peC5gOC4lOC4reC4o+C5jOC4m+C4seC4iOC4iOC4uOC4muC4seC4meC5geC4ouC4geC4leC4suC4oeC4meC4suC4oeC4quC4geC4uOC4pSDguJXguLHguYnguIfguIrguLfguYjguK3guYTguJ/guKXguYwgY291bnQuc2giIH0sCiAgICB7IGljb246ICJzZWFyY2giLCBjb2xvcjogInZhcigtLXBpbmspIiwgdGl0bGU6ICLguKvguLLguIjguLjguJTguJzguLTguJQiLCBub3RlOiAi4LmB4LiZ4Lia4LmE4Lif4Lil4LmM4LmC4LiE4LmJ4LiU4LmD4Lir4LmJ4LiK4LmI4Lin4Lii4LiV4Lij4Lin4LiIIiwgYWN0OiAiZGVidWciIH0KICBdLAogIGVhc3k6IFsKICAgIHsgaWNvbjogImJvb2siLCBjb2xvcjogInZhcigtLXZpb2xldCkiLCB0aXRsZTogIuC4oOC4suC4qeC4siBDIiwgbm90ZTogInBvaW50ZXIg4LiE4Li34Lit4Lit4Liw4LmE4LijIiwgcHJvbXB0OiAi4Lit4LiY4Li04Lia4Liy4Lii4Lin4LmI4LiyIHBvaW50ZXIg4LmD4LiZ4Lig4Liy4Lip4LiyIEMg4LiE4Li34Lit4Lit4Liw4LmE4LijIiB9LAogICAgeyBpY29uOiAic3BhcmsiLCBjb2xvcjogInZhcigtLW1pbnQpIiwgdGl0bGU6ICLguKfguLTguJfguKLguLLguKjguLLguKrguJXguKPguYwiLCBub3RlOiAi4Lid4LiZ4LiV4LiB4LmE4LiU4LmJ4Lii4Lix4LiH4LmE4LiHIiwgcHJvbXB0OiAi4Lid4LiZ4LiV4LiB4LmE4LiU4LmJ4Lii4Lix4LiH4LmE4LiHIiB9CiAgXQp9OwoKY29uc3QgbWlncmF0ZSA9IGMgPT4gewogIGMuY3JlYXRlZCB8fD0gcGFyc2VJbnQoU3RyaW5nKGMuaWQpLnNsaWNlKDAsIC00KSwgMzYpIHx8IERhdGUubm93KCk7CiAgYy51cGRhdGVkIHx8PSBjLmNyZWF0ZWQ7CiAgYy5tb2RlIHx8PSAiY2hhdCI7CiAgYy5tZXNzYWdlcyB8fD0gW107CiAgcmV0dXJuIGM7Cn07CmxldCBjaGF0cyA9IGxvYWQoImxhcy5jaGF0cyIsIFtdKS5tYXAobWlncmF0ZSkuc29ydCgoYSwgYikgPT4gYi51cGRhdGVkIC0gYS51cGRhdGVkKTsKbGV0IGxhc3RNb2RlID0gbG9hZCgibGFzLm1vZGUiLCAiY2hhdCIpOwpmdW5jdGlvbiBuZXdDaGF0T2JqZWN0KCkgewogIGNvbnN0IHQgPSBEYXRlLm5vdygpOwogIHJldHVybiB7IGlkOiB0LnRvU3RyaW5nKDM2KSArIE1hdGgucmFuZG9tKCkudG9TdHJpbmcoMzYpLnNsaWNlKDIsIDYpLCB0aXRsZTogIuC5geC4iuC4leC5g+C4q+C4oeC5iCIsIGNyZWF0ZWQ6IHQsIHVwZGF0ZWQ6IHQsIG1vZGU6IGxhc3RNb2RlLCBtZXNzYWdlczogW10gfTsKfQpsZXQgY3VycmVudCA9IGNoYXRzWzBdIHx8IG5ld0NoYXRPYmplY3QoKTsKbGV0IGNvbnRyb2xsZXIgPSBudWxsOwpsZXQgcGVuZGluZyA9IFtdLCByZWFkaW5nID0gMDsKbGV0IHZpZXcgPSB7IG1vZGVsczogW10gfTsKbGV0IHN0aWNrID0gdHJ1ZTsKY29uc3Qgc2FtcGxlcyA9IFtdOwpjb25zdCBzcGVlZExvZyA9IGxvYWQoImxhcy5zcGVlZCIsIHt9KTsKCmZ1bmN0aW9uIHBlcnNpc3QoKSB7CiAgY29uc3Qgc2xpbSA9IGNoYXRzLnNsaWNlKDAsIDgwKS5tYXAoYyA9PiAoeyAuLi5jLCBtZXNzYWdlczogYy5tZXNzYWdlcy5tYXAobSA9PgogICAgbS5maWxlcyA/IHsgLi4ubSwgZmlsZXM6IG0uZmlsZXMubWFwKGYgPT4gZi5pbWFnZSA/IHsgbmFtZTogZi5uYW1lLCBpbWFnZTogdHJ1ZSB9IDogZikgfSA6IG0pIH0pKTsKICBpZiAoIXNhdmUoImxhcy5jaGF0cyIsIHNsaW0pKSBub3RpZnkoIuC4muC4seC4meC4l+C4tuC4geC4m+C4o+C4sOC4p+C4seC4leC4tOC5hOC4oeC5iOC5hOC4lOC5iSDguJ7guLfguYnguJnguJfguLXguYjguYDguJrguKPguLLguKfguYzguYDguIvguK3guKPguYzguYDguJXguYfguKEg4Lil4Lit4LiH4Lil4Lia4LmB4LiK4LiV4LmA4LiB4LmI4LiyIiwgdHJ1ZSk7Cn0KbGV0IG5vdGljZVRpbWVyOwpmdW5jdGlvbiBub3RpZnkodGV4dCwgYmFkID0gZmFsc2UpIHsKICBjb25zdCBuID0gJCgibm90aWNlIik7CiAgbi50ZXh0Q29udGVudCA9IHRleHQ7CiAgbi5jbGFzc0xpc3QudG9nZ2xlKCJiYWQiLCBiYWQpOwogIG4uaGlkZGVuID0gZmFsc2U7CiAgY2xlYXJUaW1lb3V0KG5vdGljZVRpbWVyKTsKICBub3RpY2VUaW1lciA9IHNldFRpbWVvdXQoKCkgPT4gbi5oaWRkZW4gPSB0cnVlLCA1MDAwKTsKfQpjb25zdCB0b3VjaCA9IGNoYXQgPT4geyBjaGF0LnVwZGF0ZWQgPSBEYXRlLm5vdygpOyBjaGF0cy5zb3J0KChhLCBiKSA9PiBiLnVwZGF0ZWQgLSBhLnVwZGF0ZWQpOyB9OwoKZnVuY3Rpb24gc3lzdGVtUHJvbXB0KCkgewogIGNvbnN0IG1vZGUgPSBtb2RlT2YoY3VycmVudC5tb2RlKTsKICBjb25zdCBwYXJ0cyA9IFttb2RlLnN5c3RlbSwgY2ZnLnN5c3RlbS50cmltKCksIG1vZGUuZmlsZXMgPyBGSUxFX0hJTlQgOiAiIl07CiAgaWYgKG1vZGUuZmlsZXMgJiYgU0IucmVhZHkgJiYgc2JGaWxlcy5sZW5ndGgpIHBhcnRzLnB1c2goYOC5hOC4n+C4peC5jOC5g+C4mSB3b3Jrc3BhY2U6ICR7c2JGaWxlcy5zbGljZSgwLCAxMikubWFwKGYgPT4gZi5wYXRoKS5qb2luKCIsICIpfWApOwogIHJldHVybiBwYXJ0cy5maWx0ZXIoQm9vbGVhbikuam9pbigiXG4iKTsKfQpjb25zdCBlZmZUZW1wID0gKCkgPT4gY2ZnLnRlbXBBdXRvID09PSBmYWxzZSA/IGNmZy50ZW1wIDogbW9kZU9mKGN1cnJlbnQubW9kZSkudGVtcDsKCmZ1bmN0aW9uIGF2Z1NwZWVkKGlkKSB7CiAgY29uc3QgYSA9IHNwZWVkTG9nW2lkXTsKICByZXR1cm4gYT8ubGVuZ3RoID8gYS5yZWR1Y2UoKHMsIHYpID0+IHMgKyB2LCAwKSAvIGEubGVuZ3RoIDogMDsKfQpmdW5jdGlvbiByZWNvcmRTcGVlZChpZCwgdHBzKSB7CiAgaWYgKCFpZCB8fCAhdHBzKSByZXR1cm47CiAgY29uc3QgYSA9IHNwZWVkTG9nW2lkXSB8fD0gW107CiAgYS5wdXNoKE1hdGgucm91bmQodHBzICogMTApIC8gMTApOwogIGlmIChhLmxlbmd0aCA+IDUpIGEuc2hpZnQoKTsKICBzYXZlKCJsYXMuc3BlZWQiLCBzcGVlZExvZyk7Cn0KCi8qIC0tLS0tLS0tLS0g4LmE4Lif4Lil4LmM4LmB4LiZ4LiaIC0tLS0tLS0tLS0gKi8KY29uc3QgcmVhZERhdGFVcmwgPSBmaWxlID0+IG5ldyBQcm9taXNlKChvaywgZmFpbCkgPT4gewogIGNvbnN0IHIgPSBuZXcgRmlsZVJlYWRlcigpOwogIHIub25sb2FkID0gKCkgPT4gb2soci5yZXN1bHQpOwogIHIub25lcnJvciA9ICgpID0+IGZhaWwoci5lcnJvcik7CiAgci5yZWFkQXNEYXRhVVJMKGZpbGUpOwp9KTsKZnVuY3Rpb24gZGVjb2RlVGV4dChieXRlcywgbmFtZSkgewogIGlmIChieXRlcy5zdWJhcnJheSgwLCA4MDAwKS5pbmNsdWRlcygwKSkgdGhyb3cgbmV3IEVycm9yKGDguKLguLHguIfguK3guYjguLLguJkgJHtuYW1lfSDguYTguKHguYjguYTguJTguYkg4Lij4Lit4LiH4Lij4Lix4Lia4LmE4Lif4Lil4LmM4LiC4LmJ4Lit4LiE4Lin4Liy4LihIOC5guC4hOC5ieC4lCDguYHguKXguLDguKPguLnguJvguKDguLLguJ5gKTsKICBsZXQgdGV4dDsKICB0cnkgeyB0ZXh0ID0gbmV3IFRleHREZWNvZGVyKCJ1dGYtOCIsIHsgZmF0YWw6IHRydWUgfSkuZGVjb2RlKGJ5dGVzKTsgfQogIGNhdGNoIHsgdGV4dCA9IG5ldyBUZXh0RGVjb2Rlcigid2luZG93cy04NzQiKS5kZWNvZGUoYnl0ZXMpOyB9CiAgaWYgKHRleHQuc3RhcnRzV2l0aCgiJVBERiIpKSB0aHJvdyBuZXcgRXJyb3IoYOC4ouC4seC4h+C4reC5iOC4suC4mSBQREYg4LmE4Lih4LmI4LmE4LiU4LmJOiAke25hbWV9YCk7CiAgaWYgKHRleHQubGVuZ3RoID4gTUFYX1RFWFQpIHRocm93IG5ldyBFcnJvcihgJHtuYW1lfSDguKLguLLguKfguYDguIHguLTguJkgJHtNQVhfVEVYVC50b0xvY2FsZVN0cmluZygpfSDguJXguLHguKfguK3guLHguIHguKnguKMg4Lil4Lit4LiH4Lit4Lix4Lib4LmC4Lir4Lil4LiU4LmA4LiC4LmJ4LiyIHdvcmtzcGFjZSDguYHguKXguYnguKfguYPguKvguYnguYLguITguYnguJTguK3guYjguLLguJnguYHguJfguJlgKTsKICByZXR1cm4gdGV4dDsKfQphc3luYyBmdW5jdGlvbiByZWFkQXR0YWNobWVudChmaWxlKSB7CiAgaWYgKC9eaW1hZ2VcLyhwbmd8anBlZ3x3ZWJwfGdpZikkLy50ZXN0KGZpbGUudHlwZSkpIHsKICAgIGlmIChmaWxlLnNpemUgPiBNQVhfSU1BR0UpIHRocm93IG5ldyBFcnJvcihgJHtmaWxlLm5hbWV9IOC5g+C4q+C4jeC5iOC5gOC4geC4tOC4mSA4IE1CYCk7CiAgICByZXR1cm4geyBuYW1lOiBmaWxlLm5hbWUsIGltYWdlOiB0cnVlLCBkYXRhOiBhd2FpdCByZWFkRGF0YVVybChmaWxlKSB9OwogIH0KICBpZiAoZmlsZS5zaXplID4gTUFYX1RFWFQgKiA0KSB0aHJvdyBuZXcgRXJyb3IoYCR7ZmlsZS5uYW1lfSDguYPguKvguI3guYjguYDguIHguLTguJnguYTguJtgKTsKICByZXR1cm4geyBuYW1lOiBmaWxlLm5hbWUsIHRleHQ6IGRlY29kZVRleHQobmV3IFVpbnQ4QXJyYXkoYXdhaXQgZmlsZS5hcnJheUJ1ZmZlcigpKSwgZmlsZS5uYW1lKSB9Owp9CmFzeW5jIGZ1bmN0aW9uIGFkZEZpbGVzKGxpc3QpIHsKICBjb25zdCBmaWxlcyA9IFsuLi5saXN0XTsKICByZWFkaW5nKys7IHNldEJ1c3koISFjb250cm9sbGVyKTsKICBmb3IgKGNvbnN0IGZpbGUgb2YgZmlsZXMpIHsKICAgIHRyeSB7CiAgICAgIGNvbnN0IGl0ZW0gPSBhd2FpdCByZWFkQXR0YWNobWVudChmaWxlKTsKICAgICAgcGVuZGluZy5wdXNoKGl0ZW0pOyByZW5kZXJQZW5kaW5nKCk7CiAgICAgIGlmIChpdGVtLmltYWdlICYmIHZpZXcubW9kZWwgJiYgIXZpZXcubW9kZWwudmlzaW9uKSB7CiAgICAgICAgY29uc3QgYWx0ID0gdmlldy5tb2RlbHMuZmluZChtID0+IG0uaW5zdGFsbGVkICYmIG0udmlzaW9uKTsKICAgICAgICBub3RpZnkoYCR7dmlldy5tb2RlbC5uYW1lfSDguK3guYjguLLguJnguKPguLnguJvguYTguKHguYjguYTguJTguYkke2FsdCA/IGAg4Lil4Lit4LiH4Liq4Lil4Lix4Lia4LmA4Lib4LmH4LiZICR7YWx0Lm5hbWV9ICR7YWx0LnNpemV9YCA6ICIifWApOwogICAgICB9CiAgICB9IGNhdGNoIChlKSB7IG5vdGlmeShlLm1lc3NhZ2UsIHRydWUpOyB9CiAgfQogIHJlYWRpbmctLTsgc2V0QnVzeSghIWNvbnRyb2xsZXIpOwp9CmNvbnN0IGZpbGVDaGlwID0gZiA9PiBmLmltYWdlICYmIGYuZGF0YQogID8gYDxpbWcgc3JjPSIke2VzYyhmLmRhdGEpfSIgYWx0PSIke2VzYyhmLm5hbWUpfSI+YAogIDogYCR7aWNvbihmLmltYWdlID8gImltYWdlIiA6ICJmaWxlIil9PHNwYW4+JHtlc2MoZi5uYW1lKX08L3NwYW4+YDsKZnVuY3Rpb24gcmVuZGVyUGVuZGluZygpIHsKICAkKCJwZW5kaW5nIikuaW5uZXJIVE1MID0gcGVuZGluZy5tYXAoKGYsIGkpID0+CiAgICBgPGRpdiBjbGFzcz0iY2hpcCI+JHtmaWxlQ2hpcChmKX08YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS1pPSIke2l9IiBhcmlhLWxhYmVsPSLguYDguK3guLIgJHtlc2MoZi5uYW1lKX0g4Lit4Lit4LiBIj4ke2ljb24oIngiKX08L2J1dHRvbj48L2Rpdj5gKS5qb2luKCIiKTsKfQoKLyogLS0tLS0tLS0tLSDguYHguKrguJTguIfguILguYnguK3guITguKfguLLguKEgLS0tLS0tLS0tLSAqLwpjb25zdCBTQU1QTEUgPSBbCiAgIuC4meC4teC5iOC4hOC4t+C4reC4leC4seC4p+C4reC4ouC5iOC4suC4h+C4geC4suC4o+C5geC4quC4lOC4h+C4nOC4pSDguYTguKHguYjguYTguJTguYnguKHguLLguIjguLLguIEgQUkiLCAiIiwKICAifCDguYHguJrguJrguITguLPguJXguK3guJogfCDguJfguLPguK3guLDguYTguKPguYTguJTguYkgfCIsICJ8LS0tfC0tLXwiLCAifCDguIHguKXguYjguK3guIfguYLguITguYnguJQgfCDguKPguLHguJkg4LiE4Lix4LiU4Lil4Lit4LiBIOC5gOC4geC5h+C4muC5gOC4guC5ieC4siB3b3Jrc3BhY2Ug4Lir4Lij4Li34Lit4LiU4Liy4Lin4LiZ4LmM4LmC4Lir4Lil4LiUIHwiLCAifCDguYTguJ/guKXguYwgSFRNTCAvIFNWRyB8IOC4geC4lOC5geC4quC4lOC4h+C4nOC4peC5hOC4lOC5iSB8IiwgIiIsCiAgIj4g4LiW4LmJ4Liy4LiV4Lit4Lia4Lir4Lil4Liy4Lii4LmE4Lif4Lil4LmMIOC4iOC4sOC4oeC4teC4m+C4uOC5iOC4oeC4lOC4suC4p+C4meC5jOC5guC4q+C4peC4lOC4l+C4seC5ieC4h+C4q+C4oeC4lOC5gOC4m+C5h+C4mSAuemlwIiwgIiIsCiAgImBgYHB5dGhvbiBoZWxsby5weSIsICJkZWYgZ3JlZXQobmFtZSk6IiwgIiAgICByZXR1cm4gZlwi4Liq4Lin4Lix4Liq4LiU4Li1IHtuYW1lfVwiIiwgIiIsICJwcmludChncmVldChcImJvc3NcIikpIiwgImBgYCIsICIiLAogICJgYGBodG1sIGJ1dHRvbi5odG1sIiwgIjwhZG9jdHlwZSBodG1sPiIsICI8bWV0YSBjaGFyc2V0PVwidXRmLThcIj4iLCAiPHN0eWxlPmJ1dHRvbiB7IGZvbnQtc2l6ZTogMjRweDsgcGFkZGluZzogMTJweCAyNHB4OyB9PC9zdHlsZT4iLCAiPGJ1dHRvbiBvbmNsaWNrPVwidGhpcy50ZXh0Q29udGVudD0n4LiB4LiU4LmB4Lil4LmJ4LinJ1wiPuC4peC4reC4h+C4geC4lDwvYnV0dG9uPiIsICJgYGAiCl0uam9pbigiXG4iKTsKCmZ1bmN0aW9uIGZpbGxBc3Npc3RhbnQoZWwsIG0sIGlzTGFzdCwgYnVzeSkgewogIGxldCBodG1sID0gIiI7CiAgaWYgKG0ucmVhc29uaW5nKSBodG1sICs9IGA8ZGV0YWlscyR7ZWwucXVlcnlTZWxlY3RvcigiZGV0YWlsc1tvcGVuXSIpID8gIiBvcGVuIiA6ICIifT48c3VtbWFyeT7guILguLHguYnguJnguJXguK3guJnguIHguLLguKPguITguLTguJQ8L3N1bW1hcnk+PGRpdj4ke2VzYyhtLnJlYXNvbmluZyl9PC9kaXY+PC9kZXRhaWxzPmA7CiAgaWYgKG0uY29udGVudCkgaHRtbCArPSBtYXJrZG93bihtLmNvbnRlbnQpOwogIGlmIChidXN5ICYmICFtLmNvbnRlbnQpIGh0bWwgKz0gYDxwPjxpIGNsYXNzPSJwdWxzZSI+PC9pPjwvcD5gOwogIGlmIChtLmVycm9yKSBodG1sICs9IGA8cCBjbGFzcz0iZXJyIj4ke2VzYyhtLmVycm9yKX08L3A+YDsKICBpZiAoIWJ1c3kpIHsKICAgIGh0bWwgKz0gYDxkaXYgY2xhc3M9Im1ldGEiPmA7CiAgICBpZiAobS5jb250ZW50KSBodG1sICs9IGA8YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS1hY3Q9ImNvcHkiPiR7aWNvbigiY29weSIpfTxzcGFuPuC4hOC4seC4lOC4peC4reC4gTwvc3Bhbj48L2J1dHRvbj48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS1hY3Q9InNhdmUiPiR7aWNvbigiZG93biIpfTxzcGFuPuC4muC4seC4meC4l+C4tuC4geC5gOC4m+C5h+C4meC5hOC4n+C4peC5jDwvc3Bhbj48L2J1dHRvbj5gOwogICAgaWYgKG0uY29udGVudCAmJiBuYW1lZEZpbGVzKG0uY29udGVudCkubGVuZ3RoID49IDIpIGh0bWwgKz0gYDxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLWFjdD0iemlwYWxsIj4ke2ljb24oInppcCIpfTxzcGFuPuC5hOC4n+C4peC5jOC4l+C4seC5ieC4h+C4q+C4oeC4lCAuemlwPC9zcGFuPjwvYnV0dG9uPjxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLWFjdD0idG93c2FsbCI+JHtpY29uKCJmb2xkZXIiKX08c3Bhbj7guYDguIHguYfguJrguJfguLHguYnguIfguKvguKHguJTguYDguILguYnguLIgd29ya3NwYWNlPC9zcGFuPjwvYnV0dG9uPmA7CiAgICBpZiAoaXNMYXN0ICYmICFtLnNhbXBsZSkgaHRtbCArPSBgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtYWN0PSJyZXRyeSI+JHtpY29uKCJyZWRvIil9PHNwYW4+4LiV4Lit4Lia4LmD4Lir4Lih4LmIPC9zcGFuPjwvYnV0dG9uPmA7CiAgICBjb25zdCBpbmZvID0gW20ubW9kZWwsIG0udHBzICYmIGAke20udHBzLnRvRml4ZWQoMSl9IHRvay9zYF0uZmlsdGVyKEJvb2xlYW4pLmpvaW4oIiDCtyAiKTsKICAgIGlmIChpbmZvKSBodG1sICs9IGA8c3Bhbj4ke2VzYyhpbmZvKX08L3NwYW4+YDsKICAgIGh0bWwgKz0gYDwvZGl2PmA7CiAgfQogIGVsLnF1ZXJ5U2VsZWN0b3IoIi5ib2R5IikuaW5uZXJIVE1MID0gaHRtbDsKICBpZiAoIWJ1c3kgJiYgbS5ydW5zKSByZXN0b3JlUnVucyhlbCwgbSk7Cn0KZnVuY3Rpb24gZW1wdHlTdGF0ZSgpIHsKICBjb25zdCBob3VyID0gbmV3IERhdGUoKS5nZXRIb3VycygpOwogIGNvbnN0IGhlbGxvID0gaG91ciA8IDUgPyAi4Lii4Lix4LiH4LmE4Lih4LmI4LiZ4Lit4LiZ4LmA4Lir4Lij4LitIiA6IGhvdXIgPCAxMiA/ICLguKrguKfguLHguKrguJTguLXguJXguK3guJnguYDguIrguYnguLIiIDogaG91ciA8IDE2ID8gIuC4quC4p+C4seC4quC4lOC4teC4leC4reC4meC4muC5iOC4suC4oiIgOiBob3VyIDwgMTkgPyAi4Liq4Lin4Lix4Liq4LiU4Li14LiV4Lit4LiZ4LmA4Lii4LmH4LiZIiA6ICLguKrguKfguLHguKrguJTguLXguJXguK3guJnguITguYjguLMiOwogIGNvbnN0IGxpc3QgPSBTVEFSVEVSU1tjdXJyZW50Lm1vZGVdIHx8IFNUQVJURVJTLmNoYXQ7CiAgcmV0dXJuIGA8ZGl2IGNsYXNzPSJlbXB0eSI+PGRpdiBjbGFzcz0ib3JiIiBhcmlhLWhpZGRlbj0idHJ1ZSI+PGk+PC9pPjwvZGl2PgogICAgPGgxPiR7aGVsbG99PGJyPuC4p+C4seC4meC4meC4teC5ieC5g+C4q+C5ieC4iuC5iOC4p+C4ouC4reC4sOC5hOC4o+C4lOC4tTwvaDE+CiAgICA8cD7guYHguJnguJrguYTguJ/guKXguYzguYLguITguYnguJQg4LiC4LmJ4Lit4LiE4Lin4Liy4LihIOC4q+C4o+C4t+C4reC4o+C4ueC4m+C4oOC4suC4niDguYHguKXguYnguKfguJbguLLguKHguYTguJTguYnguYDguKXguKI8L3A+CiAgICA8ZGl2IGNsYXNzPSJzdGFydGVycyI+JHtsaXN0Lm1hcCgocywgbikgPT4gYDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0ic3RhcnRlciIgc3R5bGU9Ii0tYzoke3MuY29sb3J9Oy0tbjoke259IiBkYXRhLWFjdD0iJHtzLmFjdCB8fCAic3RhcnRlciJ9IiBkYXRhLXByb21wdD0iJHtlc2Mocy5wcm9tcHQgfHwgIiIpfSI+JHtpY29uKHMuaWNvbil9PGI+JHtzLnRpdGxlfTwvYj48c21hbGw+JHtzLm5vdGV9PC9zbWFsbD48L2J1dHRvbj5gKS5qb2luKCIiKX08L2Rpdj4KICAgIDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0ibGluayIgZGF0YS1hY3Q9InNhbXBsZSI+4LiU4Li54LiV4Lix4Lin4Lit4Lii4LmI4Liy4LiH4LiB4Liy4Lij4LmB4Liq4LiU4LiH4Lic4LilPC9idXR0b24+PC9kaXY+YDsKfQpmdW5jdGlvbiBtZXNzYWdlRWwobSwgaSkgewogIGNvbnN0IGVsID0gZG9jdW1lbnQuY3JlYXRlRWxlbWVudCgiZGl2Iik7CiAgZWwuY2xhc3NOYW1lID0gYG1zZyAke20ucm9sZX1gOwogIGVsLmRhdGFzZXQuaSA9IGk7CiAgZWwuaW5uZXJIVE1MID0gYDxkaXYgY2xhc3M9ImJvZHkiPjwvZGl2PmA7CiAgaWYgKG0ucm9sZSA9PT0gInVzZXIiKSB7CiAgICBlbC5maXJzdENoaWxkLnRleHRDb250ZW50ID0gbS5jb250ZW50OwogICAgaWYgKCFtLmNvbnRlbnQpIGVsLmZpcnN0Q2hpbGQucmVtb3ZlKCk7CiAgICBpZiAobS5maWxlcykgZWwuaW5zZXJ0QWRqYWNlbnRIVE1MKCJhZnRlcmJlZ2luIiwgYDxkaXYgY2xhc3M9ImZpbGVzIj4ke20uZmlsZXMubWFwKGYgPT4gYDxkaXYgY2xhc3M9ImNoaXAiPiR7ZmlsZUNoaXAoZil9PC9kaXY+YCkuam9pbigiIil9PC9kaXY+YCk7CiAgfSBlbHNlIGZpbGxBc3Npc3RhbnQoZWwsIG0sIGkgPT09IGN1cnJlbnQubWVzc2FnZXMubGVuZ3RoIC0gMSwgZmFsc2UpOwogIHJldHVybiBlbDsKfQpmdW5jdGlvbiB0b0VuZCgpIHsKICBjb25zdCBsb2cgPSAkKCJsb2ciKTsKICBsb2cuc2Nyb2xsVG9wID0gbG9nLnNjcm9sbEhlaWdodDsKfQpmdW5jdGlvbiByZW5kZXIoKSB7CiAgY29uc3QgY29sID0gJCgiY29sIik7CiAgY29sLmlubmVySFRNTCA9IGN1cnJlbnQubWVzc2FnZXMubGVuZ3RoID8gIiIgOiBlbXB0eVN0YXRlKCk7CiAgY29sLmFwcGVuZCguLi5jdXJyZW50Lm1lc3NhZ2VzLm1hcChtZXNzYWdlRWwpKTsKICBzdGljayA9IHRydWU7CiAgJCgidG9Cb3R0b20iKS5oaWRkZW4gPSB0cnVlOwogIGlmIChjdXJyZW50Lm1lc3NhZ2VzLmxlbmd0aCkgdG9FbmQoKTsKICBlbHNlICQoImxvZyIpLnNjcm9sbFRvcCA9IDA7CiAgcmVuZGVyQ2hhdHMoKTsKICByZW5kZXJNb2RlcygpOwp9CmNvbnN0IEZFTkNFID0gL15bIFx0XSooYHszLH18fnszLH0pKFteYF0qKSQvOwpjb25zdCB0b05vZGVzID0gaHRtbCA9PiB7IGNvbnN0IHQgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJ0ZW1wbGF0ZSIpOyB0LmlubmVySFRNTCA9IGh0bWw7IHJldHVybiBbLi4udC5jb250ZW50LmNoaWxkTm9kZXNdOyB9OwpmdW5jdGlvbiBzdHJlYW1lcihlbCwgbSkgewogIGNvbnN0IGJvZHkgPSBlbC5xdWVyeVNlbGVjdG9yKCIuYm9keSIpOwogIGNvbnN0IFtwdWxzZV0gPSB0b05vZGVzKGA8cD48aSBjbGFzcz0icHVsc2UiPjwvaT48L3A+YCk7CiAgbGV0IHBvcyA9IDAsIHNjYW4gPSAwLCBmZW5jZSA9IG51bGwsIHRhaWwgPSBbXSwgb3BlbiA9IG51bGwsIHRoaW5rID0gbnVsbDsKICBib2R5LnJlcGxhY2VDaGlsZHJlbihwdWxzZSk7CiAgcmV0dXJuICgpID0+IHsKICAgIGlmIChtLnJlYXNvbmluZykgewogICAgICBpZiAoIXRoaW5rKSB7CiAgICAgICAgYm9keS5wcmVwZW5kKC4uLnRvTm9kZXMoYDxkZXRhaWxzPjxzdW1tYXJ5PuC4guC4seC5ieC4meC4leC4reC4meC4geC4suC4o+C4hOC4tOC4lDwvc3VtbWFyeT48ZGl2PjwvZGl2PjwvZGV0YWlscz5gKSk7CiAgICAgICAgdGhpbmsgPSBib2R5LmZpcnN0Q2hpbGQubGFzdENoaWxkOwogICAgICB9CiAgICAgIGlmICh0aGluay50ZXh0Q29udGVudC5sZW5ndGggIT09IG0ucmVhc29uaW5nLmxlbmd0aCkgdGhpbmsudGV4dENvbnRlbnQgPSBtLnJlYXNvbmluZzsKICAgIH0KICAgIGNvbnN0IHNyYyA9IG0uY29udGVudDsKICAgIGlmICghc3JjKSByZXR1cm47CiAgICBwdWxzZS5yZW1vdmUoKTsKICAgIGxldCBjdXQgPSBwb3MsIG5sOwogICAgd2hpbGUgKChubCA9IHNyYy5pbmRleE9mKCJcbiIsIHNjYW4pKSA+PSAwKSB7CiAgICAgIGNvbnN0IGxpbmUgPSBzcmMuc2xpY2Uoc2NhbiwgbmwpOwogICAgICBpZiAoZmVuY2UpIHsKICAgICAgICBpZiAoZmVuY2UudGVzdChsaW5lKSkgeyBmZW5jZSA9IG51bGw7IGN1dCA9IG5sICsgMTsgfQogICAgICB9IGVsc2UgewogICAgICAgIGNvbnN0IGYgPSBsaW5lLm1hdGNoKEZFTkNFKTsKICAgICAgICBpZiAoZikgeyBjdXQgPSBzY2FuOyBmZW5jZSA9IG5ldyBSZWdFeHAoYF5bIFxcdF0qJHtmWzFdWzBdfXske2ZbMV0ubGVuZ3RofSx9WyBcXHRdKiRgKTsgfQogICAgICAgIGVsc2UgaWYgKCFsaW5lLnRyaW0oKSkgY3V0ID0gbmwgKyAxOwogICAgICB9CiAgICAgIHNjYW4gPSBubCArIDE7CiAgICB9CiAgICBpZiAoY3V0ID4gcG9zKSB7CiAgICAgIHRhaWwuZm9yRWFjaChuID0+IG4ucmVtb3ZlKCkpOwogICAgICB0YWlsID0gW107IG9wZW4gPSBudWxsOwogICAgICBib2R5LmFwcGVuZCguLi50b05vZGVzKG1hcmtkb3duKHNyYy5zbGljZShwb3MsIGN1dCkpKSk7CiAgICAgIHBvcyA9IGN1dDsKICAgIH0KICAgIGNvbnN0IHJlc3QgPSBzcmMuc2xpY2UocG9zKTsKICAgIGlmIChmZW5jZSAmJiBvcGVuKSB7CiAgICAgIG9wZW4udGV4dENvbnRlbnQgPSByZXN0LnNsaWNlKHJlc3QuaW5kZXhPZigiXG4iKSArIDEpLnJlcGxhY2UoL1xuWyBcdF0qKGB7Myx9fH57Myx9KVsgXHRdKiQvLCAiIik7CiAgICAgIHJldHVybjsKICAgIH0KICAgIHRhaWwuZm9yRWFjaChuID0+IG4ucmVtb3ZlKCkpOwogICAgdGFpbCA9IHRvTm9kZXMobWFya2Rvd24ocmVzdCkpOwogICAgYm9keS5hcHBlbmQoLi4udGFpbCk7CiAgICBvcGVuID0gZmVuY2UgJiYgcmVzdC5pbmNsdWRlcygiXG4iKSA/IHRhaWwuZmluZChuID0+IG4uY2xhc3NMaXN0Py5jb250YWlucygiY29kZSIpKT8ucXVlcnlTZWxlY3RvcigiY29kZSIpIDogbnVsbDsKICB9Owp9CgovKiAtLS0tLS0tLS0tIOC4o+C4suC4ouC4geC4suC4o+C5geC4iuC4lSDguYHguKLguIHguJXguLLguKHguKfguLHguJkgKyDguITguYnguJnguKvguLIgLS0tLS0tLS0tLSAqLwpmdW5jdGlvbiBkYXlMYWJlbCh0cykgewogIGNvbnN0IGQgPSBuZXcgRGF0ZSh0cyksIHQgPSBuZXcgRGF0ZSgpOwogIGNvbnN0IHN0YXJ0ID0geCA9PiBuZXcgRGF0ZSh4LmdldEZ1bGxZZWFyKCksIHguZ2V0TW9udGgoKSwgeC5nZXREYXRlKCkpLmdldFRpbWUoKTsKICBjb25zdCBkYXlzID0gTWF0aC5yb3VuZCgoc3RhcnQodCkgLSBzdGFydChkKSkgLyA4NjQwMDAwMCk7CiAgcmV0dXJuIGRheXMgPD0gMCA/ICLguKfguLHguJnguJnguLXguYkiIDogZGF5cyA9PT0gMSA/ICLguYDguKHguLfguYjguK3guKfguLLguJkiIDogZGF5cyA8IDcgPyAiNyDguKfguLHguJnguJfguLXguYjguJzguYjguLLguJnguKHguLIiIDogZGF5cyA8IDMwID8gIjMwIOC4p+C4seC4meC4l+C4teC5iOC4nOC5iOC4suC4meC4oeC4siIgOiAi4LmA4LiB4LmI4Liy4LiB4Lin4LmI4Liy4LiZ4Lix4LmJ4LiZIjsKfQpmdW5jdGlvbiBzbmlwcGV0KGMsIHEpIHsKICBmb3IgKGNvbnN0IG0gb2YgYy5tZXNzYWdlcykgewogICAgY29uc3QgYXQgPSBtLmNvbnRlbnQ/LnRvTG93ZXJDYXNlKCkuaW5kZXhPZihxKSA/PyAtMTsKICAgIGlmIChhdCA+PSAwKSByZXR1cm4gKGF0ID4gMTQgPyAi4oCmIiA6ICIiKSArIG0uY29udGVudC5zbGljZShNYXRoLm1heCgwLCBhdCAtIDE0KSwgYXQgKyA0MCkucmVwbGFjZSgvXHMrL2csICIgIik7CiAgfQogIHJldHVybiAiIjsKfQpmdW5jdGlvbiBjaGF0Um93KGMsIHEpIHsKICBjb25zdCBoaXQgPSBxICYmICFjLnRpdGxlLnRvTG93ZXJDYXNlKCkuaW5jbHVkZXMocSkgPyBzbmlwcGV0KGMsIHEpIDogIiI7CiAgcmV0dXJuIGA8ZGl2IGNsYXNzPSJjaGF0JHtjLmlkID09PSBjdXJyZW50LmlkID8gIiBvbiIgOiAiIn0iIGRhdGEtaWQ9IiR7ZXNjKGMuaWQpfSI+PGJ1dHRvbiBjbGFzcz0ib3BlbiI+JHtlc2MoYy50aXRsZSl9JHtoaXQgPyBgPHNtYWxsPiR7ZXNjKGhpdCl9PC9zbWFsbD5gIDogIiJ9PC9idXR0b24+CiAgICA8c3BhbiBjbGFzcz0icm93LWFjdCI+PGJ1dHRvbiBjbGFzcz0icmVuIiBhcmlhLWxhYmVsPSLguYDguJvguKXguLXguYjguKLguJnguIrguLfguYjguK0iIHRpdGxlPSLguYDguJvguKXguLXguYjguKLguJnguIrguLfguYjguK0iPiR7aWNvbigicGVuY2lsIil9PC9idXR0b24+PGJ1dHRvbiBjbGFzcz0iZGVsIiBhcmlhLWxhYmVsPSLguKXguJrguYHguIrguJXguJnguLXguYkiIHRpdGxlPSLguKXguJoiPiR7aWNvbigidHJhc2giKX08L2J1dHRvbj48L3NwYW4+PC9kaXY+YDsKfQpmdW5jdGlvbiByZW5kZXJDaGF0cygpIHsKICBjb25zdCBxID0gJCgic2VhcmNoIikudmFsdWUudHJpbSgpLnRvTG93ZXJDYXNlKCk7CiAgJCgic2VhcmNoQ2xlYXIiKS5oaWRkZW4gPSAhcTsKICBjb25zdCBsaXN0ID0gY2hhdHMuZmlsdGVyKGMgPT4gIXEgfHwgYy50aXRsZS50b0xvd2VyQ2FzZSgpLmluY2x1ZGVzKHEpIHx8IGMubWVzc2FnZXMuc29tZShtID0+IG0uY29udGVudD8udG9Mb3dlckNhc2UoKS5pbmNsdWRlcyhxKSkpOwogIGxldCBodG1sID0gIiIsIGxhc3QgPSAiIjsKICBpZiAocSAmJiBsaXN0Lmxlbmd0aCkgaHRtbCArPSBgPGg0PuC4nOC4peC4geC4suC4o+C4hOC5ieC4meC4q+C4siAke2xpc3QubGVuZ3RofSDguYHguIrguJU8L2g0PmA7CiAgZm9yIChjb25zdCBjIG9mIGxpc3QpIHsKICAgIGNvbnN0IGcgPSBxID8gIiIgOiBkYXlMYWJlbChjLnVwZGF0ZWQpOwogICAgaWYgKGcgIT09IGxhc3QpIHsgaHRtbCArPSBgPGg0PiR7Z308L2g0PmA7IGxhc3QgPSBnOyB9CiAgICBodG1sICs9IGNoYXRSb3coYywgcSk7CiAgfQogIGlmICghbGlzdC5sZW5ndGgpIGh0bWwgPSBgPHAgY2xhc3M9Im5vbmUiPiR7cSA/ICLguYTguKHguYjguJ7guJrguYHguIrguJXguJfguLXguYjguJXguKPguIfguIHguLHguJkiIDogIuC4ouC4seC4h+C5hOC4oeC5iOC4oeC4teC5geC4iuC4lSJ9PC9wPmA7CiAgJCgiY2hhdHMiKS5pbm5lckhUTUwgPSBodG1sOwp9CgovKiAtLS0tLS0tLS0tIOC5guC4q+C4oeC4lOC4hOC4uOC4oiAtLS0tLS0tLS0tICovCmZ1bmN0aW9uIHJlbmRlck1vZGVzKCkgewogICQoIm1vZGVzIikuaW5uZXJIVE1MID0gTU9ERVMubWFwKG0gPT4gYDxidXR0b24gdHlwZT0iYnV0dG9uIiBjbGFzcz0ibW9kZSR7bS5pZCA9PT0gY3VycmVudC5tb2RlID8gIiBvbiIgOiAiIn0iIGRhdGEtbW9kZT0iJHttLmlkfSIgYXJpYS1wcmVzc2VkPSIke20uaWQgPT09IGN1cnJlbnQubW9kZX0iPiR7aWNvbihtLmljb24pfSR7bS5uYW1lfTwvYnV0dG9uPmApLmpvaW4oIiIpOwogICQoImlucHV0IikucGxhY2Vob2xkZXIgPSBtb2RlT2YoY3VycmVudC5tb2RlKS5waDsKICByZW5kZXJNb2RlSGludCgpOwp9CmZ1bmN0aW9uIHJlbmRlck1vZGVIaW50KCkgewogIGNvbnN0IHByZWZlciA9IG1vZGVPZihjdXJyZW50Lm1vZGUpLnByZWZlcjsKICBjb25zdCBtID0gcHJlZmVyICYmIGNmZy5hdXRvTW9kZSAmJiB2aWV3Lm1vZGVscy5maW5kKHggPT4geC5pZCA9PT0gcHJlZmVyICYmIHguaW5zdGFsbGVkKTsKICBjb25zdCBzaG93ID0gbSAmJiB2aWV3Lm1vZGVsPy5pZCAhPT0gbS5pZDsKICAkKCJtb2RlSGludCIpLmhpZGRlbiA9ICFzaG93OwogIGlmIChzaG93KSAkKCJtb2RlSGludCIpLmlubmVySFRNTCA9IGAke2ljb24oImNvZGUiKX08c3Bhbj7guYLguKvguKHguJTguJnguLXguYnguYDguKvguKHguLLguLDguIHguLHguJrguYLguKHguYDguJTguKUgJHtlc2MobS5uYW1lKX0gJHtlc2MobS5zaXplKX08L3NwYW4+PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdXNlPSIke2VzYyhtLmlkKX0iPuC4quC4peC4seC4mjwvYnV0dG9uPmA7Cn0KZnVuY3Rpb24gc2V0TW9kZShpZCkgewogIGN1cnJlbnQubW9kZSA9IGlkOwogIGxhc3RNb2RlID0gaWQ7CiAgc2F2ZSgibGFzLm1vZGUiLCBpZCk7CiAgaWYgKCFjdXJyZW50Lm1lc3NhZ2VzLmxlbmd0aCkgcmVuZGVyKCk7IGVsc2UgeyByZW5kZXJNb2RlcygpOyBwZXJzaXN0KCk7IH0KfQoKLyogLS0tLS0tLS0tLSDguYDguKrguYnguJnguITguKfguLLguKHguYDguKPguYfguKcgLS0tLS0tLS0tLSAqLwpmdW5jdGlvbiBkcmF3VHJhY2UoKSB7CiAgY29uc3QgY3YgPSAkKCJ0cmFjZSIpLCByID0gd2luZG93LmRldmljZVBpeGVsUmF0aW8gfHwgMTsKICBjb25zdCB3ID0gY3YuY2xpZW50V2lkdGgsIGggPSBjdi5jbGllbnRIZWlnaHQ7CiAgaWYgKCF3KSByZXR1cm47CiAgaWYgKGN2LndpZHRoICE9PSBNYXRoLnJvdW5kKHcgKiByKSB8fCBjdi5oZWlnaHQgIT09IE1hdGgucm91bmQoaCAqIHIpKSB7IGN2LndpZHRoID0gTWF0aC5yb3VuZCh3ICogcik7IGN2LmhlaWdodCA9IE1hdGgucm91bmQoaCAqIHIpOyB9CiAgY29uc3QgZyA9IGN2LmdldENvbnRleHQoIjJkIik7CiAgZy5zZXRUcmFuc2Zvcm0ociwgMCwgMCwgciwgMCwgMCk7CiAgZy5jbGVhclJlY3QoMCwgMCwgdywgaCk7CiAgZy5zdHJva2VTdHlsZSA9IGdldENvbXB1dGVkU3R5bGUoY3YpLmNvbG9yOyBnLmxpbmVXaWR0aCA9IDI7IGcubGluZUpvaW4gPSAicm91bmQiOwogIGcuYmVnaW5QYXRoKCk7CiAgY29uc3QgbiA9IDgwLCBtYXggPSBNYXRoLm1heCgxLCAuLi5zYW1wbGVzKSAqIDEuMTU7CiAgZm9yIChsZXQgaSA9IDA7IGkgPCBuOyBpKyspIHsKICAgIGNvbnN0IHYgPSBzYW1wbGVzW3NhbXBsZXMubGVuZ3RoIC0gbiArIGldIHx8IDA7CiAgICBjb25zdCB4ID0gaSAvIChuIC0gMSkgKiB3LCB5ID0gaCAtIDMgLSB2IC8gbWF4ICogKGggLSA4KTsKICAgIGkgPyBnLmxpbmVUbyh4LCB5KSA6IGcubW92ZVRvKHgsIHkpOwogIH0KICBnLnN0cm9rZSgpOwp9CgovKiAtLS0tLS0tLS0tIOC4quC4luC4suC4meC4sOC5geC4peC4sOC4geC4suC4o+C5jOC4lOC5guC4oeC5gOC4lOC4pSAtLS0tLS0tLS0tICovCmxldCBoZWFsdGhTZXEgPSAwLCBoZWFsdGhUaW1lciwgbW9kZWxzSHRtbCA9ICIiOwpmdW5jdGlvbiBzaG93U3RhdHVzKHN0YXRlLCBsYWJlbCkgewogIGNvbnN0IGRvdCA9ICJkb3QgIiArIChzdGF0ZSA9PT0gIm9mZiIgPyAiIiA6IHN0YXRlKTsKICBpZiAoJCgiZG90IikuY2xhc3NOYW1lICE9PSBkb3QpICQoImRvdCIpLmNsYXNzTmFtZSA9IGRvdDsKICBpZiAoJCgic3RhdHVzVGV4dCIpLnRleHRDb250ZW50ICE9PSBsYWJlbCkgJCgic3RhdHVzVGV4dCIpLnRleHRDb250ZW50ID0gbGFiZWw7Cn0KY29uc3QgcGFyYW1zT2YgPSBtID0+IHBhcnNlRmxvYXQoU3RyaW5nKG0uc2l6ZSB8fCAiIikucmVwbGFjZSgvXlteXGRdKy8sICIiKSkgfHwgMDsKY29uc3Qgc3BlZWRCYXJzID0gbSA9PiB7IGNvbnN0IHAgPSBwYXJhbXNPZihtKTsgcmV0dXJuICFwID8gMyA6IHAgPD0gMS4yID8gNSA6IHAgPD0gMi44ID8gNCA6IHAgPD0gNSA/IDMgOiBwIDw9IDggPyAyIDogMTsgfTsKZnVuY3Rpb24gbW9kZWxDYXJkKG0pIHsKICBjb25zdCBvbiA9IHZpZXcubW9kZWw/LmlkID09PSBtLmlkOwogIGNvbnN0IHRhZyA9ICFtLmluc3RhbGxlZCA/IFsi4Lii4Lix4LiH4LmE4Lih4LmI4LmE4LiU4LmJ4LmC4Lir4Lil4LiUIiwgIiJdIDogb24gPyBbbS5zdGF0dXMgPT09ICJsb2FkaW5nIiA/ICLguIHguLPguKXguLHguIfguYLguKvguKXguJQiIDogIuC5g+C4iuC5ieC4reC4ouC4ueC5iCIsIG0uc3RhdHVzID09PSAibG9hZGluZyIgPyAid2FpdCIgOiAiaG90Il0KICAgIDogbS5zdGF0dXMgPT09ICJmYWlsZWQiID8gWyLguYLguKvguKXguJTguYTguKHguYjguYTguJTguYkiLCAiYmFkIl0gOiBtLnN0YXR1cyA9PT0gImxvYWRpbmciID8gWyLguIHguLPguKXguLHguIfguYLguKvguKXguJQiLCAid2FpdCJdIDogbS5zdGF0dXMgPT09ICJsb2FkZWQiID8gWyLguYPguJnguKvguJnguYjguKfguKLguITguKfguLLguKHguIjguLMiLCAib2siXSA6IFsi4Lie4Lij4LmJ4Lit4Lih4LmD4LiK4LmJIiwgIiJdOwogIGNvbnN0IGJhcnMgPSBzcGVlZEJhcnMobSksIGxpdmUgPSBhdmdTcGVlZChtLmlkKTsKICBjb25zdCBzdGF0cyA9IFsKICAgIG0ubWIgPyBgPHNwYW4+JHtpY29uKCJjaGlwIil9UkFNIH4keygobS5tYiArIDYwMCkgLyAxMDI0KS50b0ZpeGVkKDEpfSBHQjwvc3Bhbj5gIDogIiIsCiAgICBgPHNwYW4gdGl0bGU9IuC4m+C4o+C4sOC4oeC4suC4k+C4iOC4suC4geC4guC4meC4suC4lOC5guC4oeC5gOC4lOC4pSI+JHtpY29uKCJnYXVnZSIpfTxpIGNsYXNzPSJiYXJzIj4ke1sxLCAyLCAzLCA0LCA1XS5tYXAobiA9PiBgPGkke24gPD0gYmFycyA/ICcgY2xhc3M9Im9uIicgOiAiIn0+PC9pPmApLmpvaW4oIiIpfTwvaT48L3NwYW4+YCwKICAgIGxpdmUgPyBgPHNwYW4gY2xhc3M9ImxpdmUiPuC4p+C4seC4lOC5hOC4lOC5iSAke2xpdmUudG9GaXhlZCgxKX0gdG9rL3M8L3NwYW4+YCA6ICIiLAogICAgbS52aXNpb24gPyBgPHNwYW4+JHtpY29uKCJpbWFnZSIpfeC4reC5iOC4suC4meC4o+C4ueC4m+C5hOC4lOC5iTwvc3Bhbj5gIDogIiIsCiAgICBtLmlkID09PSB2aWV3LmZhbGxiYWNrID8gYDxzcGFuPuKYhSDguJXguLHguKfguKvguKXguLHguIE8L3NwYW4+YCA6ICIiCiAgXS5qb2luKCIiKTsKICBjb25zdCBjbWQgPSBtLmluc3RhbGxlZCA/ICIiIDogYDxkaXYgY2xhc3M9ImNtZCI+PGNvZGU+bG9jYWxhaV9tb2RlbCBhZGQgJHtlc2MobS5pZCl9PC9jb2RlPjxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLWNvcHk9ImxvY2FsYWlfbW9kZWwgYWRkICR7ZXNjKG0uaWQpfSIgYXJpYS1sYWJlbD0i4LiE4Lix4LiU4Lil4Lit4LiB4LiE4Liz4Liq4Lix4LmI4LiHIj4ke2ljb24oImNvcHkiKX08L2J1dHRvbj48L2Rpdj5gOwogIHJldHVybiBgPGRpdiBjbGFzcz0ibW9kZWwgJHttLmluc3RhbGxlZCA/ICJyZWFkeSIgOiAib2ZmIn0ke29uID8gIiBvbiIgOiAiIn0iIGRhdGEtaWQ9IiR7ZXNjKG0uaWQpfSIke20uaW5zdGFsbGVkID8gJyByb2xlPSJidXR0b24iIHRhYmluZGV4PSIwIicgOiAiIn0+CiAgICA8ZGl2IGNsYXNzPSJ0b3AiPjxiPiR7ZXNjKG0ubmFtZSl9PC9iPjxzcGFuIGNsYXNzPSJzaXplIj4ke2VzYyhtLnNpemUpfTwvc3Bhbj48c3BhbiBjbGFzcz0idGFnICR7dGFnWzFdfSI+JHt0YWdbMF19PC9zcGFuPjwvZGl2PgogICAgPHA+JHtlc2MobS5ub3RlIHx8ICIiKX08L3A+PGRpdiBjbGFzcz0ic3RhdHMiPiR7c3RhdHN9PC9kaXY+JHtjbWR9PC9kaXY+YDsKfQpmdW5jdGlvbiByZW5kZXJNb2RlbHMoKSB7CiAgY29uc3QgaHRtbCA9IHZpZXcubW9kZWxzLm1hcChtb2RlbENhcmQpLmpvaW4oIiIpIHx8IGA8cCBjbGFzcz0iaGludCI+4LiV4Li04LiU4LiV4LmI4Lit4LmA4LiL4Li04Lij4LmM4Lif4LmA4Lin4Lit4Lij4LmM4LmE4Lih4LmI4LmE4LiU4LmJPC9wPmA7CiAgaWYgKGh0bWwgIT09IG1vZGVsc0h0bWwpICQoIm1vZGVsTGlzdCIpLmlubmVySFRNTCA9IG1vZGVsc0h0bWwgPSBodG1sOwp9CmFzeW5jIGZ1bmN0aW9uIGNoZWNrSGVhbHRoKCkgewogIGNvbnN0IHNlcSA9ICsraGVhbHRoU2VxOwogIGNsZWFyVGltZW91dChoZWFsdGhUaW1lcik7CiAgaWYgKCFkb2N1bWVudC5oaWRkZW4pIHsKICAgIGNvbnN0IHJlc3VsdCA9IGF3YWl0IGNoZWNrQUkoY2ZnKTsKICAgIGlmIChzZXEgIT09IGhlYWx0aFNlcSkgcmV0dXJuOwogICAgdmlldyA9IHJlc3VsdDsKICAgIGlmIChyZXN1bHQuY2F0YWxvZykgewogICAgICBzaXRlLnNhbmRib3hPbiA9IHJlc3VsdC5jYXRhbG9nLnNhbmRib3g/Lm9uICE9PSBmYWxzZTsKICAgICAgc2l0ZS5zYW5kYm94UG9ydCA9IHJlc3VsdC5jYXRhbG9nLnNhbmRib3g/LnBvcnQgfHwgODA4MTsKICAgICAgc2l0ZS52ZXJzaW9uID0gcmVzdWx0LmNhdGFsb2cudmVyc2lvbiB8fCAiIjsKICAgICAgJCgidmVyIikudGV4dENvbnRlbnQgPSBzaXRlLnZlcnNpb24gPyBgdiR7c2l0ZS52ZXJzaW9ufWAgOiAiIjsKICAgIH0KICAgIHNob3dTdGF0dXModmlldy5zdGF0ZSwgdmlldy5sYWJlbCk7CiAgICBpZiAoJCgibW9kZWxzIikub3BlbikgcmVuZGVyTW9kZWxzKCk7CiAgICByZW5kZXJNb2RlSGludCgpOwogIH0KICBoZWFsdGhUaW1lciA9IHNldFRpbWVvdXQoY2hlY2tIZWFsdGgsIHZpZXcuc3RhdGUgPT09ICJ3YWl0IiA/IDEyMDAgOiA4MDAwKTsKfQpmdW5jdGlvbiBzZXRCdXN5KG9uKSB7CiAgY29uc3QgYiA9ICQoInNlbmQiKTsKICBiLmNsYXNzTGlzdC50b2dnbGUoInN0b3AiLCBvbik7CiAgYi5zZXRBdHRyaWJ1dGUoImFyaWEtbGFiZWwiLCBvbiA/ICLguKvguKLguLjguJQiIDogIuC4quC5iOC4hyIpOwogIGRvY3VtZW50LmJvZHkuY2xhc3NMaXN0LnRvZ2dsZSgiYnVzeSIsIG9uKTsKICBiLmRpc2FibGVkID0gIW9uICYmIHJlYWRpbmcgPiAwOwp9CmFzeW5jIGZ1bmN0aW9uIGNob29zZU1vZGVsKGlkKSB7CiAgaWYgKGNvbnRyb2xsZXIpIHJldHVybiBub3RpZnkoIuC4q+C4ouC4uOC4lOC4hOC4s+C4leC4reC4muC4geC5iOC4reC4meC4quC4peC4seC4muC5guC4oeC5gOC4lOC4pSIsIHRydWUpOwogIGNvbnN0IG0gPSB2aWV3Lm1vZGVscy5maW5kKHggPT4geC5pZCA9PT0gaWQpOwogIGlmICghbSB8fCAhbS5pbnN0YWxsZWQpIHJldHVybjsKICBjZmcubW9kZWwgPSBpZDsKICBzYXZlKCJsYXMuY2ZnIiwgY2ZnKTsKICBoZWFsdGhTZXErKzsKICB2aWV3ID0geyAuLi52aWV3LCBzdGF0ZTogIndhaXQiLCBtb2RlbDogbSB9OwogIHNob3dTdGF0dXMoIndhaXQiLCBgJHttLm5hbWV9IOC4geC4s+C4peC4seC4h+C5guC4q+C4peC4lGApOwogIHJlbmRlck1vZGVIaW50KCk7CiAgYXdhaXQgbG9hZE1vZGVsKGNmZywgaWQpOwogIGNoZWNrSGVhbHRoKCk7Cn0KCi8qIC0tLS0tLS0tLS0g4Liq4LmI4LiH4LmB4Lil4Liw4Lij4Lix4LiaIC0tLS0tLS0tLS0gKi8KZnVuY3Rpb24gdG9BcGkobSwgdmlzaW9uKSB7CiAgaWYgKCFtLmZpbGVzKSByZXR1cm4gbS5jb250ZW50OwogIGxldCB0ZXh0ID0gbS5jb250ZW50OwogIGNvbnN0IGltYWdlcyA9IFtdOwogIGZvciAoY29uc3QgZiBvZiBtLmZpbGVzKSB7CiAgICBpZiAoZi5pbWFnZSkgewogICAgICBpZiAoZi5kYXRhICYmIHZpc2lvbikgaW1hZ2VzLnB1c2goeyB0eXBlOiAiaW1hZ2VfdXJsIiwgaW1hZ2VfdXJsOiB7IHVybDogZi5kYXRhIH0gfSk7CiAgICAgIGVsc2UgdGV4dCArPSBgXG5cbijguKPguLnguJsgJHtmLm5hbWV9ICR7Zi5kYXRhID8gIuC5guC4oeC5gOC4lOC4peC4meC4teC5ieC4reC5iOC4suC4meC5hOC4oeC5iOC5hOC4lOC5iSIgOiAi4LmE4Lih4LmI4LmE4LiU4LmJ4LiW4Li54LiB4LmA4LiB4LmH4Lia4LmE4Lin4LmJIn0pYDsKICAgIH0gZWxzZSB7CiAgICAgIGNvbnN0IGxvbmdlc3QgPSBNYXRoLm1heCgyLCAuLi4oZi50ZXh0Lm1hdGNoKC9gKy9nKSB8fCBbXSkubWFwKHMgPT4gcy5sZW5ndGgpKTsKICAgICAgY29uc3QgZmVuY2UgPSAiYCIucmVwZWF0KGxvbmdlc3QgKyAxKTsKICAgICAgdGV4dCArPSBgXG5cbuC5hOC4n+C4peC5jCAke2YubmFtZX1cbiR7ZmVuY2V9XG4ke2YudGV4dH1cbiR7ZmVuY2V9YDsKICAgIH0KICB9CiAgcmV0dXJuIGltYWdlcy5sZW5ndGggPyBbeyB0eXBlOiAidGV4dCIsIHRleHQgfSwgLi4uaW1hZ2VzXSA6IHRleHQ7Cn0KZnVuY3Rpb24gYnVpbGRIaXN0b3J5KG1lc3NhZ2VzLCB2aXNpb24pIHsKICBjb25zdCBwYXJ0cyA9IGMgPT4gdHlwZW9mIGMgPT09ICJzdHJpbmciID8gW3sgdHlwZTogInRleHQiLCB0ZXh0OiBjIH1dIDogYzsKICBjb25zdCBvdXQgPSBbeyByb2xlOiAic3lzdGVtIiwgY29udGVudDogc3lzdGVtUHJvbXB0KCkgfV07CiAgZm9yIChjb25zdCBtIG9mIG1lc3NhZ2VzKSB7CiAgICBpZiAobS5zYW1wbGUgfHwgKG0ucm9sZSA9PT0gImFzc2lzdGFudCIgJiYgIW0uY29udGVudCkpIGNvbnRpbnVlOwogICAgY29uc3QgY29udGVudCA9IHRvQXBpKG0sIHZpc2lvbiksIHByZXYgPSBvdXRbb3V0Lmxlbmd0aCAtIDFdOwogICAgaWYgKHByZXYucm9sZSA9PT0gbS5yb2xlKSBwcmV2LmNvbnRlbnQgPSBbLi4ucGFydHMocHJldi5jb250ZW50KSwgLi4ucGFydHMoY29udGVudCldOwogICAgZWxzZSBvdXQucHVzaCh7IHJvbGU6IG0ucm9sZSwgY29udGVudCB9KTsKICB9CiAgcmV0dXJuIG91dDsKfQoKYXN5bmMgZnVuY3Rpb24gZ2VuZXJhdGUoKSB7CiAgY29uc3QgY2hhdCA9IGN1cnJlbnQ7CiAgY29uc3QgbXNnID0geyByb2xlOiAiYXNzaXN0YW50IiwgY29udGVudDogIiIsIHJlYXNvbmluZzogIiIgfTsKICBjb25zdCBjdGwgPSBjb250cm9sbGVyID0gbmV3IEFib3J0Q29udHJvbGxlcigpOwogIHNldEJ1c3kodHJ1ZSk7CiAgJCgiY29sIikucXVlcnlTZWxlY3RvckFsbCgiW2RhdGEtYWN0PXJldHJ5XSIpLmZvckVhY2goYiA9PiBiLnJlbW92ZSgpKTsKICBjaGF0Lm1lc3NhZ2VzLnB1c2gobXNnKTsKICBjb25zdCBlbCA9IG1lc3NhZ2VFbChtc2csIGNoYXQubWVzc2FnZXMubGVuZ3RoIC0gMSk7CiAgZWwuY2xhc3NMaXN0LmFkZCgibGl2ZSIpOwogICQoImNvbCIpLmFwcGVuZChlbCk7CiAgY29uc3QgcGFpbnQgPSBzdHJlYW1lcihlbCwgbXNnKTsKICBzdGljayA9IHRydWU7CiAgdG9FbmQoKTsKICBzYW1wbGVzLmxlbmd0aCA9IDA7CgogIGxldCBmcmFtZSA9IDAsIGNvdW50ID0gMCwgdGlja2VkID0gMCwgbGFzdCA9IHBlcmZvcm1hbmNlLm5vdygpOwogIGNvbnN0IHRpY2sgPSAoKSA9PiB7IGZyYW1lID0gMDsgcGFpbnQoKTsgaWYgKHN0aWNrKSB0b0VuZCgpOyB9OwogIGNvbnN0IHB1c2ggPSBrZXkgPT4gcyA9PiB7IG1zZ1trZXldICs9IHM7IGNvdW50Kys7IGZyYW1lIHx8PSByZXF1ZXN0QW5pbWF0aW9uRnJhbWUodGljayk7IH07CiAgY29uc3QgbWV0ZXIgPSBzZXRJbnRlcnZhbCgoKSA9PiB7CiAgICBjb25zdCBub3cgPSBwZXJmb3JtYW5jZS5ub3coKSwgcmF0ZSA9IChjb3VudCAtIHRpY2tlZCkgLyAoKG5vdyAtIGxhc3QpIC8gMTAwMCk7CiAgICB0aWNrZWQgPSBjb3VudDsgbGFzdCA9IG5vdzsKICAgIGlmICghY291bnQpIHJldHVybjsKICAgIHNhbXBsZXMucHVzaChyYXRlKTsKICAgIGlmIChzYW1wbGVzLmxlbmd0aCA+IDgwKSBzYW1wbGVzLnNoaWZ0KCk7CiAgICAkKCJzcGVlZCIpLnRleHRDb250ZW50ID0gYCR7cmF0ZS50b0ZpeGVkKDEpfSB0b2svc2A7CiAgICBkcmF3VHJhY2UoKTsKICB9LCA0MDApOwoKICB0cnkgewogICAgaWYgKCF2aWV3Lm1vZGVsKSBhd2FpdCBjaGVja0hlYWx0aCgpOwogICAgY29uc3QgbW9kZWwgPSB2aWV3Lm1vZGVsOwogICAgbXNnLm1vZGVsID0gbW9kZWw/Lm5hbWU7CiAgICBtc2cubWlkID0gbW9kZWw/LmlkOwogICAgY29uc3QgaGlzdG9yeSA9IGJ1aWxkSGlzdG9yeShjaGF0Lm1lc3NhZ2VzLCBtb2RlbCA/IG1vZGVsLnZpc2lvbiA6IHRydWUpOwogICAgaWYgKG1vZGVsICYmIG1vZGVsLnN0YXR1cyAhPT0gImxvYWRlZCIpIHNldFRpbWVvdXQoY2hlY2tIZWFsdGgsIDUwMCk7CiAgICBjb25zdCBydW4gPSB7IC4uLmNmZywgdGVtcDogZWZmVGVtcCgpIH07CiAgICBmb3IgKDs7KSB7CiAgICAgIHRyeSB7CiAgICAgICAgY29uc3QgcmVzdWx0ID0gYXdhaXQgYXNrQUkoeyBtZXNzYWdlczogaGlzdG9yeSwgY2ZnOiBydW4sIG1vZGVsOiBtb2RlbD8uaWQsIHNpZ25hbDogY3RsLnNpZ25hbCwgb25UZXh0OiBwdXNoKCJjb250ZW50IiksIG9uVGhpbms6IHB1c2goInJlYXNvbmluZyIpIH0pOwogICAgICAgIGlmIChyZXN1bHQ/LnRwcykgbXNnLnRwcyA9IHJlc3VsdC50cHM7CiAgICAgICAgYnJlYWs7CiAgICAgIH0gY2F0Y2ggKGUpIHsKICAgICAgICBpZiAoZS5jb2RlICE9PSAiY3R4IiB8fCBoaXN0b3J5Lmxlbmd0aCA8PSAyKSB0aHJvdyBlOwogICAgICAgIGhpc3Rvcnkuc3BsaWNlKDEsIDIpOwogICAgICAgIG5vdGlmeSgi4LiV4Lix4LiU4LiC4LmJ4Lit4LiE4Lin4Liy4Lih4LmA4LiB4LmI4Liy4Lit4Lit4LiB4LmD4Lir4LmJ4Lie4Lit4LiU4Li14LiB4Lix4Lia4LiE4Lin4Liy4Lih4LiI4Liz4LmC4Lih4LmA4LiU4LilIik7CiAgICAgIH0KICAgIH0KICB9IGNhdGNoIChlKSB7CiAgICBpZiAoZS5uYW1lICE9PSAiQWJvcnRFcnJvciIpIG1zZy5lcnJvciA9IGUubWVzc2FnZTsKICB9IGZpbmFsbHkgewogICAgY2xlYXJJbnRlcnZhbChtZXRlcik7CiAgICBjYW5jZWxBbmltYXRpb25GcmFtZShmcmFtZSk7CiAgICBlbC5jbGFzc0xpc3QucmVtb3ZlKCJsaXZlIik7CiAgICBpZiAoY29udHJvbGxlciA9PT0gY3RsKSB7IGNvbnRyb2xsZXIgPSBudWxsOyBzZXRCdXN5KGZhbHNlKTsgfQogICAgaWYgKG1zZy50cHMpIHsgJCgic3BlZWQiKS50ZXh0Q29udGVudCA9IGAke21zZy50cHMudG9GaXhlZCgxKX0gdG9rL3NgOyByZWNvcmRTcGVlZChtc2cubWlkLCBtc2cudHBzKTsgfQogICAgaWYgKCFtc2cuY29udGVudCAmJiAhbXNnLmVycm9yKSBtc2cuZXJyb3IgPSBjdGwuc2lnbmFsLmFib3J0ZWQgPyAi4Lir4Lii4Li44LiU4LiB4LmI4Lit4LiZ4LmE4LiU4LmJ4LiE4Liz4LiV4Lit4LiaIiA6ICJBSSDguYTguKHguYjguYTguJTguYnguKrguYjguIfguILguYnguK3guITguKfguLLguKHguIHguKXguLHguJrguKHguLIiOwogICAgaWYgKGVsLmlzQ29ubmVjdGVkKSB7CiAgICAgIGZpbGxBc3Npc3RhbnQoZWwsIG1zZywgdHJ1ZSwgZmFsc2UpOwogICAgICBpZiAoc3RpY2spIHRvRW5kKCk7CiAgICB9CiAgICB0b3VjaChjaGF0KTsKICAgIHBlcnNpc3QoKTsKICAgIHJlbmRlckNoYXRzKCk7CiAgICBjaGVja0hlYWx0aCgpOwogIH0KfQoKZnVuY3Rpb24gc2VuZCh0ZXh0KSB7CiAgdGV4dCA9IHRleHQudHJpbSgpOwogIGlmICgoIXRleHQgJiYgIXBlbmRpbmcubGVuZ3RoKSB8fCByZWFkaW5nKSByZXR1cm47CiAgaWYgKHR5cGVvZiB3aW5kb3cuX19sYXNIYW5kbGVTbGFzaCA9PT0gImZ1bmN0aW9uIiAmJiB3aW5kb3cuX19sYXNIYW5kbGVTbGFzaCh0ZXh0KSkgewogICAgJCgiaW5wdXQiKS52YWx1ZSA9ICIiOyBncm93KCk7IHJldHVybjsKICB9CiAgaWYgKGNvbnRyb2xsZXIpIHsKICAgIHdpbmRvdy5fX2xhc1F1ZXVlID0gd2luZG93Ll9fbGFzUXVldWUgfHwgW107CiAgICB3aW5kb3cuX19sYXNRdWV1ZS5wdXNoKHsgdGV4dCwgZmlsZXM6IHBlbmRpbmcuc2xpY2UoKSB9KTsKICAgIHBlbmRpbmcgPSBbXTsgcmVuZGVyUGVuZGluZygpOyAkKCJpbnB1dCIpLnZhbHVlID0gIiI7IGdyb3coKTsKICAgIGlmICh0eXBlb2Ygd2luZG93Ll9fbGFzVXBkYXRlUXVldWUgPT09ICJmdW5jdGlvbiIpIHdpbmRvdy5fX2xhc1VwZGF0ZVF1ZXVlKCk7CiAgICBub3RpZnkoYOC5gOC4guC5ieC4suC4hOC4tOC4p+C5geC4peC5ieC4pyAoJHt3aW5kb3cuX19sYXNRdWV1ZS5sZW5ndGh9KSDigJQg4LiI4Liw4Liq4LmI4LiH4LiV4LmI4Lit4LiX4Lix4LiZ4LiX4Li14LiX4Li14LmI4LiV4Lit4Lia4LmA4Liq4Lij4LmH4LiIYCk7CiAgICByZXR1cm47CiAgfQogIGlmICghY2hhdHMuaW5jbHVkZXMoY3VycmVudCkpIGNoYXRzLnVuc2hpZnQoY3VycmVudCk7CiAgaWYgKCFjdXJyZW50Lm1lc3NhZ2VzLmxlbmd0aCkgY3VycmVudC50aXRsZSA9ICh0ZXh0IHx8IHBlbmRpbmdbMF0ubmFtZSkuc2xpY2UoMCwgNDApOwogIGNvbnN0IG1lc3NhZ2UgPSB7IHJvbGU6ICJ1c2VyIiwgY29udGVudDogdGV4dCB9OwogIGlmIChwZW5kaW5nLmxlbmd0aCkgbWVzc2FnZS5maWxlcyA9IHBlbmRpbmc7CiAgcGVuZGluZyA9IFtdOwogIHJlbmRlclBlbmRpbmcoKTsKICBjdXJyZW50Lm1lc3NhZ2VzLnB1c2gobWVzc2FnZSk7CiAgdG91Y2goY3VycmVudCk7CiAgcGVyc2lzdCgpOwogICQoImlucHV0IikudmFsdWUgPSAiIjsKICBncm93KCk7CiAgaWYgKGN1cnJlbnQubWVzc2FnZXMubGVuZ3RoID09PSAxKSByZW5kZXIoKTsKICBlbHNlIHsgJCgiY29sIikuYXBwZW5kKG1lc3NhZ2VFbChtZXNzYWdlLCBjdXJyZW50Lm1lc3NhZ2VzLmxlbmd0aCAtIDEpKTsgcmVuZGVyQ2hhdHMoKTsgfQogIGdlbmVyYXRlKCk7Cn0KCmFzeW5jIGZ1bmN0aW9uIGNvcHkodGV4dCwgYnV0dG9uKSB7CiAgY29uc3QgbGFiZWwgPSBidXR0b24ucXVlcnlTZWxlY3Rvcigic3BhbiIpIHx8IGJ1dHRvbjsKICBsYWJlbC5kYXRhc2V0LnRleHQgfHw9IGxhYmVsLnRleHRDb250ZW50OwogIHRyeSB7CiAgICBhd2FpdCBuYXZpZ2F0b3IuY2xpcGJvYXJkLndyaXRlVGV4dCh0ZXh0KTsKICB9IGNhdGNoIHsKICAgIGNvbnN0IHQgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJ0ZXh0YXJlYSIpOwogICAgdC52YWx1ZSA9IHRleHQ7IGRvY3VtZW50LmJvZHkuYXBwZW5kKHQpOyB0LnNlbGVjdCgpOwogICAgY29uc3Qgb2sgPSBkb2N1bWVudC5leGVjQ29tbWFuZCgiY29weSIpOwogICAgdC5yZW1vdmUoKTsKICAgIGlmICghb2spIHJldHVybiBub3RpZnkoIuC4hOC4seC4lOC4peC4reC4geC5hOC4oeC5iOC5hOC4lOC5iSDguKXguK3guIfguIHguJTguITguYnguLLguIfguYHguKXguYnguKfguYDguKXguLfguK3guIHguILguYnguK3guITguKfguLLguKEiLCB0cnVlKTsKICB9CiAgaWYgKGxhYmVsID09PSBidXR0b24pIHJldHVybiBub3RpZnkoIuC4hOC4seC4lOC4peC4reC4geC5geC4peC5ieC4pyIpOwogIGxhYmVsLnRleHRDb250ZW50ID0gIuC4hOC4seC4lOC4peC4reC4geC5geC4peC5ieC4pyI7CiAgYnV0dG9uLmNsYXNzTGlzdC5hZGQoImRvbmUiKTsKICBzZXRUaW1lb3V0KCgpID0+IHsgbGFiZWwudGV4dENvbnRlbnQgPSBsYWJlbC5kYXRhc2V0LnRleHQ7IGJ1dHRvbi5jbGFzc0xpc3QucmVtb3ZlKCJkb25lIik7IH0sIDE1MDApOwp9CgpmdW5jdGlvbiBncm93KCkgewogIGNvbnN0IHQgPSAkKCJpbnB1dCIpOwogIHQuc3R5bGUuaGVpZ2h0ID0gImF1dG8iOwogIHQuc3R5bGUuaGVpZ2h0ID0gdC5zY3JvbGxIZWlnaHQgKyAicHgiOwp9CmZ1bmN0aW9uIHN3aXRjaFRvKGNoYXQpIHsKICBjb250cm9sbGVyPy5hYm9ydCgpOwogIGNvbnRyb2xsZXIgPSBudWxsOwogIHNldEJ1c3koZmFsc2UpOwogIGN1cnJlbnQgPSBjaGF0OwogIGRvY3VtZW50LmJvZHkuY2xhc3NMaXN0LnJlbW92ZSgibmF2Iik7CiAgcmVuZGVyKCk7Cn0KCi8qIC0tLS0tLS0tLS0g4LiY4Li14Lih4LmB4Lil4Liw4Lir4LiZ4LmJ4Liy4LiV4LiyIC0tLS0tLS0tLS0gKi8KY29uc3QgZGFya1F1ZXJ5ID0gbWF0Y2hNZWRpYSgiKHByZWZlcnMtY29sb3Itc2NoZW1lOiBkYXJrKSIpOwpmdW5jdGlvbiBhcHBseUxvb2soYyA9IGNmZykgewogIGNvbnN0IHJvb3QgPSBkb2N1bWVudC5kb2N1bWVudEVsZW1lbnQ7CiAgY29uc3QgdGhlbWUgPSBjLnRoZW1lID09PSAiYXV0byIgPyAoZGFya1F1ZXJ5Lm1hdGNoZXMgPyAiZGFyayIgOiAibGlnaHQiKSA6IGMudGhlbWU7CiAgcm9vdC5kYXRhc2V0LnRoZW1lID0gdGhlbWU7CiAgcm9vdC5kYXRhc2V0LmFjY2VudCA9IGMuYWNjZW50OwogIHJvb3QuZGF0YXNldC5yZWR1Y2UgPSBTdHJpbmcoISFjLnJlZHVjZSk7CiAgcm9vdC5zdHlsZS5zZXRQcm9wZXJ0eSgiLS1mcyIsIGMuZm9udCk7CiAgZG9jdW1lbnQucXVlcnlTZWxlY3RvcignbWV0YVtuYW1lPSJ0aGVtZS1jb2xvciJdJykuY29udGVudCA9IHRoZW1lID09PSAibGlnaHQiID8gIiNmNmY0ZmYiIDogIiMxNTEwMmIiOwogIGRyYXdUcmFjZSgpOwp9CmRhcmtRdWVyeS5hZGRFdmVudExpc3RlbmVyKCJjaGFuZ2UiLCAoKSA9PiB7IGlmIChjZmcudGhlbWUgPT09ICJhdXRvIikgYXBwbHlMb29rKCk7IH0pOwpsZXQgc2JGaWxlcyA9IFtdLCB2aWV3aW5nID0gbnVsbCwgcnVuU2VxID0gMDsKY29uc3QgUlVOX0xBQkVMID0geyBweTogIlB5dGhvbiIsIGpzOiAiSmF2YVNjcmlwdCIsIHNoOiAiQmFzaCIsIGM6ICJDIiwgY3BwOiAiQysrIiB9Owpjb25zdCBydW5LaW5kT2YgPSBuYW1lID0+IHsgY29uc3QgZSA9IG5hbWUuc3BsaXQoIi4iKS5wb3AoKS50b0xvd2VyQ2FzZSgpOyByZXR1cm4gT2JqZWN0Lmhhc093bihSVU5LSU5ELCBlKSA/IFJVTktJTkRbZV0gOiAiIjsgfTsKY29uc3QgZmlsZUljb24gPSBuYW1lID0+IC9cLihwbmd8anBlP2d8Z2lmfHdlYnB8c3ZnfGJtcCkkL2kudGVzdChuYW1lKSA/ICJpbWFnZSIgOiBydW5LaW5kT2YobmFtZSkgfHwgL1wuKGh0bWw/fGNzc3xqc29ufHRzfGphdmF8cnN8Z298bHVhfHNxbHx5YT9tbCkkL2kudGVzdChuYW1lKSA/ICJjb2RlIiA6ICJmaWxlIjsKCi8qIC0tLS0tLS0tLS0g4Liq4LiW4Liy4LiZ4LiwIHNhbmRib3ggLS0tLS0tLS0tLSAqLwpmdW5jdGlvbiB1cGRhdGVTYigpIHsKICAkKCJzYkRvdCIpLmNsYXNzTGlzdC50b2dnbGUoIm9rIiwgU0IucmVhZHkpOwogIGNvbnN0IG9rID0gU0IucmVhZHk7CiAgY29uc3QgbGFuZ3MgPSBvayA/IE9iamVjdC5lbnRyaWVzKFNCLmluZm8ucnVudGltZXMpLmZpbHRlcigoWywgdl0pID0+IHYpLm1hcCgoW2tdKSA9PiBSVU5fTEFCRUxba10gfHwgaykuam9pbigiIMK3ICIpIDogIiI7CiAgJCgid3NTdGF0ZSIpLmlubmVySFRNTCA9IGA8aSBjbGFzcz0iZG90ICR7b2sgPyAib2siIDogU0Iuc3RhdGUgPT09ICJsb2NrZWQiID8gIndhaXQiIDogIiJ9Ij48L2k+PHNwYW4+JHtvayA/IGDguYDguIrguLfguYjguK3guKHguYHguKXguYnguKcgwrcg4Lij4Lix4LiZ4LmE4LiU4LmJOiAke2VzYyhsYW5ncyl9YCA6IGVzYyhTQi5yZWFzb24gfHwgIuC4geC4s+C4peC4seC4h+C4leC4o+C4p+C4iCIpfTwvc3Bhbj5gOwogICQoInBpY2tXb3JrIikuZGlzYWJsZWQgPSBmYWxzZTsKICBjb25zdCBuID0gc2JGaWxlcy5sZW5ndGg7CiAgJCgid3NCYWRnZSIpLmhpZGRlbiA9ICFvayB8fCAhbjsKICAkKCJ3c0JhZGdlIikudGV4dENvbnRlbnQgPSBuID4gOTkgPyAiOTkrIiA6IG47Cn0KYXN5bmMgZnVuY3Rpb24gcmVmcmVzaFNhbmRib3goKSB7CiAgYXdhaXQgU0IuY2hlY2soKTsKICBpZiAoU0IucmVhZHkpIGF3YWl0IGxvYWRGaWxlcygpOyBlbHNlIHsgc2JGaWxlcyA9IFtdOyByZW5kZXJGaWxlcygpOyB9CiAgdXBkYXRlU2IoKTsKfQphc3luYyBmdW5jdGlvbiBsb2FkRmlsZXMoKSB7CiAgdHJ5IHsgc2JGaWxlcyA9IGF3YWl0IFNCLmZpbGVzKCk7IH0gY2F0Y2ggKGUpIHsgc2JGaWxlcyA9IFtdOyBub3RpZnkoZS5tZXNzYWdlLCB0cnVlKTsgYXdhaXQgU0IuY2hlY2soKTsgfQogIHJlbmRlckZpbGVzKCk7CiAgdXBkYXRlU2IoKTsKfQpmdW5jdGlvbiByZW5kZXJGaWxlcygpIHsKICBjb25zdCBsaXN0ID0gJCgid3NMaXN0Iik7CiAgaWYgKCFTQi5yZWFkeSkgeyBsaXN0LmlubmVySFRNTCA9IGA8bGkgY2xhc3M9Im5vbmUiPiR7ZXNjKFNCLnJlYXNvbiB8fCAi4Lii4Lix4LiH4LmE4Lih4LmI4LmE4LiU4LmJ4LmA4LiK4Li34LmI4Lit4LihIHNhbmRib3giKX08L2xpPmA7IHJldHVybjsgfQogIGlmICghc2JGaWxlcy5sZW5ndGgpIHsgbGlzdC5pbm5lckhUTUwgPSBgPGxpIGNsYXNzPSJub25lIj7guKLguLHguIfguYTguKHguYjguKHguLXguYTguJ/guKXguYwg4LmD4Lir4LmJIEFJIOC5gOC4guC4teC4ouC4meC5guC4hOC5ieC4lOC5geC4peC5ieC4p+C4geC4lCAi4LmA4LiB4LmH4Lia4LmA4LiC4LmJ4LiyIHdvcmtzcGFjZSIg4Lir4Lij4Li34Lit4Lit4Lix4Lib4LmC4Lir4Lil4LiU4LmE4Lif4Lil4LmM4LmA4LiC4LmJ4Liy4Lih4LiyPC9saT5gOyByZXR1cm47IH0KICBsaXN0LmlubmVySFRNTCA9IHNiRmlsZXMubWFwKGYgPT4gewogICAgY29uc3QgayA9IHJ1bktpbmRPZihmLnBhdGgpLCBwID0gZXNjKGYucGF0aCk7CiAgICByZXR1cm4gYDxsaSBkYXRhLXBhdGg9IiR7cH0iPjxzcGFuIGNsYXNzPSJmaSI+JHtpY29uKGZpbGVJY29uKGYucGF0aCkpfTwvc3Bhbj48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9Im5tIiBkYXRhLXc9InZpZXciPjxiPiR7cH08L2I+PHNtYWxsPiR7Zm10U2l6ZShmLnNpemUpfTwvc21hbGw+PC9idXR0b24+CiAgICAgIDxzcGFuIGNsYXNzPSJhY3RzIj4ke2sgJiYgU0IuY2FuKGspID8gYDxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLXc9InJ1biIgYXJpYS1sYWJlbD0i4Lij4Lix4LiZIiB0aXRsZT0i4Lij4Lix4LiZIj4ke2ljb24oInBsYXkiKX08L2J1dHRvbj5gIDogIiJ9PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdz0iYXNrIiBhcmlhLWxhYmVsPSLguKrguYjguIfguYPguKvguYkgQUkg4Lit4LmI4Liy4LiZIiB0aXRsZT0i4Liq4LmI4LiH4LmD4Lir4LmJIEFJIOC4reC5iOC4suC4mSI+JHtpY29uKCJjaGF0Iil9PC9idXR0b24+PGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtdz0iZG93biIgYXJpYS1sYWJlbD0i4LiU4Liy4Lin4LiZ4LmM4LmC4Lir4Lil4LiUIiB0aXRsZT0i4LiU4Liy4Lin4LiZ4LmM4LmC4Lir4Lil4LiUIj4ke2ljb24oImRvd24iKX08L2J1dHRvbj48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgY2xhc3M9ImRlbCIgZGF0YS13PSJkZWwiIGFyaWEtbGFiZWw9IuC4peC4miIgdGl0bGU9IuC4peC4miI+JHtpY29uKCJ0cmFzaCIpfTwvYnV0dG9uPjwvc3Bhbj48L2xpPmA7CiAgfSkuam9pbigiIik7Cn0KZnVuY3Rpb24gb3BlbldvcmtzcGFjZShvcGVuKSB7CiAgZG9jdW1lbnQuYm9keS5jbGFzc0xpc3QudG9nZ2xlKCJ3c29wZW4iLCBvcGVuKTsKICBpZiAob3BlbikgeyBkb2N1bWVudC5ib2R5LmNsYXNzTGlzdC5yZW1vdmUoIm5hdiIpOyByZWZyZXNoU2FuZGJveCgpOyB9Cn0KCi8qIC0tLS0tLS0tLS0g4LmE4Lif4Lil4LmM4LmD4LiZIHdvcmtzcGFjZSAtLS0tLS0tLS0tICovCmFzeW5jIGZ1bmN0aW9uIG5lZWRTYW5kYm94KCkgewogIGlmIChTQi5yZWFkeSkgcmV0dXJuIHRydWU7CiAgYXdhaXQgU0IuY2hlY2soKTsKICB1cGRhdGVTYigpOwogIGlmICghU0IucmVhZHkpIG5vdGlmeShTQi5yZWFzb24gfHwgIuC4ouC4seC4h+C5hOC4oeC5iOC5hOC4lOC5ieC5gOC4iuC4t+C5iOC4reC4oSBzYW5kYm94IiwgdHJ1ZSk7CiAgcmV0dXJuIFNCLnJlYWR5Owp9CmFzeW5jIGZ1bmN0aW9uIHVwbG9hZFRvV29ya3NwYWNlKGZpbGVzKSB7CiAgaWYgKCEoYXdhaXQgbmVlZFNhbmRib3goKSkpIHJldHVybjsKICBsZXQgZG9uZSA9IDA7CiAgZm9yIChjb25zdCBmIG9mIGZpbGVzKSB7CiAgICBpZiAoZi5zaXplID4gKFNCLmluZm8/Lm1heFVwbG9hZCB8fCA2LjRlNykpIHsgbm90aWZ5KGAke2YubmFtZX0g4LmD4Lir4LiN4LmI4LmA4LiB4Li04LiZ4LmE4LibYCwgdHJ1ZSk7IGNvbnRpbnVlOyB9CiAgICB0cnkgeyBhd2FpdCBTQi5wdXQoc2FmZU5hbWUoZi5uYW1lKSwgZik7IGRvbmUrKzsgfSBjYXRjaCAoZSkgeyBub3RpZnkoZS5tZXNzYWdlLCB0cnVlKTsgfQogIH0KICBpZiAoZG9uZSkgbm90aWZ5KGDguK3guLHguJvguYLguKvguKXguJQgJHtkb25lfSDguYTguJ/guKXguYzguYDguILguYnguLIgd29ya3NwYWNlIOC5geC4peC5ieC4p2ApOwogIGF3YWl0IGxvYWRGaWxlcygpOwogIGlmIChkb25lKSBvcGVuV29ya3NwYWNlKHRydWUpOwp9CmFzeW5jIGZ1bmN0aW9uIHB1dFRleHQobmFtZSwgdGV4dCkgewogIGNvbnN0IHJlcyA9IGF3YWl0IFNCLnB1dChuYW1lLCBuZXcgQmxvYihbdGV4dF0sIHsgdHlwZTogInRleHQvcGxhaW4iIH0pKTsKICByZXR1cm4gcmVzLnBhdGg7Cn0KYXN5bmMgZnVuY3Rpb24gc2F2ZVRvV29ya3NwYWNlKGl0ZW1zKSB7CiAgaWYgKCEoYXdhaXQgbmVlZFNhbmRib3goKSkpIHJldHVybjsKICB0cnkgewogICAgZm9yIChjb25zdCBpdCBvZiBpdGVtcykgYXdhaXQgcHV0VGV4dChpdC5uYW1lLCBpdC5jb2RlKTsKICAgIG5vdGlmeShpdGVtcy5sZW5ndGggPT09IDEgPyBg4LmA4LiB4LmH4LiaICR7aXRlbXNbMF0ubmFtZX0g4LmA4LiC4LmJ4LiyIHdvcmtzcGFjZSDguYHguKXguYnguKdgIDogYOC5gOC4geC5h+C4miAke2l0ZW1zLmxlbmd0aH0g4LmE4Lif4Lil4LmM4LmA4LiC4LmJ4LiyIHdvcmtzcGFjZSDguYHguKXguYnguKdgKTsKICAgIGF3YWl0IGxvYWRGaWxlcygpOwogIH0gY2F0Y2ggKGUpIHsgbm90aWZ5KGUubWVzc2FnZSwgdHJ1ZSk7IH0KfQphc3luYyBmdW5jdGlvbiBhdHRhY2hGcm9tV29ya3NwYWNlKHBhdGgpIHsKICB0cnkgewogICAgY29uc3QgYmxvYiA9IGF3YWl0IFNCLmdldChwYXRoKTsKICAgIGlmIChibG9iLnR5cGUuc3RhcnRzV2l0aCgiaW1hZ2UvIikpIHsKICAgICAgaWYgKGJsb2Iuc2l6ZSA+IE1BWF9JTUFHRSkgdGhyb3cgbmV3IEVycm9yKGAke3BhdGh9IOC5g+C4q+C4jeC5iOC5gOC4geC4tOC4mSA4IE1CYCk7CiAgICAgIHBlbmRpbmcucHVzaCh7IG5hbWU6IHBhdGgsIGltYWdlOiB0cnVlLCBkYXRhOiBhd2FpdCByZWFkRGF0YVVybChibG9iKSB9KTsKICAgIH0gZWxzZSBwZW5kaW5nLnB1c2goeyBuYW1lOiBwYXRoLCB0ZXh0OiBkZWNvZGVUZXh0KG5ldyBVaW50OEFycmF5KGF3YWl0IGJsb2IuYXJyYXlCdWZmZXIoKSksIHBhdGgpIH0pOwogICAgcmVuZGVyUGVuZGluZygpOwogICAgbm90aWZ5KGDguYHguJnguJogJHtwYXRofSDguYPguKvguYkgQUkg4LmB4Lil4LmJ4LinYCk7CiAgICAkKCJ2aWV3ZXIiKS5vcGVuICYmICQoInZpZXdlciIpLmNsb3NlKCk7CiAgICBkb2N1bWVudC5ib2R5LmNsYXNzTGlzdC5yZW1vdmUoIndzb3BlbiIpOwogIH0gY2F0Y2ggKGUpIHsgbm90aWZ5KGUubWVzc2FnZSwgdHJ1ZSk7IH0KfQphc3luYyBmdW5jdGlvbiBkb3dubG9hZEZyb21Xb3Jrc3BhY2UocGF0aCkgewogIHRyeSB7IGRvd25sb2FkQmxvYihwYXRoLnNwbGl0KCIvIikucG9wKCksIGF3YWl0IFNCLmdldChwYXRoKSk7IH0gY2F0Y2ggKGUpIHsgbm90aWZ5KGUubWVzc2FnZSwgdHJ1ZSk7IH0KfQphc3luYyBmdW5jdGlvbiB6aXBXb3Jrc3BhY2UoKSB7CiAgaWYgKCFzYkZpbGVzLmxlbmd0aCkgcmV0dXJuIG5vdGlmeSgi4Lii4Lix4LiH4LmE4Lih4LmI4Lih4Li14LmE4Lif4Lil4LmMIik7CiAgdHJ5IHsKICAgIGNvbnN0IGZpbGVzID0gW107CiAgICBmb3IgKGNvbnN0IGYgb2Ygc2JGaWxlcykgZmlsZXMucHVzaCh7IG5hbWU6IGYucGF0aCwgZGF0YTogbmV3IFVpbnQ4QXJyYXkoYXdhaXQgKGF3YWl0IFNCLmdldChmLnBhdGgpKS5hcnJheUJ1ZmZlcigpKSB9KTsKICAgIGRvd25sb2FkQmxvYigid29ya3NwYWNlLnppcCIsIG1ha2VaaXAoZmlsZXMpKTsKICB9IGNhdGNoIChlKSB7IG5vdGlmeShlLm1lc3NhZ2UsIHRydWUpOyB9Cn0KYXN5bmMgZnVuY3Rpb24gb3BlblZpZXdlcihwYXRoKSB7CiAgdHJ5IHsKICAgIGNvbnN0IGJsb2IgPSBhd2FpdCBTQi5nZXQocGF0aCk7CiAgICB2aWV3aW5nID0geyBwYXRoLCBibG9iIH07CiAgICAkKCJ2aWV3TmFtZSIpLnRleHRDb250ZW50ID0gcGF0aDsKICAgIGNvbnN0IGJvZHkgPSAkKCJ2aWV3Qm9keSIpOwogICAgaWYgKGJsb2IudHlwZS5zdGFydHNXaXRoKCJpbWFnZS8iKSkgewogICAgICBjb25zdCBpbWcgPSBuZXcgSW1hZ2UoKTsKICAgICAgaW1nLmFsdCA9IHBhdGg7CiAgICAgIGltZy5zcmMgPSBVUkwuY3JlYXRlT2JqZWN0VVJMKGJsb2IpOwogICAgICBib2R5LnJlcGxhY2VDaGlsZHJlbihpbWcpOwogICAgfSBlbHNlIHsKICAgICAgY29uc3QgYnl0ZXMgPSBuZXcgVWludDhBcnJheShhd2FpdCBibG9iLmFycmF5QnVmZmVyKCkpOwogICAgICBib2R5LnRleHRDb250ZW50ID0gYnl0ZXMuc3ViYXJyYXkoMCwgODAwMCkuaW5jbHVkZXMoMCkgPyAi4LmE4Lif4Lil4LmM4LiZ4Li14LmJ4LmE4Lih4LmI4LmD4LiK4LmI4LiC4LmJ4Lit4LiE4Lin4Liy4LihIOC4geC4lOC4lOC4suC4p+C4meC5jOC5guC4q+C4peC4lOC5gOC4nuC4t+C5iOC4reC5gOC4m+C4tOC4lOC5g+C4meC5geC4reC4m+C4reC4t+C5iOC4mSIKICAgICAgICA6IG5ldyBUZXh0RGVjb2RlcigpLmRlY29kZShieXRlcy5zdWJhcnJheSgwLCA0MDAwMDApKSArIChieXRlcy5sZW5ndGggPiA0MDAwMDAgPyAiXG7igKYgKOC5geC4quC4lOC4h+C5gOC4ieC4nuC4suC4sOC4quC5iOC4p+C4meC4leC5ieC4mSkiIDogIiIpOwogICAgfQogICAgaWYgKCEkKCJ2aWV3ZXIiKS5vcGVuKSAkKCJ2aWV3ZXIiKS5zaG93TW9kYWwoKTsKICB9IGNhdGNoIChlKSB7IG5vdGlmeShlLm1lc3NhZ2UsIHRydWUpOyB9Cn0KZnVuY3Rpb24gb3BlblByZXZpZXcobmFtZSwgY29kZSkgewogIGNvbnN0IGRvYyA9IC9eXHMqPHN2Zy9pLnRlc3QoY29kZSkgPyBgPCFkb2N0eXBlIGh0bWw+PG1ldGEgY2hhcnNldD0idXRmLTgiPjxib2R5IHN0eWxlPSJtYXJnaW46MDtkaXNwbGF5OmdyaWQ7cGxhY2UtaXRlbXM6Y2VudGVyO21pbi1oZWlnaHQ6MTAwdmg7YmFja2dyb3VuZDojZmZmIj4ke2NvZGV9YCA6IGNvZGU7CiAgJCgicHJldmlld05hbWUiKS50ZXh0Q29udGVudCA9IG5hbWU7CiAgJCgiZnJhbWUiKS5zcmNkb2MgPSBkb2M7CiAgJCgicHJldmlldyIpLnNob3dNb2RhbCgpOwp9CgovKiAtLS0tLS0tLS0tIOC4o+C4seC4meC5guC4hOC5ieC4lCAtLS0tLS0tLS0tICovCmNvbnN0IGNsaXAgPSAodGV4dCwgbikgPT4gdGV4dC5sZW5ndGggPiBuID8gIuKApiIgKyB0ZXh0LnNsaWNlKC1uKSA6IHRleHQ7CmZ1bmN0aW9uIHJ1blBhbmVsKHJlYykgewogIGNvbnN0IGVsID0gZG9jdW1lbnQuY3JlYXRlRWxlbWVudCgiZGl2Iik7CiAgZWwuY2xhc3NOYW1lID0gInJ1bi1vdXQiOwogIGVsLmlubmVySFRNTCA9IGA8aGVhZGVyPjwvaGVhZGVyPjxwcmU+PC9wcmU+PGRpdiBjbGFzcz0icnVuLWZpbGVzIj48L2Rpdj5gOwogIGVsLl9yZWMgPSByZWM7CiAgcGFpbnRQYW5lbChlbCwgcmVjKTsKICByZXR1cm4gZWw7Cn0KZnVuY3Rpb24gcGFpbnRQYW5lbChlbCwgcmVjKSB7CiAgY29uc3QgaGVhZCA9IGVsLnF1ZXJ5U2VsZWN0b3IoImhlYWRlciIpOwogIGNvbnN0IG9rID0gIXJlYy5ydW5uaW5nICYmIHJlYy5jb2RlID09PSAwICYmICFyZWMud2h5OwogIGNvbnN0IHN0YXR1cyA9IHJlYy5ydW5uaW5nID8gIuC4geC4s+C4peC4seC4h+C4o+C4seC4meKApiIgOiByZWMud2h5ID09PSAidGltZW91dCIgPyAi4Lir4Lih4LiU4LmA4Lin4Lil4LiyIiA6IHJlYy53aHkgPT09ICJsaW1pdCIgPyAi4Lic4Lil4Lil4Lix4Lie4LiY4LmM4Lii4Liy4Lin4LmA4LiB4Li04LiZIOC4luC4ueC4geC4leC4seC4lCIgOiByZWMud2h5ID09PSAic3RvcCIgPyAi4Lir4Lii4Li44LiU4LmB4Lil4LmJ4LinIiA6IG9rID8gIuC4quC4s+C5gOC4o+C5h+C4iCIgOiBg4Lic4Li04LiU4Lie4Lil4Liy4LiUIChleGl0ICR7cmVjLmNvZGUgPz8gIj8ifSlgOwogIGNvbnN0IGNscyA9IHJlYy5ydW5uaW5nID8gIiIgOiBvayA/ICJvayIgOiAiYmFkIjsKICBoZWFkLmlubmVySFRNTCA9IGAke3JlYy5ydW5uaW5nID8gJzxpIGNsYXNzPSJzcGluIj48L2k+JyA6ICIifTxiIGNsYXNzPSIke2Nsc30iPiR7ZXNjKHJlYy5sYWJlbCB8fCAiIil9ICR7c3RhdHVzfSR7cmVjLm1zID8gYCDCtyAkeyhyZWMubXMgLyAxMDAwKS50b0ZpeGVkKDIpfXNgIDogIiJ9PC9iPmAKICAgICsgKHJlYy5ydW5uaW5nID8gYDxidXR0b24gdHlwZT0iYnV0dG9uIiBkYXRhLXJ1bj0ic3RvcCI+JHtpY29uKCJzdG9wIil9PHNwYW4+4Lir4Lii4Li44LiUPC9zcGFuPjwvYnV0dG9uPmAKICAgICAgOiBgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtcnVuPSJhc2siPiR7aWNvbigiY2hhdCIpfTxzcGFuPuC4quC5iOC4h+C4nOC4peC5g+C4q+C5iSBBSTwvc3Bhbj48L2J1dHRvbj48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS1ydW49InJlcnVuIiBhcmlhLWxhYmVsPSLguKPguLHguJnguYPguKvguKHguYgiPiR7aWNvbigicmVkbyIpfTxzcGFuPuC4o+C4seC4meC5g+C4q+C4oeC5iDwvc3Bhbj48L2J1dHRvbj48YnV0dG9uIHR5cGU9ImJ1dHRvbiIgZGF0YS1ydW49ImNsb3NlIiBhcmlhLWxhYmVsPSLguJvguLTguJTguJzguKXguKXguLHguJ7guJjguYwiPiR7aWNvbigieCIpfTwvYnV0dG9uPmApOwogIGNvbnN0IHByZSA9IGVsLnF1ZXJ5U2VsZWN0b3IoInByZSIpOwogIHByZS5yZXBsYWNlQ2hpbGRyZW4oLi4ucmVjLmxpbmVzLm1hcChsID0+IHsgY29uc3QgcyA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoInNwYW4iKTsgaWYgKGwudCA9PT0gImUiKSBzLmNsYXNzTmFtZSA9ICJlIjsgcy50ZXh0Q29udGVudCA9IGwuZDsgcmV0dXJuIHM7IH0pKTsKICBpZiAoIXJlYy5saW5lcy5sZW5ndGgpIHByZS50ZXh0Q29udGVudCA9IHJlYy5ydW5uaW5nID8gIiIgOiAiKOC5hOC4oeC5iOC4oeC4teC4guC5ieC4reC4hOC4p+C4suC4oeC4reC4reC4geC4oeC4sikiOwogIGNvbnN0IGZpbGVzID0gKHJlYy5maWxlcyB8fCBbXSkuZmlsdGVyKGYgPT4gZiAhPT0gcmVjLm5hbWUpOwogIGVsLnF1ZXJ5U2VsZWN0b3IoIi5ydW4tZmlsZXMiKS5pbm5lckhUTUwgPSBmaWxlcy5tYXAoZiA9PiBgPGJ1dHRvbiB0eXBlPSJidXR0b24iIGRhdGEtcnVuPSJmaWxlIiBkYXRhLXBhdGg9IiR7ZXNjKGYpfSI+JHtpY29uKGZpbGVJY29uKGYpKX0ke2VzYyhmKX08L2J1dHRvbj5gKS5qb2luKCIiKTsKICBwcmUuc2Nyb2xsVG9wID0gcHJlLnNjcm9sbEhlaWdodDsKfQpmdW5jdGlvbiBhZGRPdXQocmVjLCBlbCwgdGFnLCB0ZXh0KSB7CiAgY29uc3QgbGFzdCA9IHJlYy5saW5lc1tyZWMubGluZXMubGVuZ3RoIC0gMV07CiAgY29uc3QgdXNlZCA9IHJlYy5saW5lcy5yZWR1Y2UoKG4sIGwpID0+IG4gKyBsLmQubGVuZ3RoLCAwKTsKICBpZiAodXNlZCA+IDgwMDApIHsKICAgIGlmICghcmVjLmN1dCkgeyByZWMuY3V0ID0gdHJ1ZTsgcmVjLmxpbmVzLnB1c2goeyB0OiAiZSIsIGQ6ICJcbuKApiAo4LmA4LiB4LmH4Lia4LmE4Lin4LmJ4LmD4LiZ4Lib4Lij4Liw4Lin4Lix4LiV4Li04LmA4LiJ4Lie4Liy4Liw4Liq4LmI4Lin4LiZ4LiV4LmJ4LiZKSIgfSk7IH0KICB9IGVsc2UgaWYgKGxhc3QgJiYgbGFzdC50ID09PSB0YWcpIGxhc3QuZCArPSB0ZXh0OwogIGVsc2UgcmVjLmxpbmVzLnB1c2goeyB0OiB0YWcsIGQ6IHRleHQgfSk7CiAgY29uc3QgcHJlID0gZWwucXVlcnlTZWxlY3RvcigicHJlIik7CiAgY29uc3QgbGl2ZSA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoInNwYW4iKTsKICBpZiAodGFnID09PSAiZSIpIGxpdmUuY2xhc3NOYW1lID0gImUiOwogIGxpdmUudGV4dENvbnRlbnQgPSB0ZXh0OwogIHByZS5hcHBlbmQobGl2ZSk7CiAgaWYgKHByZS5jaGlsZE5vZGVzLmxlbmd0aCA+IDIwMDApIHByZS5maXJzdENoaWxkLnJlbW92ZSgpOwogIHByZS5zY3JvbGxUb3AgPSBwcmUuc2Nyb2xsSGVpZ2h0Owp9CmZ1bmN0aW9uIGJyb3dzZXJSdW4oY29kZSwgb25PdXQsIHNpZ25hbCkgewogIHJldHVybiBuZXcgUHJvbWlzZShyZXNvbHZlID0+IHsKICAgIGNvbnN0IGlkID0gInIiICsgKytydW5TZXE7CiAgICBjb25zdCBmcmFtZSA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoImlmcmFtZSIpOwogICAgZnJhbWUuc2FuZGJveCA9ICJhbGxvdy1zY3JpcHRzIjsKICAgIGZyYW1lLmhpZGRlbiA9IHRydWU7CiAgICBjb25zdCBmbXQgPSBhID0+IGEubWFwKHYgPT4gdHlwZW9mIHYgPT09ICJzdHJpbmciID8gdiA6ICgoKSA9PiB7IHRyeSB7IHJldHVybiBKU09OLnN0cmluZ2lmeSh2LCBudWxsLCAyKSA/PyBTdHJpbmcodik7IH0gY2F0Y2ggeyByZXR1cm4gU3RyaW5nKHYpOyB9IH0pKCkpLmpvaW4oIiAiKTsKICAgIGNvbnN0IGJvb3QgPSBgY29uc3QgaWQ9JHtKU09OLnN0cmluZ2lmeShpZCl9O2NvbnN0IHNlbmQ9KHQsZCk9PnBhcmVudC5wb3N0TWVzc2FnZSh7bGFzOmlkLHQsZH0sIioiKTtjb25zdCBmbXQ9JHtmbXQudG9TdHJpbmcoKX07CiAgICAgIGZvcihjb25zdCBrIG9mIFsibG9nIiwiaW5mbyIsImRlYnVnIl0pY29uc29sZVtrXT0oLi4uYSk9PnNlbmQoIm8iLGZtdChhKSsiXFxuIik7Zm9yKGNvbnN0IGsgb2YgWyJ3YXJuIiwiZXJyb3IiXSljb25zb2xlW2tdPSguLi5hKT0+c2VuZCgiZSIsZm10KGEpKyJcXG4iKTsKICAgICAgd2luZG93LmFkZEV2ZW50TGlzdGVuZXIoInVuaGFuZGxlZHJlamVjdGlvbiIsZT0+c2VuZCgiZSIsU3RyaW5nKGUucmVhc29uJiZlLnJlYXNvbi5zdGFja3x8ZS5yZWFzb24pKyJcXG4iKSk7CiAgICAgIChhc3luYygpPT57dHJ5e2NvbnN0IEFGPU9iamVjdC5nZXRQcm90b3R5cGVPZihhc3luYyBmdW5jdGlvbigpe30pLmNvbnN0cnVjdG9yO2F3YWl0IG5ldyBBRigke0pTT04uc3RyaW5naWZ5KGNvZGUpfSkoKTtzZW5kKCJlbmQiLDApfWNhdGNoKGUpe3NlbmQoImUiLFN0cmluZyhlJiZlLnN0YWNrfHxlKSsiXFxuIik7c2VuZCgiZW5kIiwxKX19KSgpO2A7CiAgICBmcmFtZS5zcmNkb2MgPSBgPCFkb2N0eXBlIGh0bWw+PHNjcmlwdD4ke2Jvb3QucmVwbGFjZSgvPFwvc2NyaXB0L2dpLCAiPFxcL3NjcmlwdCIpfTxcL3NjcmlwdD5gOwogICAgbGV0IHRpbWVyOwogICAgY29uc3QgZG9uZSA9IChjb2RlLCB3aHkgPSAiIikgPT4gewogICAgICBjbGVhclRpbWVvdXQodGltZXIpOwogICAgICByZW1vdmVFdmVudExpc3RlbmVyKCJtZXNzYWdlIiwgb25Nc2cpOwogICAgICBzaWduYWwucmVtb3ZlRXZlbnRMaXN0ZW5lcigiYWJvcnQiLCBvbkFib3J0KTsKICAgICAgZnJhbWUucmVtb3ZlKCk7CiAgICAgIHJlc29sdmUoeyBjb2RlLCB3aHkgfSk7CiAgICB9OwogICAgY29uc3Qgb25Nc2cgPSBlID0+IHsKICAgICAgaWYgKGUuc291cmNlICE9PSBmcmFtZS5jb250ZW50V2luZG93IHx8IGUuZGF0YT8ubGFzICE9PSBpZCkgcmV0dXJuOwogICAgICBpZiAoZS5kYXRhLnQgPT09ICJlbmQiKSBkb25lKGUuZGF0YS5kKTsKICAgICAgZWxzZSBvbk91dChlLmRhdGEudCwgU3RyaW5nKGUuZGF0YS5kKSk7CiAgICB9OwogICAgY29uc3Qgb25BYm9ydCA9ICgpID0+IGRvbmUobnVsbCwgInN0b3AiKTsKICAgIGFkZEV2ZW50TGlzdGVuZXIoIm1lc3NhZ2UiLCBvbk1zZyk7CiAgICBzaWduYWwuYWRkRXZlbnRMaXN0ZW5lcigiYWJvcnQiLCBvbkFib3J0KTsKICAgIHRpbWVyID0gc2V0VGltZW91dCgoKSA9PiBkb25lKG51bGwsICJ0aW1lb3V0IiksIE1hdGgubWluKGNmZy5zYlRpbWVvdXQsIDMwKSAqIDEwMDApOwogICAgZG9jdW1lbnQuYm9keS5hcHBlbmQoZnJhbWUpOwogIH0pOwp9CmNvbnN0IHJ1bnMgPSBuZXcgTWFwKCk7CmZ1bmN0aW9uIGJveEluZGV4KGJveCkgewogIGNvbnN0IGJvZHkgPSBib3guY2xvc2VzdCgiLmJvZHkiKTsKICByZXR1cm4gWy4uLmJvZHkucXVlcnlTZWxlY3RvckFsbCgiLmNvZGUiKV0uaW5kZXhPZihib3gpOwp9CmFzeW5jIGZ1bmN0aW9uIHJ1bkJveChib3gsIHJlcnVuID0gZmFsc2UpIHsKICBpZiAoY29udHJvbGxlcikgcmV0dXJuIG5vdGlmeSgi4Lij4LitIEFJIOC4leC4reC4muC4iOC4muC4geC5iOC4reC4mSDguYHguKXguYnguKfguITguYjguK3guKLguKPguLHguJkiLCB0cnVlKTsKICBjb25zdCBraW5kID0gYm94LmRhdGFzZXQucnVuLCBuYW1lID0gYm94LmRhdGFzZXQubmFtZTsKICBjb25zdCBjb2RlID0gYm94LnF1ZXJ5U2VsZWN0b3IoImNvZGUiKS50ZXh0Q29udGVudDsKICBjb25zdCBtc2dFbCA9IGJveC5jbG9zZXN0KCIubXNnIiksIG0gPSBjdXJyZW50Lm1lc3NhZ2VzW21zZ0VsLmRhdGFzZXQuaV07CiAgaWYgKCFTQi5yZWFkeSkgYXdhaXQgU0IuY2hlY2soKTsKICBjb25zdCByZW1vdGUgPSBTQi5jYW4oa2luZCk7CiAgaWYgKCFyZW1vdGUgJiYga2luZCAhPT0gImpzIikgewogICAgdXBkYXRlU2IoKTsKICAgIHJldHVybiBub3RpZnkoU0IucmVhZHkgPyBg4Lii4Lix4LiH4LmE4Lih4LmI4LmE4LiU4LmJ4LiV4Li04LiU4LiV4Lix4LmJ4LiH4LiV4Lix4Lin4Lij4Lix4LiZICR7UlVOX0xBQkVMW2tpbmRdIHx8IGtpbmR9IChwa2cgaW5zdGFsbCAuLi4pYCA6IFNCLnJlYXNvbiB8fCAi4Lii4Lix4LiH4LmE4Lih4LmI4LmE4LiU4LmJ4LmA4LiK4Li34LmI4Lit4LihIHNhbmRib3giLCB0cnVlKTsKICB9CiAgbGV0IHBhbmVsID0gYm94Lm5leHRFbGVtZW50U2libGluZz8uY2xhc3NMaXN0LmNvbnRhaW5zKCJydW4tb3V0IikgPyBib3gubmV4dEVsZW1lbnRTaWJsaW5nIDogbnVsbDsKICBjb25zdCBrZXkgPSBgJHtjdXJyZW50LmlkfToke21zZ0VsLmRhdGFzZXQuaX06JHtib3hJbmRleChib3gpfWA7CiAgaWYgKHJ1bnMuZ2V0KGtleSkpIHJldHVybjsKICBjb25zdCByZWMgPSB7IGxpbmVzOiBbXSwgY29kZTogbnVsbCwgbXM6IDAsIHdoeTogIiIsIGZpbGVzOiBbXSwgcnVubmluZzogdHJ1ZSwgbGFiZWw6IHJlbW90ZSA/ICIiIDogIijguYPguJnguYDguJrguKPguLLguKfguYzguYDguIvguK3guKPguYwpIiwgbmFtZSB9OwogIGlmIChwYW5lbCkgcGFuZWwucmVtb3ZlKCk7CiAgcGFuZWwgPSBydW5QYW5lbChyZWMpOwogIGJveC5hZnRlcihwYW5lbCk7CiAgY29uc3QgY3RsID0gbmV3IEFib3J0Q29udHJvbGxlcigpOwogIHJ1bnMuc2V0KGtleSwgY3RsKTsKICBwYW5lbC5kYXRhc2V0LmtleSA9IGtleTsKICBjb25zdCB0MCA9IHBlcmZvcm1hbmNlLm5vdygpOwogIGNvbnN0IG91dCA9ICh0YWcsIHRleHQpID0+IGFkZE91dChyZWMsIHBhbmVsLCB0YWcsIHRleHQpOwogIHRyeSB7CiAgICBpZiAocmVtb3RlKSB7CiAgICAgIGF3YWl0IFNCLnJ1bih7IGxhbmc6IGtpbmQsIGNvZGUsIG5hbWUsIHRpbWVvdXQ6IGNmZy5zYlRpbWVvdXQgfSwgZXYgPT4gewogICAgICAgIGlmIChldi50ID09PSAibyIgfHwgZXYudCA9PT0gImUiKSBvdXQoZXYudCwgZXYuZCk7CiAgICAgICAgZWxzZSBpZiAoZXYudCA9PT0gImVuZCIpIE9iamVjdC5hc3NpZ24ocmVjLCB7IGNvZGU6IGV2LmNvZGUsIHdoeTogZXYud2h5IHx8ICIiLCBtczogZXYubXMsIGZpbGVzOiBldi5maWxlcyB8fCBbXSB9KTsKICAgICAgfSwgY3RsLnNpZ25hbCk7CiAgICAgIGlmIChyZWMuY29kZSA9PT0gbnVsbCAmJiAhcmVjLndoeSkgcmVjLndoeSA9ICJzdG9wIjsKICAgIH0gZWxzZSB7CiAgICAgIGNvbnN0IHIgPSBhd2FpdCBicm93c2VyUnVuKGNvZGUsIG91dCwgY3RsLnNpZ25hbCk7CiAgICAgIE9iamVjdC5hc3NpZ24ocmVjLCB7IGNvZGU6IHIuY29kZSwgd2h5OiByLndoeSwgbXM6IE1hdGgucm91bmQocGVyZm9ybWFuY2Uubm93KCkgLSB0MCkgfSk7CiAgICB9CiAgfSBjYXRjaCAoZSkgewogICAgaWYgKGUubmFtZSA9PT0gIkFib3J0RXJyb3IiKSByZWMud2h5ID0gInN0b3AiOwogICAgZWxzZSB7IHJlYy53aHkgPSAiZXJyb3IiOyBvdXQoImUiLCBlLm1lc3NhZ2UgKyAiXG4iKTsgfQogIH0gZmluYWxseSB7CiAgICBydW5zLmRlbGV0ZShrZXkpOwogICAgcmVjLnJ1bm5pbmcgPSBmYWxzZTsKICAgIGlmICghcmVjLm1zKSByZWMubXMgPSBNYXRoLnJvdW5kKHBlcmZvcm1hbmNlLm5vdygpIC0gdDApOwogICAgaWYgKHBhbmVsLmlzQ29ubmVjdGVkKSBwYWludFBhbmVsKHBhbmVsLCByZWMpOwogICAgaWYgKG0pIHsgKG0ucnVucyB8fD0ge30pW2JveEluZGV4KGJveCldID0geyAuLi5yZWMsIGZpbGVzOiByZWMuZmlsZXMuc2xpY2UoMCwgMjApIH07IHBlcnNpc3QoKTsgfQogICAgaWYgKHJlbW90ZSkgbG9hZEZpbGVzKCk7CiAgfQp9CmZ1bmN0aW9uIHJlc3RvcmVSdW5zKGVsLCBtKSB7CiAgY29uc3QgYm94ZXMgPSBbLi4uZWwucXVlcnlTZWxlY3RvckFsbCgiLmNvZGUiKV07CiAgZm9yIChjb25zdCBbaSwgcmVjXSBvZiBPYmplY3QuZW50cmllcyhtLnJ1bnMpKSB7CiAgICBjb25zdCBib3ggPSBib3hlc1tpXTsKICAgIGlmICghYm94KSBjb250aW51ZTsKICAgIGNvbnN0IHBhbmVsID0gcnVuUGFuZWwoeyAuLi5yZWMsIHJ1bm5pbmc6IGZhbHNlIH0pOwogICAgYm94LmFmdGVyKHBhbmVsKTsKICB9Cn0KZnVuY3Rpb24gYXNrQWJvdXRSdW4ocGFuZWwsIHJlYykgewogIGNvbnN0IGJveCA9IHBhbmVsLnByZXZpb3VzRWxlbWVudFNpYmxpbmc7CiAgY29uc3Qgb3V0ID0gY2xpcChyZWMubGluZXMubWFwKGwgPT4gbC5kKS5qb2luKCIiKS50cmltKCkgfHwgIijguYTguKHguYjguKHguLXguILguYnguK3guITguKfguLLguKHguK3guK3guIHguKHguLIpIiwgMzAwMCk7CiAgY29uc3QgZmFpbGVkID0gcmVjLmNvZGUgIT09IDAgfHwgcmVjLndoeTsKICBjb25zdCB0YWlsID0gZmFpbGVkID8gIuC4iuC5iOC4p+C4ouC4q+C4suC4quC4suC5gOC4q+C4leC4uOC5geC4peC4sOC5geC4geC5ieC5guC4hOC5ieC4lOC5g+C4q+C5ieC4q+C4meC5iOC4reC4oiIgOiAi4Lit4LiY4Li04Lia4Liy4Lii4Lic4Lil4Lil4Lix4Lie4LiY4LmM4LiZ4Li14LmJ4LmD4Lir4LmJ4Lir4LiZ4LmI4Lit4LiiIjsKICBzZW5kKGDguJzguKXguIHguLLguKPguKPguLHguJkgJHtib3g/LmRhdGFzZXQubmFtZSB8fCByZWMubmFtZSB8fCAiIn0gKCR7cmVjLndoeSB8fCBgZXhpdCAke3JlYy5jb2RlfWB9KTpcblxgXGBcYFxuJHtvdXR9XG5cYFxgXGBcbiR7dGFpbH1gKTsKfQpjb25zdCBib2R5ID0gZG9jdW1lbnQuYm9keTsKY29uc3QgY2xvc2VOYXYgPSAoKSA9PiB7IGJvZHkuY2xhc3NMaXN0LnJlbW92ZSgibmF2IiwgIndzb3BlbiIpOyB9OwoKJCgiZm9ybSIpLmFkZEV2ZW50TGlzdGVuZXIoInN1Ym1pdCIsIGUgPT4geyBlLnByZXZlbnREZWZhdWx0KCk7IGlmICghY29udHJvbGxlcikgc2VuZCgkKCJpbnB1dCIpLnZhbHVlKTsgfSk7CiQoInNlbmQiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIGUgPT4geyBpZiAoY29udHJvbGxlcikgeyBlLnByZXZlbnREZWZhdWx0KCk7IGNvbnRyb2xsZXIuYWJvcnQoKTsgfSB9KTsKJCgiaW5wdXQiKS5hZGRFdmVudExpc3RlbmVyKCJpbnB1dCIsIGdyb3cpOwokKCJpbnB1dCIpLmFkZEV2ZW50TGlzdGVuZXIoImtleWRvd24iLCBlID0+IHsKICBpZiAoZS5rZXkgIT09ICJFbnRlciIgfHwgZS5pc0NvbXBvc2luZykgcmV0dXJuOwogIGNvbnN0IGNvYXJzZSA9IG1hdGNoTWVkaWEoIihwb2ludGVyOiBjb2Fyc2UpIikubWF0Y2hlczsKICBjb25zdCBnbyA9IGNmZy5lbnRlciAmJiAhY29hcnNlID8gIWUuc2hpZnRLZXkgOiBlLmN0cmxLZXkgfHwgZS5tZXRhS2V5OwogIGlmIChnbykgeyBlLnByZXZlbnREZWZhdWx0KCk7IGlmICghY29udHJvbGxlcikgc2VuZCgkKCJpbnB1dCIpLnZhbHVlKTsgfQp9KTsKJCgiaW5wdXQiKS5hZGRFdmVudExpc3RlbmVyKCJwYXN0ZSIsIGUgPT4gewogIGlmICghZS5jbGlwYm9hcmREYXRhLmZpbGVzLmxlbmd0aCkgcmV0dXJuOwogIGUucHJldmVudERlZmF1bHQoKTsKICBhZGRGaWxlcyhlLmNsaXBib2FyZERhdGEuZmlsZXMpOwp9KTsKCiQoImF0dGFjaCIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgZSA9PiB7CiAgZS5zdG9wUHJvcGFnYXRpb24oKTsKICBjb25zdCBtZW51ID0gJCgiYXR0YWNoTWVudSIpOwogIG1lbnUuaGlkZGVuID0gIW1lbnUuaGlkZGVuOwogICQoImF0dGFjaCIpLnNldEF0dHJpYnV0ZSgiYXJpYS1leHBhbmRlZCIsIFN0cmluZyghbWVudS5oaWRkZW4pKTsKfSk7CmRvY3VtZW50LmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgZSA9PiB7CiAgaWYgKCEkKCJhdHRhY2hNZW51IikuaGlkZGVuICYmICFlLnRhcmdldC5jbG9zZXN0KCIjYXR0YWNoTWVudSIpKSB7ICQoImF0dGFjaE1lbnUiKS5oaWRkZW4gPSB0cnVlOyAkKCJhdHRhY2giKS5zZXRBdHRyaWJ1dGUoImFyaWEtZXhwYW5kZWQiLCAiZmFsc2UiKTsgfQp9KTsKJCgicGlja1JlYWQiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsICgpID0+IHsgJCgiYXR0YWNoTWVudSIpLmhpZGRlbiA9IHRydWU7ICQoImZpbGUiKS5jbGljaygpOyB9KTsKJCgicGlja1dvcmsiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIGFzeW5jICgpID0+IHsKICAkKCJhdHRhY2hNZW51IikuaGlkZGVuID0gdHJ1ZTsKICBpZiAoYXdhaXQgbmVlZFNhbmRib3goKSkgJCgid3NGaWxlIikuY2xpY2soKTsKfSk7CiQoImZpbGUiKS5hZGRFdmVudExpc3RlbmVyKCJjaGFuZ2UiLCBlID0+IHsgYWRkRmlsZXMoZS50YXJnZXQuZmlsZXMpOyBlLnRhcmdldC52YWx1ZSA9ICIiOyB9KTsKJCgid3NGaWxlIikuYWRkRXZlbnRMaXN0ZW5lcigiY2hhbmdlIiwgZSA9PiB7IHVwbG9hZFRvV29ya3NwYWNlKFsuLi5lLnRhcmdldC5maWxlc10pOyBlLnRhcmdldC52YWx1ZSA9ICIiOyB9KTsKJCgicGVuZGluZyIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgZSA9PiB7CiAgY29uc3QgYiA9IGUudGFyZ2V0LmNsb3Nlc3QoImJ1dHRvbltkYXRhLWldIik7CiAgaWYgKCFiKSByZXR1cm47CiAgcGVuZGluZy5zcGxpY2UoK2IuZGF0YXNldC5pLCAxKTsKICByZW5kZXJQZW5kaW5nKCk7Cn0pOwoKbGV0IGRyYWdEZXB0aCA9IDA7CmNvbnN0IGhhc0ZpbGVzID0gZSA9PiBbLi4uKGUuZGF0YVRyYW5zZmVyPy50eXBlcyB8fCBbXSldLmluY2x1ZGVzKCJGaWxlcyIpOwphZGRFdmVudExpc3RlbmVyKCJkcmFnZW50ZXIiLCBlID0+IHsgaWYgKGhhc0ZpbGVzKGUpKSB7IGRyYWdEZXB0aCsrOyBib2R5LmNsYXNzTGlzdC5hZGQoImRyYWciKTsgfSB9KTsKYWRkRXZlbnRMaXN0ZW5lcigiZHJhZ2xlYXZlIiwgZSA9PiB7IGlmIChoYXNGaWxlcyhlKSAmJiAtLWRyYWdEZXB0aCA8PSAwKSB7IGRyYWdEZXB0aCA9IDA7IGJvZHkuY2xhc3NMaXN0LnJlbW92ZSgiZHJhZyIpOyB9IH0pOwphZGRFdmVudExpc3RlbmVyKCJkcmFnb3ZlciIsIGUgPT4geyBpZiAoaGFzRmlsZXMoZSkpIGUucHJldmVudERlZmF1bHQoKTsgfSk7CmFkZEV2ZW50TGlzdGVuZXIoImRyb3AiLCBlID0+IHsKICBpZiAoIWhhc0ZpbGVzKGUpKSByZXR1cm47CiAgZS5wcmV2ZW50RGVmYXVsdCgpOwogIGRyYWdEZXB0aCA9IDA7CiAgYm9keS5jbGFzc0xpc3QucmVtb3ZlKCJkcmFnIik7CiAgaWYgKGUudGFyZ2V0LmNsb3Nlc3Q/LigiI3dzIikpIHVwbG9hZFRvV29ya3NwYWNlKFsuLi5lLmRhdGFUcmFuc2Zlci5maWxlc10pOwogIGVsc2UgYWRkRmlsZXMoZS5kYXRhVHJhbnNmZXIuZmlsZXMpOwp9KTsKCiQoImNvbCIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgYXN5bmMgZSA9PiB7CiAgY29uc3QgcnVuID0gZS50YXJnZXQuY2xvc2VzdCgiYnV0dG9uW2RhdGEtcnVuXSIpOwogIGlmIChydW4pIHsKICAgIGNvbnN0IHBhbmVsID0gcnVuLmNsb3Nlc3QoIi5ydW4tb3V0IiksIHJlYyA9IHBhbmVsLl9yZWM7CiAgICBjb25zdCBhID0gcnVuLmRhdGFzZXQucnVuOwogICAgaWYgKGEgPT09ICJzdG9wIikgcnVucy5nZXQocGFuZWwuZGF0YXNldC5rZXkpPy5hYm9ydCgpOwogICAgZWxzZSBpZiAoYSA9PT0gImNsb3NlIikgeyBjb25zdCBtID0gY3VycmVudC5tZXNzYWdlc1twYW5lbC5jbG9zZXN0KCIubXNnIikuZGF0YXNldC5pXSwgaSA9IGJveEluZGV4KHBhbmVsLnByZXZpb3VzRWxlbWVudFNpYmxpbmcpOyBpZiAobT8ucnVucykgeyBkZWxldGUgbS5ydW5zW2ldOyBwZXJzaXN0KCk7IH0gcGFuZWwucmVtb3ZlKCk7IH0KICAgIGVsc2UgaWYgKGEgPT09ICJhc2siKSBhc2tBYm91dFJ1bihwYW5lbCwgcmVjKTsKICAgIGVsc2UgaWYgKGEgPT09ICJyZXJ1biIpIHJ1bkJveChwYW5lbC5wcmV2aW91c0VsZW1lbnRTaWJsaW5nKTsKICAgIGVsc2UgaWYgKGEgPT09ICJmaWxlIikgeyBpZiAoYXdhaXQgbmVlZFNhbmRib3goKSkgb3BlblZpZXdlcihydW4uZGF0YXNldC5wYXRoKTsgfQogICAgcmV0dXJuOwogIH0KICBjb25zdCBiID0gZS50YXJnZXQuY2xvc2VzdCgiYnV0dG9uW2RhdGEtYWN0XSIpOwogIGlmICghYikgcmV0dXJuOwogIGNvbnN0IGJveCA9IGIuY2xvc2VzdCgiLmNvZGUiKSwgbXNnRWwgPSBiLmNsb3Nlc3QoIi5tc2ciKTsKICBjb25zdCBtID0gbXNnRWwgJiYgY3VycmVudC5tZXNzYWdlc1ttc2dFbC5kYXRhc2V0LmldOwogIHN3aXRjaCAoYi5kYXRhc2V0LmFjdCkgewogICAgY2FzZSAicnVuIjogcnVuQm94KGJveCk7IGJyZWFrOwogICAgY2FzZSAiY29weWNvZGUiOiBjb3B5KGJveC5xdWVyeVNlbGVjdG9yKCJjb2RlIikudGV4dENvbnRlbnQsIGIpOyBicmVhazsKICAgIGNhc2UgImRvd25sb2FkIjogZG93bmxvYWQoYm94LmRhdGFzZXQubmFtZSwgYm94LnF1ZXJ5U2VsZWN0b3IoImNvZGUiKS50ZXh0Q29udGVudCk7IGJyZWFrOwogICAgY2FzZSAicHJldmlldyI6IG9wZW5QcmV2aWV3KGJveC5kYXRhc2V0Lm5hbWUsIGJveC5xdWVyeVNlbGVjdG9yKCJjb2RlIikudGV4dENvbnRlbnQpOyBicmVhazsKICAgIGNhc2UgInRvd3MiOiBzYXZlVG9Xb3Jrc3BhY2UoW3sgbmFtZTogYm94LmRhdGFzZXQubmFtZSwgY29kZTogYm94LnF1ZXJ5U2VsZWN0b3IoImNvZGUiKS50ZXh0Q29udGVudCB9XSk7IGJyZWFrOwogICAgY2FzZSAiY29weSI6IGNvcHkobS5jb250ZW50LCBiKTsgYnJlYWs7CiAgICBjYXNlICJzYXZlIjogZG93bmxvYWQoYCR7KGN1cnJlbnQudGl0bGUgfHwgImNoYXQiKS5yZXBsYWNlKC9bXlxwe0x9XHB7Tn1dKy9ndSwgIi0iKS5zbGljZSgwLCAzMCl9Lm1kYCwgbS5jb250ZW50KTsgYnJlYWs7CiAgICBjYXNlICJ6aXBhbGwiOiB7CiAgICAgIGNvbnN0IGVuYyA9IG5ldyBUZXh0RW5jb2RlcigpOwogICAgICBkb3dubG9hZEJsb2IoYGZpbGVzLSR7bmV3IERhdGUoKS50b0lTT1N0cmluZygpLnNsaWNlKDAsIDEwKX0uemlwYCwgbWFrZVppcChuYW1lZEZpbGVzKG0uY29udGVudCkubWFwKGYgPT4gKHsgbmFtZTogZi5uYW1lLCBkYXRhOiBlbmMuZW5jb2RlKGYuY29kZSkgfSkpKSk7CiAgICAgIGJyZWFrOwogICAgfQogICAgY2FzZSAidG93c2FsbCI6IHNhdmVUb1dvcmtzcGFjZShuYW1lZEZpbGVzKG0uY29udGVudCkpOyBicmVhazsKICAgIGNhc2UgInJldHJ5IjoKICAgICAgaWYgKGNvbnRyb2xsZXIpIGJyZWFrOwogICAgICBjdXJyZW50Lm1lc3NhZ2VzLnBvcCgpOwogICAgICAkKCJjb2wiKS5sYXN0RWxlbWVudENoaWxkPy5yZW1vdmUoKTsKICAgICAgZ2VuZXJhdGUoKTsKICAgICAgYnJlYWs7CiAgICBjYXNlICJzdGFydGVyIjogaWYgKGIuZGF0YXNldC5wcm9tcHQpIHNlbmQoYi5kYXRhc2V0LnByb21wdCk7IGJyZWFrOwogICAgY2FzZSAic2FtcGxlIjoKICAgICAgY3VycmVudC5tZXNzYWdlcy5wdXNoKHsgcm9sZTogImFzc2lzdGFudCIsIGNvbnRlbnQ6IFNBTVBMRSwgc2FtcGxlOiB0cnVlIH0pOwogICAgICByZW5kZXIoKTsKICAgICAgYnJlYWs7CiAgICBjYXNlICJhdHRhY2giOiAkKCJwaWNrUmVhZCIpLmNsaWNrKCk7IGJyZWFrOwogICAgY2FzZSAiZGVidWciOiAkKCJwaWNrUmVhZCIpLmNsaWNrKCk7IGJyZWFrOwogICAgY2FzZSAiZm9jdXMiOiAkKCJpbnB1dCIpLmZvY3VzKCk7IGJyZWFrOwogIH0KfSk7CgokKCJsb2ciKS5hZGRFdmVudExpc3RlbmVyKCJzY3JvbGwiLCAoKSA9PiB7CiAgY29uc3QgbG9nID0gJCgibG9nIik7CiAgc3RpY2sgPSBsb2cuc2Nyb2xsSGVpZ2h0IC0gbG9nLnNjcm9sbFRvcCAtIGxvZy5jbGllbnRIZWlnaHQgPCA4MDsKICAkKCJ0b0JvdHRvbSIpLmhpZGRlbiA9IHN0aWNrOwp9LCB7IHBhc3NpdmU6IHRydWUgfSk7CiQoInRvQm90dG9tIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiB7IHN0aWNrID0gdHJ1ZTsgdG9FbmQoKTsgJCgidG9Cb3R0b20iKS5oaWRkZW4gPSB0cnVlOyB9KTsKCiQoIm5ld0NoYXQiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsICgpID0+IHsKICBpZiAoIWN1cnJlbnQubWVzc2FnZXMubGVuZ3RoKSB7IGNsb3NlTmF2KCk7ICQoImlucHV0IikuZm9jdXMoKTsgcmV0dXJuOyB9CiAgc3dpdGNoVG8obmV3Q2hhdE9iamVjdCgpKTsKICAkKCJpbnB1dCIpLmZvY3VzKCk7Cn0pOwokKCJjaGF0cyIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgZSA9PiB7CiAgY29uc3Qgcm93ID0gZS50YXJnZXQuY2xvc2VzdCgiLmNoYXQiKTsKICBpZiAoIXJvdykgcmV0dXJuOwogIGNvbnN0IGNoYXQgPSBjaGF0cy5maW5kKGMgPT4gYy5pZCA9PT0gcm93LmRhdGFzZXQuaWQpOwogIGlmICghY2hhdCkgcmV0dXJuOwogIGlmIChlLnRhcmdldC5jbG9zZXN0KCIuZGVsIikpIHsKICAgIGlmICghY29uZmlybShg4Lil4Lia4LmB4LiK4LiVICIke2NoYXQudGl0bGV9IiA/YCkpIHJldHVybjsKICAgIGNoYXRzID0gY2hhdHMuZmlsdGVyKGMgPT4gYyAhPT0gY2hhdCk7CiAgICBwZXJzaXN0KCk7CiAgICBpZiAoY2hhdCA9PT0gY3VycmVudCkgc3dpdGNoVG8oY2hhdHNbMF0gfHwgbmV3Q2hhdE9iamVjdCgpKTsgZWxzZSByZW5kZXJDaGF0cygpOwogIH0gZWxzZSBpZiAoZS50YXJnZXQuY2xvc2VzdCgiLnJlbiIpKSB7CiAgICBjb25zdCBuYW1lID0gcHJvbXB0KCLguIrguLfguYjguK3guYHguIrguJXguYPguKvguKHguYgiLCBjaGF0LnRpdGxlKTsKICAgIGlmIChuYW1lPy50cmltKCkpIHsgY2hhdC50aXRsZSA9IG5hbWUudHJpbSgpLnNsaWNlKDAsIDYwKTsgcGVyc2lzdCgpOyByZW5kZXJDaGF0cygpOyB9CiAgfSBlbHNlIGlmIChjaGF0ICE9PSBjdXJyZW50KSBzd2l0Y2hUbyhjaGF0KTsKICBlbHNlIGNsb3NlTmF2KCk7Cn0pOwokKCJzZWFyY2giKS5hZGRFdmVudExpc3RlbmVyKCJpbnB1dCIsIHJlbmRlckNoYXRzKTsKJCgic2VhcmNoIikuYWRkRXZlbnRMaXN0ZW5lcigia2V5ZG93biIsIGUgPT4geyBpZiAoZS5rZXkgPT09ICJFc2NhcGUiKSB7IGUudGFyZ2V0LnZhbHVlID0gIiI7IHJlbmRlckNoYXRzKCk7IH0gfSk7CiQoInNlYXJjaENsZWFyIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiB7ICQoInNlYXJjaCIpLnZhbHVlID0gIiI7IHJlbmRlckNoYXRzKCk7ICQoInNlYXJjaCIpLmZvY3VzKCk7IH0pOwokKCJtb2RlcyIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgZSA9PiB7IGNvbnN0IGIgPSBlLnRhcmdldC5jbG9zZXN0KCJbZGF0YS1tb2RlXSIpOyBpZiAoYikgc2V0TW9kZShiLmRhdGFzZXQubW9kZSk7IH0pOwokKCJtb2RlSGludCIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgZSA9PiB7IGNvbnN0IGIgPSBlLnRhcmdldC5jbG9zZXN0KCJbZGF0YS11c2VdIik7IGlmIChiKSBjaG9vc2VNb2RlbChiLmRhdGFzZXQudXNlKTsgfSk7CgokKCJtZW51IikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiBib2R5LmNsYXNzTGlzdC5hZGQoIm5hdiIpKTsKJCgic2hhZGUiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIGNsb3NlTmF2KTsKJCgid3NCdG4iKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsICgpID0+IG9wZW5Xb3Jrc3BhY2UoIWJvZHkuY2xhc3NMaXN0LmNvbnRhaW5zKCJ3c29wZW4iKSkpOwokKCJ3c0Nsb3NlIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiBvcGVuV29ya3NwYWNlKGZhbHNlKSk7CiQoIndzVXBsb2FkIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCBhc3luYyAoKSA9PiB7IGlmIChhd2FpdCBuZWVkU2FuZGJveCgpKSAkKCJ3c0ZpbGUiKS5jbGljaygpOyB9KTsKJCgid3NSZWZyZXNoIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCByZWZyZXNoU2FuZGJveCk7CiQoIndzWmlwIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCB6aXBXb3Jrc3BhY2UpOwokKCJ3c0xpc3QiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIGFzeW5jIGUgPT4gewogIGNvbnN0IGIgPSBlLnRhcmdldC5jbG9zZXN0KCJidXR0b25bZGF0YS13XSIpOwogIGlmICghYikgcmV0dXJuOwogIGNvbnN0IHBhdGggPSBiLmNsb3Nlc3QoImxpIikuZGF0YXNldC5wYXRoOwogIHN3aXRjaCAoYi5kYXRhc2V0LncpIHsKICAgIGNhc2UgInZpZXciOiBvcGVuVmlld2VyKHBhdGgpOyBicmVhazsKICAgIGNhc2UgImFzayI6IGF0dGFjaEZyb21Xb3Jrc3BhY2UocGF0aCk7IGJyZWFrOwogICAgY2FzZSAiZG93biI6IGRvd25sb2FkRnJvbVdvcmtzcGFjZShwYXRoKTsgYnJlYWs7CiAgICBjYXNlICJkZWwiOgogICAgICBpZiAoIWNvbmZpcm0oYOC4peC4miAke3BhdGh9IOC4reC4reC4geC4iOC4suC4gSB3b3Jrc3BhY2UgP2ApKSBicmVhazsKICAgICAgdHJ5IHsgYXdhaXQgU0IuZGVsKHBhdGgpOyB9IGNhdGNoIChlcnIpIHsgbm90aWZ5KGVyci5tZXNzYWdlLCB0cnVlKTsgfQogICAgICBsb2FkRmlsZXMoKTsKICAgICAgYnJlYWs7CiAgICBjYXNlICJydW4iOiB7CiAgICAgIGNvbnN0IGtpbmQgPSBydW5LaW5kT2YocGF0aCk7CiAgICAgIHRyeSB7CiAgICAgICAgY29uc3QgdGV4dCA9IGF3YWl0IChhd2FpdCBTQi5nZXQocGF0aCkpLnRleHQoKTsKICAgICAgICBjb25zdCBtc2cgPSB7IHJvbGU6ICJhc3Npc3RhbnQiLCBjb250ZW50OiAiYGBgIiArIGtpbmQgKyAiICIgKyBwYXRoICsgIlxuIiArIHRleHQgKyAiXG5gYGAiLCBzYW1wbGU6IHRydWUgfTsKICAgICAgICBjdXJyZW50Lm1lc3NhZ2VzLnB1c2gobXNnKTsKICAgICAgICByZW5kZXIoKTsKICAgICAgICBjbG9zZU5hdigpOwogICAgICAgIGNvbnN0IGJveCA9IFsuLi4kKCJjb2wiKS5xdWVyeVNlbGVjdG9yQWxsKCIuY29kZSIpXS5wb3AoKTsKICAgICAgICBpZiAoYm94KSBydW5Cb3goYm94KTsKICAgICAgfSBjYXRjaCAoZXJyKSB7IG5vdGlmeShlcnIubWVzc2FnZSwgdHJ1ZSk7IH0KICAgICAgYnJlYWs7CiAgICB9CiAgfQp9KTsKJCgidmlld2VyIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xvc2UiLCAoKSA9PiB7ICQoInZpZXdCb2R5IikucmVwbGFjZUNoaWxkcmVuKCk7IH0pOwokKCJ2aWV3Q2xvc2UiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsICgpID0+ICQoInZpZXdlciIpLmNsb3NlKCkpOwokKCJ2aWV3RG93biIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgKCkgPT4gdmlld2luZyAmJiBkb3dubG9hZEJsb2Iodmlld2luZy5wYXRoLnNwbGl0KCIvIikucG9wKCksIHZpZXdpbmcuYmxvYikpOwokKCJ2aWV3QXNrIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiB2aWV3aW5nICYmIGF0dGFjaEZyb21Xb3Jrc3BhY2Uodmlld2luZy5wYXRoKSk7CiQoInByZXZpZXciKS5hZGRFdmVudExpc3RlbmVyKCJjbG9zZSIsICgpID0+IHsgJCgiZnJhbWUiKS5zcmNkb2MgPSAiIjsgfSk7CgpmdW5jdGlvbiBvcGVuTW9kZWxzKCkgewogIGNsb3NlTmF2KCk7CiAgcmVuZGVyTW9kZWxzKCk7CiAgJCgibW9kZWxzIikuc2hvd01vZGFsKCk7CiAgY2hlY2tIZWFsdGgoKTsKfQokKCJtb2RlbEJ0biIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgb3Blbk1vZGVscyk7CiQoIm9wZW5Nb2RlbHMiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIG9wZW5Nb2RlbHMpOwokKCJtb2RlbExpc3QiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIGUgPT4gewogIGNvbnN0IGMgPSBlLnRhcmdldC5jbG9zZXN0KCJbZGF0YS1jb3B5XSIpOwogIGlmIChjKSByZXR1cm4gY29weShjLmRhdGFzZXQuY29weSwgYyk7CiAgY29uc3QgY2FyZCA9IGUudGFyZ2V0LmNsb3Nlc3QoIi5tb2RlbC5yZWFkeSIpOwogIGlmIChjYXJkKSB7ICQoIm1vZGVscyIpLmNsb3NlKCk7IGNob29zZU1vZGVsKGNhcmQuZGF0YXNldC5pZCk7IH0KfSk7CiQoIm1vZGVsTGlzdCIpLmFkZEV2ZW50TGlzdGVuZXIoImtleWRvd24iLCBlID0+IHsKICBpZiAoKGUua2V5ID09PSAiRW50ZXIiIHx8IGUua2V5ID09PSAiICIpICYmIGUudGFyZ2V0Lm1hdGNoZXMoIi5tb2RlbC5yZWFkeSIpKSB7IGUucHJldmVudERlZmF1bHQoKTsgZS50YXJnZXQuY2xpY2soKTsgfQp9KTsKCiQoInRoZW1lIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiB7CiAgY2ZnLnRoZW1lID0gZG9jdW1lbnQuZG9jdW1lbnRFbGVtZW50LmRhdGFzZXQudGhlbWUgPT09ICJkYXJrIiA/ICJsaWdodCIgOiAiZGFyayI7CiAgc2F2ZSgibGFzLmNmZyIsIGNmZyk7CiAgYXBwbHlMb29rKCk7Cn0pOwoKY29uc3QgZHJhZnQgPSB7fTsKY29uc3Qgc3luY1NlZyA9IChpZCwga2V5KSA9PiAkKGlkKS5xdWVyeVNlbGVjdG9yQWxsKCJidXR0b24iKS5mb3JFYWNoKGIgPT4gYi5jbGFzc0xpc3QudG9nZ2xlKCJvbiIsIFN0cmluZyhkcmFmdFtrZXldKSA9PT0gYi5kYXRhc2V0LnYpKTsKZnVuY3Rpb24gc2hvd1RhYihuYW1lKSB7CiAgZG9jdW1lbnQucXVlcnlTZWxlY3RvckFsbCgiI3NldHRpbmdzIC50YWIiKS5mb3JFYWNoKHQgPT4gdC5jbGFzc0xpc3QudG9nZ2xlKCJvbiIsIHQuZGF0YXNldC50YWIgPT09IG5hbWUpKTsKICBkb2N1bWVudC5xdWVyeVNlbGVjdG9yQWxsKCIjc2V0dGluZ3MgLnBhbmUiKS5mb3JFYWNoKHAgPT4gcC5oaWRkZW4gPSBwLmRhdGFzZXQucGFuZSAhPT0gbmFtZSk7Cn0KZnVuY3Rpb24gc3luY1NsaWRlcnMoKSB7CiAgJCgidGVtcE91dCIpLnRleHRDb250ZW50ID0gKCskKCJ0ZW1wIikudmFsdWUpLnRvRml4ZWQoMik7CiAgJCgidG9wT3V0IikudGV4dENvbnRlbnQgPSAoKyQoInRvcFAiKS52YWx1ZSkudG9GaXhlZCgyKTsKICAkKCJ0ZW1wIikuZGlzYWJsZWQgPSAkKCJ0ZW1wQXV0byIpLmNoZWNrZWQ7Cn0KZnVuY3Rpb24gb3BlblNldHRpbmdzKHRhYiA9ICJnZW5lcmFsIikgewogIGNsb3NlTmF2KCk7CiAgT2JqZWN0LmFzc2lnbihkcmFmdCwgY2ZnKTsKICAkKCJzeXN0ZW0iKS52YWx1ZSA9IGNmZy5zeXN0ZW07CiAgJCgiZW50ZXIiKS5jaGVja2VkID0gY2ZnLmVudGVyOwogICQoImF1dG9Nb2RlIikuY2hlY2tlZCA9IGNmZy5hdXRvTW9kZTsKICAkKCJ0ZW1wQXV0byIpLmNoZWNrZWQgPSBjZmcudGVtcEF1dG8gIT09IGZhbHNlOwogICQoInRlbXAiKS52YWx1ZSA9IGNmZy50ZW1wQXV0byAhPT0gZmFsc2UgPyBtb2RlT2YoY3VycmVudC5tb2RlKS50ZW1wIDogY2ZnLnRlbXA7CiAgJCgidG9wUCIpLnZhbHVlID0gY2ZnLnRvcFA7CiAgJCgibWF4VG9rZW5zIikudmFsdWUgPSBjZmcubWF4VG9rZW5zOwogICQoInRoaW5rIikuY2hlY2tlZCA9IGNmZy50aGluazsKICAkKCJyZWR1Y2UiKS5jaGVja2VkID0gY2ZnLnJlZHVjZTsKICAkKCJzYlVybCIpLnZhbHVlID0gY2ZnLnNiVXJsOwogICQoInNiVG9rZW4iKS52YWx1ZSA9IGNmZy5zYlRva2VuOwogICQoInNiVGltZW91dCIpLnZhbHVlID0gY2ZnLnNiVGltZW91dDsKICAkKCJ1cmwiKS52YWx1ZSA9IGNmZy51cmw7CiAgJCgia2V5IikudmFsdWUgPSBjZmcua2V5OwogICQoInNiUmVzdWx0IikudGV4dENvbnRlbnQgPSAiIjsKICBzeW5jU2VnKCJ0aGVtZVNlZyIsICJ0aGVtZSIpOyBzeW5jU2VnKCJmb250U2VnIiwgImZvbnQiKTsKICAkKCJhY2NlbnRTd2F0Y2giKS5xdWVyeVNlbGVjdG9yQWxsKCJidXR0b24iKS5mb3JFYWNoKGIgPT4gYi5jbGFzc0xpc3QudG9nZ2xlKCJvbiIsIGIuZGF0YXNldC52ID09PSBkcmFmdC5hY2NlbnQpKTsKICBzeW5jU2xpZGVycygpOwogIHNob3dUYWIodGFiKTsKICAkKCJzZXR0aW5ncyIpLnNob3dNb2RhbCgpOwp9CiQoIm9wZW5TZXR0aW5ncyIpLmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgKCkgPT4gb3BlblNldHRpbmdzKCkpOwpkb2N1bWVudC5xdWVyeVNlbGVjdG9yQWxsKCIjc2V0dGluZ3MgLnRhYiIpLmZvckVhY2godCA9PiB0LmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgKCkgPT4gc2hvd1RhYih0LmRhdGFzZXQudGFiKSkpOwpbInRlbXAiLCAidG9wUCJdLmZvckVhY2goaWQgPT4gJChpZCkuYWRkRXZlbnRMaXN0ZW5lcigiaW5wdXQiLCBzeW5jU2xpZGVycykpOwokKCJ0ZW1wQXV0byIpLmFkZEV2ZW50TGlzdGVuZXIoImNoYW5nZSIsIHN5bmNTbGlkZXJzKTsKZm9yIChjb25zdCBbaWQsIGtleV0gb2YgW1sidGhlbWVTZWciLCAidGhlbWUiXSwgWyJmb250U2VnIiwgImZvbnQiXSwgWyJhY2NlbnRTd2F0Y2giLCAiYWNjZW50Il1dKSB7CiAgJChpZCkuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCBlID0+IHsKICAgIGNvbnN0IGIgPSBlLnRhcmdldC5jbG9zZXN0KCJidXR0b24iKTsKICAgIGlmICghYikgcmV0dXJuOwogICAgZHJhZnRba2V5XSA9IGtleSA9PT0gImZvbnQiID8gK2IuZGF0YXNldC52IDogYi5kYXRhc2V0LnY7CiAgICBpZiAoaWQgPT09ICJhY2NlbnRTd2F0Y2giKSAkKGlkKS5xdWVyeVNlbGVjdG9yQWxsKCJidXR0b24iKS5mb3JFYWNoKHggPT4geC5jbGFzc0xpc3QudG9nZ2xlKCJvbiIsIHggPT09IGIpKTsgZWxzZSBzeW5jU2VnKGlkLCBrZXkpOwogICAgYXBwbHlMb29rKGRyYWZ0KTsKICB9KTsKfQokKCJyZWR1Y2UiKS5hZGRFdmVudExpc3RlbmVyKCJjaGFuZ2UiLCAoKSA9PiB7IGRyYWZ0LnJlZHVjZSA9ICQoInJlZHVjZSIpLmNoZWNrZWQ7IGFwcGx5TG9vayhkcmFmdCk7IH0pOwokKCJzYlRlc3QiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIGFzeW5jICgpID0+IHsKICBjZmcuc2JVcmwgPSAkKCJzYlVybCIpLnZhbHVlLnRyaW0oKTsKICBjZmcuc2JUb2tlbiA9ICQoInNiVG9rZW4iKS52YWx1ZS50cmltKCk7CiAgY2ZnLnNiVGltZW91dCA9IE1hdGgubWF4KDEsIE1hdGgubWluKDEyMCwgKyQoInNiVGltZW91dCIpLnZhbHVlIHx8IDMwKSk7CiAgc2F2ZSgibGFzLmNmZyIsIGNmZyk7CiAgJCgic2JSZXN1bHQiKS50ZXh0Q29udGVudCA9ICLguIHguLPguKXguLHguIfguYDguIrguLfguYjguK3guKHigKYiOwogIGF3YWl0IFNCLmNoZWNrKCk7CiAgJCgic2JSZXN1bHQiKS50ZXh0Q29udGVudCA9IFNCLnJlYWR5ID8gIuC5gOC4iuC4t+C5iOC4reC4oeC5geC4peC5ieC4pyIgOiBTQi5yZWFzb247CiAgdXBkYXRlU2IoKTsKICBpZiAoU0IucmVhZHkpIGxvYWRGaWxlcygpOwp9KTsKJCgiZXhwb3J0Q2hhdHMiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsICgpID0+IHsKICBjb25zdCBzbGltID0gY2hhdHMubWFwKGMgPT4gKHsgLi4uYywgbWVzc2FnZXM6IGMubWVzc2FnZXMubWFwKG0gPT4gbS5maWxlcyA/IHsgLi4ubSwgZmlsZXM6IG0uZmlsZXMubWFwKGYgPT4gZi5pbWFnZSA/IHsgbmFtZTogZi5uYW1lLCBpbWFnZTogdHJ1ZSB9IDogZikgfSA6IG0pIH0pKTsKICBkb3dubG9hZChgbG9jYWwtYWktY2hhdHMtJHtuZXcgRGF0ZSgpLnRvSVNPU3RyaW5nKCkuc2xpY2UoMCwgMTApfS5qc29uYCwgSlNPTi5zdHJpbmdpZnkoc2xpbSkpOwp9KTsKJCgiaW1wb3J0Q2hhdHMiKS5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsICgpID0+ICQoImltcG9ydEZpbGUiKS5jbGljaygpKTsKJCgiaW1wb3J0RmlsZSIpLmFkZEV2ZW50TGlzdGVuZXIoImNoYW5nZSIsIGFzeW5jIGUgPT4gewogIGNvbnN0IGZpbGUgPSBlLnRhcmdldC5maWxlc1swXTsKICBlLnRhcmdldC52YWx1ZSA9ICIiOwogIGlmICghZmlsZSkgcmV0dXJuOwogIHRyeSB7CiAgICBjb25zdCBkYXRhID0gSlNPTi5wYXJzZShhd2FpdCBmaWxlLnRleHQoKSk7CiAgICBpZiAoIUFycmF5LmlzQXJyYXkoZGF0YSkpIHRocm93IG5ldyBFcnJvcigi4Lij4Li54Lib4LmB4Lia4Lia4LmE4Lif4Lil4LmM4LmE4Lih4LmI4LiW4Li54LiB4LiV4LmJ4Lit4LiHIik7CiAgICBjb25zdCBoYXZlID0gbmV3IFNldChjaGF0cy5tYXAoYyA9PiBjLmlkKSk7CiAgICBsZXQgbiA9IDA7CiAgICBmb3IgKGNvbnN0IGMgb2YgZGF0YSkgaWYgKGMgJiYgdHlwZW9mIGMuaWQgPT09ICJzdHJpbmciICYmIEFycmF5LmlzQXJyYXkoYy5tZXNzYWdlcykgJiYgIWhhdmUuaGFzKGMuaWQpKSB7IGNoYXRzLnB1c2gobWlncmF0ZSh7IHRpdGxlOiAi4LmB4LiK4LiVIiwgLi4uYyB9KSk7IG4rKzsgfQogICAgY2hhdHMuc29ydCgoYSwgYikgPT4gYi51cGRhdGVkIC0gYS51cGRhdGVkKTsKICAgIHBlcnNpc3QoKTsgcmVuZGVyQ2hhdHMoKTsKICAgIG5vdGlmeShg4LiZ4Liz4LmA4LiC4LmJ4LiyICR7bn0g4LmB4LiK4LiVYCk7CiAgfSBjYXRjaCAoZXJyKSB7IG5vdGlmeShg4LiZ4Liz4LmA4LiC4LmJ4Liy4LmE4Lih4LmI4LmE4LiU4LmJOiAke2Vyci5tZXNzYWdlfWAsIHRydWUpOyB9Cn0pOwokKCJjbGVhckNoYXRzIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiB7CiAgaWYgKCFjb25maXJtKCLguKXguJrguYHguIrguJXguJfguLHguYnguIfguKvguKHguJQ/IOC5gOC4reC4suC4hOC4t+C4meC5hOC4oeC5iOC5hOC4lOC5iSIpKSByZXR1cm47CiAgY2hhdHMgPSBbXTsKICBwZXJzaXN0KCk7CiAgJCgic2V0dGluZ3MiKS5jbG9zZSgiY2FuY2VsIik7CiAgc3dpdGNoVG8obmV3Q2hhdE9iamVjdCgpKTsKfSk7CiQoInJlc2V0Q2ZnIikuYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiB7CiAgaWYgKCFjb25maXJtKCLguITguLfguJnguITguYjguLLguJXguLHguYnguIfguJXguYnguJnguJfguLHguYnguIfguKvguKHguJQgKOC5hOC4oeC5iOC4peC4muC5geC4iuC4lSk/IikpIHJldHVybjsKICBmb3IgKGNvbnN0IGsgb2YgT2JqZWN0LmtleXMoY2ZnKSkgZGVsZXRlIGNmZ1trXTsKICBPYmplY3QuYXNzaWduKGNmZywgREVGQVVMVFMpOwogIHNhdmUoImxhcy5jZmciLCBjZmcpOwogICQoInNldHRpbmdzIikuY2xvc2UoImNhbmNlbCIpOwogIGFwcGx5TG9vaygpOyByZW5kZXJNb2RlcygpOyBjaGVja0hlYWx0aCgpOyByZWZyZXNoU2FuZGJveCgpOwp9KTsKJCgic2V0dGluZ3MiKS5hZGRFdmVudExpc3RlbmVyKCJjbG9zZSIsICgpID0+IHsKICBpZiAoJCgic2V0dGluZ3MiKS5yZXR1cm5WYWx1ZSAhPT0gInNhdmUiKSB7IGFwcGx5TG9vayhjZmcpOyByZXR1cm47IH0KICBjb25zdCBiZWZvcmUgPSBbY2ZnLnVybCwgY2ZnLmtleSwgY2ZnLnNiVXJsLCBjZmcuc2JUb2tlbl0uam9pbigiXG4iKTsKICBPYmplY3QuYXNzaWduKGNmZywgewogICAgc3lzdGVtOiAkKCJzeXN0ZW0iKS52YWx1ZSwgZW50ZXI6ICQoImVudGVyIikuY2hlY2tlZCwgYXV0b01vZGU6ICQoImF1dG9Nb2RlIikuY2hlY2tlZCwKICAgIHRlbXBBdXRvOiAkKCJ0ZW1wQXV0byIpLmNoZWNrZWQsIHRlbXA6ICskKCJ0ZW1wIikudmFsdWUsIHRvcFA6ICskKCJ0b3BQIikudmFsdWUsCiAgICBtYXhUb2tlbnM6IE1hdGgubWF4KDE2LCBNYXRoLm1pbigzMjc2OCwgKyQoIm1heFRva2VucyIpLnZhbHVlIHx8IERFRkFVTFRTLm1heFRva2VucykpLCB0aGluazogJCgidGhpbmsiKS5jaGVja2VkLAogICAgdGhlbWU6IGRyYWZ0LnRoZW1lLCBhY2NlbnQ6IGRyYWZ0LmFjY2VudCwgZm9udDogZHJhZnQuZm9udCwgcmVkdWNlOiAkKCJyZWR1Y2UiKS5jaGVja2VkLAogICAgc2JVcmw6ICQoInNiVXJsIikudmFsdWUudHJpbSgpLCBzYlRva2VuOiAkKCJzYlRva2VuIikudmFsdWUudHJpbSgpLCBzYlRpbWVvdXQ6IE1hdGgubWF4KDEsIE1hdGgubWluKDEyMCwgKyQoInNiVGltZW91dCIpLnZhbHVlIHx8IDMwKSksCiAgICB1cmw6ICQoInVybCIpLnZhbHVlLnRyaW0oKS5yZXBsYWNlKC9cLyskLywgIiIpLCBrZXk6ICQoImtleSIpLnZhbHVlLnRyaW0oKQogIH0pOwogIGlmIChjZmcudXJsID09PSBkZWZhdWx0VXJsKSBjZmcudXJsID0gIiI7CiAgaWYgKCFzYXZlKCJsYXMuY2ZnIiwgY2ZnKSkgbm90aWZ5KCLguJrguLHguJnguJfguLbguIHguJXguLHguYnguIfguITguYjguLLguYTguKHguYjguYTguJTguYkiLCB0cnVlKTsKICBhcHBseUxvb2soKTsKICByZW5kZXJNb2RlSGludCgpOwogIGlmIChbY2ZnLnVybCwgY2ZnLmtleSwgY2ZnLnNiVXJsLCBjZmcuc2JUb2tlbl0uam9pbigiXG4iKSAhPT0gYmVmb3JlKSB7IGNoZWNrSGVhbHRoKCk7IHJlZnJlc2hTYW5kYm94KCk7IH0KfSk7CgphZGRFdmVudExpc3RlbmVyKCJrZXlkb3duIiwgZSA9PiB7CiAgaWYgKChlLmN0cmxLZXkgfHwgZS5tZXRhS2V5KSAmJiBlLmtleS50b0xvd2VyQ2FzZSgpID09PSAiayIpIHsKICAgIGUucHJldmVudERlZmF1bHQoKTsKICAgIGJvZHkuY2xhc3NMaXN0LmFkZCgibmF2Iik7CiAgICAkKCJzZWFyY2giKS5mb2N1cygpOwogICAgJCgic2VhcmNoIikuc2VsZWN0KCk7CiAgfSBlbHNlIGlmIChlLmtleSA9PT0gIkVzY2FwZSIgJiYgIWRvY3VtZW50LnF1ZXJ5U2VsZWN0b3IoImRpYWxvZ1tvcGVuXSIpKSBjbG9zZU5hdigpOwp9KTsKZG9jdW1lbnQuYWRkRXZlbnRMaXN0ZW5lcigidmlzaWJpbGl0eWNoYW5nZSIsICgpID0+IHsKICBpZiAoZG9jdW1lbnQuaGlkZGVuKSByZXR1cm47CiAgY2hlY2tIZWFsdGgoKTsKICBpZiAoYm9keS5jbGFzc0xpc3QuY29udGFpbnMoIndzb3BlbiIpIHx8ICFTQi5yZWFkeSkgcmVmcmVzaFNhbmRib3goKTsKfSk7CnNldEludGVydmFsKCgpID0+IHsgaWYgKCFkb2N1bWVudC5oaWRkZW4gJiYgIVNCLnJlYWR5ICYmIHNpdGUuc2FuZGJveE9uKSByZWZyZXNoU2FuZGJveCgpOyB9LCAyMDAwMCk7CgphcHBseUxvb2soKTsKcmVuZGVyUGVuZGluZygpOwpyZW5kZXIoKTsKZ3JvdygpOwpjaGVja0hlYWx0aCgpOwpyZWZyZXNoU2FuZGJveCgpOwoKLyogPT09IExvY2FsQUkgdjkgQmFja2VuZCBHbHVlOiBBdXRoLCBXZWJDaGF0cyBTeW5jLCBNb2RlLCBTa2lsbHMsIFRhc2tzLCBOb3RpZnkgPT09ICovCihmdW5jdGlvbigpIHsKICBjb25zdCBsYXNBcGkgPSAocCwgb3B0ID0ge30pID0+IHsKICAgIGxldCB0b2sgPSAiIjsKICAgIHRyeSB7IHRvayA9IHNlc3Npb25TdG9yYWdlLmdldEl0ZW0oImxhc190b2tlbiIpIHx8ICIiOyB9IGNhdGNoIHt9CiAgICBjb25zdCBoZHJzID0geyAuLi4ob3B0LmhlYWRlcnMgfHwge30pIH07CiAgICBpZiAodG9rICYmICFoZHJzLkF1dGhvcml6YXRpb24pIGhkcnMuQXV0aG9yaXphdGlvbiA9IGBCZWFyZXIgJHt0b2t9YDsKICAgIHJldHVybiBmZXRjaChhcGlCYXNlKGNmZykgKyBwLCB7IGNyZWRlbnRpYWxzOiAiaW5jbHVkZSIsIC4uLm9wdCwgaGVhZGVyczogaGRycyB9KTsKICB9OwogIGxldCBsYXNNb2RlID0gInNhZmUiOwogIGxldCBsYXNTeW5jVGltZXIgPSBudWxsOwoKICBmdW5jdGlvbiBsYXNDaGltZSgpIHsKICAgIHRyeSB7CiAgICAgIGNvbnN0IGN0eCA9IG5ldyAod2luZG93LkF1ZGlvQ29udGV4dCB8fCB3aW5kb3cud2Via2l0QXVkaW9Db250ZXh0KSgpOwogICAgICBjb25zdCBvID0gY3R4LmNyZWF0ZU9zY2lsbGF0b3IoKSwgZyA9IGN0eC5jcmVhdGVHYWluKCk7CiAgICAgIG8udHlwZSA9ICJzaW5lIjsgby5mcmVxdWVuY3kudmFsdWUgPSA2NjA7IGcuZ2Fpbi52YWx1ZSA9IDAuMDQ7CiAgICAgIG8uY29ubmVjdChnKTsgZy5jb25uZWN0KGN0eC5kZXN0aW5hdGlvbik7CiAgICAgIG8uc3RhcnQoKTsgZy5nYWluLmV4cG9uZW50aWFsUmFtcFRvVmFsdWVBdFRpbWUoMC4wMDAxLCBjdHguY3VycmVudFRpbWUgKyAwLjE4KTsKICAgICAgby5zdG9wKGN0eC5jdXJyZW50VGltZSArIDAuMTkpOwogICAgfSBjYXRjaCB7fQogIH0KCiAgZnVuY3Rpb24gdXBkYXRlTW9kZUJ0bihtKSB7CiAgICBsYXNNb2RlID0gbSA9PT0gImF1dG8iID8gImF1dG8iIDogInNhZmUiOwogICAgY29uc3QgYiA9ICQoImxhc01vZGVCdG4iKTsKICAgIGlmICghYikgcmV0dXJuOwogICAgYi50ZXh0Q29udGVudCA9IGxhc01vZGUudG9VcHBlckNhc2UoKTsKICAgIGIuY2xhc3NMaXN0LnRvZ2dsZSgiYXV0byIsIGxhc01vZGUgPT09ICJhdXRvIik7CiAgICBiLmNsYXNzTGlzdC50b2dnbGUoInNhZmUiLCBsYXNNb2RlICE9PSAiYXV0byIpOwogICAgYi50aXRsZSA9IGxhc01vZGUgPT09ICJhdXRvIiA/ICJBVVRPOiBBSSDguJfguLPguIfguLLguJnguK3guLTguKrguKPguLAgKOC4hOC4peC4tOC4geC5gOC4nuC4t+C5iOC4reC4quC4peC4seC4muC5gOC4m+C5h+C4mSBTQUZFKSIgOiAiU0FGRTogQUkg4LiC4Lit4Lii4Li34LiZ4Lii4Lix4LiZ4LiE4Liz4Liq4Lix4LmI4LiH4LmA4Liq4Li14LmI4Lii4LiHICjguITguKXguLTguIHguYDguJ7guLfguYjguK3guKrguKXguLHguJrguYDguJvguYfguJkgQVVUTykiOwogIH0KCiAgYXN5bmMgZnVuY3Rpb24gc3luY01vZGUoKSB7CiAgICB0cnkgewogICAgICBjb25zdCByID0gYXdhaXQgbGFzQXBpKCIvYXBpL21vZGUiLCB7IGNhY2hlOiAibm8tc3RvcmUiIH0pOwogICAgICBpZiAoci5vaykgeyBjb25zdCBkID0gYXdhaXQgci5qc29uKCk7IHVwZGF0ZU1vZGVCdG4oZC5tb2RlKTsgfQogICAgfSBjYXRjaCB7fQogIH0KCiAgYXN5bmMgZnVuY3Rpb24gdG9nZ2xlTW9kZSgpIHsKICAgIGNvbnN0IG5leHQgPSBsYXNNb2RlID09PSAiYXV0byIgPyAic2FmZSIgOiAiYXV0byI7CiAgICB0cnkgewogICAgICBjb25zdCByID0gYXdhaXQgbGFzQXBpKCIvYXBpL21vZGUiLCB7CiAgICAgICAgbWV0aG9kOiAiUE9TVCIsCiAgICAgICAgaGVhZGVyczogeyAiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24iIH0sCiAgICAgICAgYm9keTogSlNPTi5zdHJpbmdpZnkoeyBtb2RlOiBuZXh0IH0pLAogICAgICB9KTsKICAgICAgaWYgKHIub2spIHsgY29uc3QgZCA9IGF3YWl0IHIuanNvbigpOyB1cGRhdGVNb2RlQnRuKGQubW9kZSk7IG5vdGlmeShg4Liq4Lil4Lix4Lia4LmC4Lir4Lih4LiU4LmA4Lib4LmH4LiZICR7ZC5tb2RlLnRvVXBwZXJDYXNlKCl9IOC5geC4peC5ieC4p2ApOyB9CiAgICB9IGNhdGNoIHt9CiAgfQoKICBhc3luYyBmdW5jdGlvbiBjaGVja0F1dGgoKSB7CiAgICB0cnkgewogICAgICBjb25zdCByID0gYXdhaXQgbGFzQXBpKCIvYXBpL2F1dGgvc3RhdHVzIiwgeyBjYWNoZTogIm5vLXN0b3JlIiB9KTsKICAgICAgaWYgKCFyLm9rKSByZXR1cm4gdHJ1ZTsKICAgICAgY29uc3QgZCA9IGF3YWl0IHIuanNvbigpOwogICAgICAkKCJsYXNMb2dvdXRCdG4iKS5oaWRkZW4gPSAhZC5hdXRoX3JlcXVpcmVkOwogICAgICBpZiAoZC5hdXRoX3JlcXVpcmVkICYmICFkLmF1dGhlbnRpY2F0ZWQpIHsKICAgICAgICAkKCJsYXNMb2dpbk92ZXJsYXkiKS5oaWRkZW4gPSBmYWxzZTsKICAgICAgICBzZXRUaW1lb3V0KCgpID0+ICQoImxhc0xvZ2luUHciKT8uZm9jdXMoKSwgODApOwogICAgICAgIHJldHVybiBmYWxzZTsKICAgICAgfQogICAgICAkKCJsYXNMb2dpbk92ZXJsYXkiKS5oaWRkZW4gPSB0cnVlOwogICAgICByZXR1cm4gdHJ1ZTsKICAgIH0gY2F0Y2ggeyByZXR1cm4gdHJ1ZTsgfQogIH0KCiAgYXN5bmMgZnVuY3Rpb24gbG9hZFdlYkNoYXRzRnJvbVNlcnZlcigpIHsKICAgIHRyeSB7CiAgICAgIGNvbnN0IHIgPSBhd2FpdCBsYXNBcGkoIi9hcGkvd2ViX2NoYXRzIiwgeyBjYWNoZTogIm5vLXN0b3JlIiB9KTsKICAgICAgaWYgKCFyLm9rKSByZXR1cm47CiAgICAgIGNvbnN0IGQgPSBhd2FpdCByLmpzb24oKTsKICAgICAgaWYgKEFycmF5LmlzQXJyYXkoZC5jaGF0cykgJiYgZC5jaGF0cy5sZW5ndGgpIHsKICAgICAgICBjb25zdCBieUlkID0gbmV3IE1hcChjaGF0cy5tYXAoYyA9PiBbYy5pZCwgY10pKTsKICAgICAgICBmb3IgKGNvbnN0IHNjIG9mIGQuY2hhdHMpIHsKICAgICAgICAgIGNvbnN0IG0gPSBtaWdyYXRlKHNjKTsKICAgICAgICAgIGNvbnN0IHByZXYgPSBieUlkLmdldChtLmlkKTsKICAgICAgICAgIGlmICghcHJldiB8fCAobS51cGRhdGVkIHx8IDApID49IChwcmV2LnVwZGF0ZWQgfHwgMCkpIGJ5SWQuc2V0KG0uaWQsIG0pOwogICAgICAgIH0KICAgICAgICBjaGF0cyA9IFsuLi5ieUlkLnZhbHVlcygpXS5zb3J0KChhLCBiKSA9PiAoYi51cGRhdGVkIHx8IDApIC0gKGEudXBkYXRlZCB8fCAwKSk7CiAgICAgICAgaWYgKGNoYXRzLmxlbmd0aCAmJiAhY2hhdHMuZmluZChjID0+IGMuaWQgPT09IGN1cnJlbnQuaWQpKSBjdXJyZW50ID0gY2hhdHNbMF07CiAgICAgICAgaWYgKHR5cGVvZiByZW5kZXJMaXN0ID09PSAiZnVuY3Rpb24iKSByZW5kZXJMaXN0KCk7CiAgICAgICAgaWYgKHR5cGVvZiByZW5kZXJDaGF0ID09PSAiZnVuY3Rpb24iKSByZW5kZXJDaGF0KCk7CiAgICAgIH0KICAgIH0gY2F0Y2gge30KICB9CgogIGFzeW5jIGZ1bmN0aW9uIHB1c2hDdXJyZW50Q2hhdCgpIHsKICAgIGlmICghY3VycmVudCB8fCAhY3VycmVudC5pZCB8fCAhY3VycmVudC5tZXNzYWdlcz8ubGVuZ3RoKSByZXR1cm47CiAgICB0cnkgewogICAgICBjb25zdCBzbGltID0gewogICAgICAgIC4uLmN1cnJlbnQsCiAgICAgICAgbWVzc2FnZXM6IGN1cnJlbnQubWVzc2FnZXMubWFwKG0gPT4KICAgICAgICAgIG0uZmlsZXMgPyB7IC4uLm0sIGZpbGVzOiBtLmZpbGVzLm1hcChmID0+IGYuaW1hZ2UgPyB7IG5hbWU6IGYubmFtZSwgaW1hZ2U6IHRydWUgfSA6IGYpIH0gOiBtCiAgICAgICAgKSwKICAgICAgfTsKICAgICAgYXdhaXQgbGFzQXBpKCIvYXBpL3dlYl9jaGF0cyIsIHsKICAgICAgICBtZXRob2Q6ICJQT1NUIiwKICAgICAgICBoZWFkZXJzOiB7ICJDb250ZW50LVR5cGUiOiAiYXBwbGljYXRpb24vanNvbiIgfSwKICAgICAgICBib2R5OiBKU09OLnN0cmluZ2lmeShzbGltKSwKICAgICAgfSk7CiAgICB9IGNhdGNoIHt9CiAgfQoKICAvLyBXcmFwIHBlcnNpc3QoKSB0byBhbHNvIHN5bmMgc2VwYXJhdGVkIHdlYl9jaGF0cyB0byBiYWNrZW5kCiAgaWYgKHR5cGVvZiBwZXJzaXN0ID09PSAiZnVuY3Rpb24iKSB7CiAgICBjb25zdCBfb3JpZ1BlcnNpc3QgPSBwZXJzaXN0OwogICAgcGVyc2lzdCA9IGZ1bmN0aW9uKCkgewogICAgICBfb3JpZ1BlcnNpc3QoKTsKICAgICAgY2xlYXJUaW1lb3V0KGxhc1N5bmNUaW1lcik7CiAgICAgIGxhc1N5bmNUaW1lciA9IHNldFRpbWVvdXQocHVzaEN1cnJlbnRDaGF0LCA3MDApOwogICAgfTsKICB9CgogIGFzeW5jIGZ1bmN0aW9uIG9wZW5Ta2lsbHMoKSB7CiAgICAkKCJsYXNTa2lsbHNPdmVybGF5IikuaGlkZGVuID0gZmFsc2U7CiAgICBjb25zdCBib3ggPSAkKCJsYXNTa2lsbHNMaXN0Iik7CiAgICBib3guaW5uZXJIVE1MID0gIjxzbWFsbD7guIHguLPguKXguLHguIfguYLguKvguKXguJQuLi48L3NtYWxsPiI7CiAgICB0cnkgewogICAgICBjb25zdCByID0gYXdhaXQgbGFzQXBpKCIvYXBpL3NraWxscyIsIHsgY2FjaGU6ICJuby1zdG9yZSIgfSk7CiAgICAgIGNvbnN0IGQgPSBhd2FpdCByLmpzb24oKTsKICAgICAgY29uc3QgaXRlbXMgPSBkLnNraWxscyB8fCBbXTsKICAgICAgaWYgKCFpdGVtcy5sZW5ndGgpIHsgYm94LmlubmVySFRNTCA9ICI8c21hbGw+4Lii4Lix4LiH4LmE4Lih4LmI4Lih4Li1IFNraWxsPC9zbWFsbD4iOyByZXR1cm47IH0KICAgICAgYm94LmlubmVySFRNTCA9ICIiOwogICAgICBmb3IgKGNvbnN0IHMgb2YgaXRlbXMpIHsKICAgICAgICBjb25zdCByb3cgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJkaXYiKTsKICAgICAgICByb3cuY2xhc3NOYW1lID0gImxhcy1saXN0LWl0ZW0iOwogICAgICAgIGNvbnN0IGluZm8gPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJkaXYiKTsKICAgICAgICBjb25zdCB0YWcgPSBzLmFsd2F5c19vbiA/ICcgPHNwYW4gc3R5bGU9ImZvbnQtc2l6ZToxMHB4O3BhZGRpbmc6MXB4IDZweDtib3JkZXItcmFkaXVzOjk5OXB4O2JhY2tncm91bmQ6IzA1OTY2OTtjb2xvcjojZmZmIj7guJXguLTguJTguJXguLHguKfguJfguLjguIHguITguLPguKrguLHguYjguIc8L3NwYW4+JyA6ICIiOwogICAgICAgIGluZm8uaW5uZXJIVE1MID0gYDxzdHJvbmc+JHtlc2Mocy5uYW1lKX08L3N0cm9uZz4ke3RhZ308c21hbGw+JHtlc2Mocy5kZXNjcmlwdGlvbiB8fCAiIil9PC9zbWFsbD5gOwogICAgICAgIHJvdy5hcHBlbmRDaGlsZChpbmZvKTsKICAgICAgICBpZiAoIXMuYWx3YXlzX29uKSB7CiAgICAgICAgICBjb25zdCBkZWwgPSBkb2N1bWVudC5jcmVhdGVFbGVtZW50KCJidXR0b24iKTsKICAgICAgICAgIGRlbC50eXBlID0gImJ1dHRvbiI7IGRlbC5jbGFzc05hbWUgPSAibGFzLWJ0biI7IGRlbC50ZXh0Q29udGVudCA9ICLguKXguJoiOwogICAgICAgICAgZGVsLm9uY2xpY2sgPSBhc3luYyAoKSA9PiB7CiAgICAgICAgICAgIGF3YWl0IGxhc0FwaShgL2FwaS9za2lsbHMvJHtlbmNvZGVVUklDb21wb25lbnQocy5uYW1lKX1gLCB7IG1ldGhvZDogIkRFTEVURSIgfSk7CiAgICAgICAgICAgIG9wZW5Ta2lsbHMoKTsKICAgICAgICAgIH07CiAgICAgICAgICByb3cuYXBwZW5kQ2hpbGQoZGVsKTsKICAgICAgICB9CiAgICAgICAgYm94LmFwcGVuZENoaWxkKHJvdyk7CiAgICAgIH0KICAgIH0gY2F0Y2ggKGUpIHsKICAgICAgYm94LmlubmVySFRNTCA9IGA8c21hbGwgc3R5bGU9ImNvbG9yOiNlZjQ0NDQiPuC5guC4q+C4peC4lOC5hOC4oeC5iOC4quC4s+C5gOC4o+C5h+C4iDogJHtlc2MoZS5tZXNzYWdlKX08L3NtYWxsPmA7CiAgICB9CiAgfQoKICBhc3luYyBmdW5jdGlvbiBvcGVuVGFza3MoKSB7CiAgICAkKCJsYXNUYXNrc092ZXJsYXkiKS5oaWRkZW4gPSBmYWxzZTsKICAgIGNvbnN0IGJveCA9ICQoImxhc1Rhc2tzTGlzdCIpOwogICAgYm94LmlubmVySFRNTCA9ICI8c21hbGw+4LiB4Liz4Lil4Lix4LiH4LmC4Lir4Lil4LiULi4uPC9zbWFsbD4iOwogICAgdHJ5IHsKICAgICAgY29uc3QgciA9IGF3YWl0IGxhc0FwaSgiL2FwaS90YXNrcyIsIHsgY2FjaGU6ICJuby1zdG9yZSIgfSk7CiAgICAgIGNvbnN0IGQgPSBhd2FpdCByLmpzb24oKTsKICAgICAgY29uc3QgaXRlbXMgPSBkLnRhc2tzIHx8IChBcnJheS5pc0FycmF5KGQpID8gZCA6IFtdKTsKICAgICAgaWYgKCFpdGVtcy5sZW5ndGgpIHsgYm94LmlubmVySFRNTCA9ICI8c21hbGw+4Lii4Lix4LiH4LmE4Lih4LmI4Lih4Li14LiH4Liy4LiZ4LiC4LmJ4Liy4Lih4LiE4Li34LiZL+C4reC4seC4leC5guC4meC4oeC4seC4leC4tDwvc21hbGw+IjsgcmV0dXJuOyB9CiAgICAgIGJveC5pbm5lckhUTUwgPSAiIjsKICAgICAgZm9yIChjb25zdCB0IG9mIGl0ZW1zKSB7CiAgICAgICAgY29uc3Qgcm93ID0gZG9jdW1lbnQuY3JlYXRlRWxlbWVudCgiZGl2Iik7CiAgICAgICAgcm93LmNsYXNzTmFtZSA9ICJsYXMtbGlzdC1pdGVtIjsKICAgICAgICByb3cuaW5uZXJIVE1MID0gYDxkaXY+PHN0cm9uZz4ke2VzYyh0LnRpdGxlIHx8IHQuaWQgfHwgIlRhc2siKX08L3N0cm9uZz48c21hbGw+4Liq4LiW4Liy4LiZ4LiwOiAke2VzYyh0LnN0YXR1cyB8fCAiLSIpfSDCtyDguILguLHguYnguJnguJXguK3guJk6ICR7ZXNjKFN0cmluZyh0LnN0ZXBzX2RvbmUgPz8gdC5zdGVwID8/IDApKX08L3NtYWxsPjwvZGl2PmA7CiAgICAgICAgYm94LmFwcGVuZENoaWxkKHJvdyk7CiAgICAgIH0KICAgIH0gY2F0Y2ggKGUpIHsKICAgICAgYm94LmlubmVySFRNTCA9IGA8c21hbGwgc3R5bGU9ImNvbG9yOiNlZjQ0NDQiPuC5guC4q+C4peC4lOC5hOC4oeC5iOC4quC4s+C5gOC4o+C5h+C4iDogJHtlc2MoZS5tZXNzYWdlKX08L3NtYWxsPmA7CiAgICB9CiAgfQoKICBmdW5jdGlvbiBlc2MocykgeyByZXR1cm4gU3RyaW5nKHMpLnJlcGxhY2UoL1smPD4iJ10vZywgYyA9PiAoeyAiJiI6IiZhbXA7IiwiPCI6IiZsdDsiLCI+IjoiJmd0OyIsJyInOiImcXVvdDsiLCInIjoiJiMzOTsiIH1bY10pKTsgfQoKICAkKCJsYXNNb2RlQnRuIik/LmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgdG9nZ2xlTW9kZSk7CiAgJCgibGFzU2tpbGxzQnRuIik/LmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgb3BlblNraWxscyk7CiAgJCgibGFzU2tpbGxzQ2xvc2UiKT8uYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiAkKCJsYXNTa2lsbHNPdmVybGF5IikuaGlkZGVuID0gdHJ1ZSk7CiAgJCgibGFzVGFza3NCdG4iKT8uYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCBvcGVuVGFza3MpOwogICQoImxhc1Rhc2tzQ2xvc2UiKT8uYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiAkKCJsYXNUYXNrc092ZXJsYXkiKS5oaWRkZW4gPSB0cnVlKTsKCiAgJCgibGFzU2tpbGxGb3JtIik/LmFkZEV2ZW50TGlzdGVuZXIoInN1Ym1pdCIsIGFzeW5jIGUgPT4gewogICAgZS5wcmV2ZW50RGVmYXVsdCgpOwogICAgY29uc3QgbmFtZSA9ICQoImxhc1NraWxsTmFtZSIpLnZhbHVlLnRyaW0oKTsKICAgIGNvbnN0IGRlc2NyaXB0aW9uID0gJCgibGFzU2tpbGxEZXNjIikudmFsdWUudHJpbSgpOwogICAgY29uc3QgY29udGVudCA9ICQoImxhc1NraWxsQm9keSIpLnZhbHVlLnRyaW0oKTsKICAgIGlmICghbmFtZSB8fCAhY29udGVudCkgcmV0dXJuOwogICAgY29uc3QgciA9IGF3YWl0IGxhc0FwaSgiL2FwaS9za2lsbHMiLCB7CiAgICAgIG1ldGhvZDogIlBPU1QiLAogICAgICBoZWFkZXJzOiB7ICJDb250ZW50LVR5cGUiOiAiYXBwbGljYXRpb24vanNvbiIgfSwKICAgICAgYm9keTogSlNPTi5zdHJpbmdpZnkoeyBuYW1lLCBkZXNjcmlwdGlvbiwgY29udGVudCB9KSwKICAgIH0pOwogICAgaWYgKHIub2spIHsKICAgICAgJCgibGFzU2tpbGxOYW1lIikudmFsdWUgPSAiIjsgJCgibGFzU2tpbGxEZXNjIikudmFsdWUgPSAiIjsgJCgibGFzU2tpbGxCb2R5IikudmFsdWUgPSAiIjsKICAgICAgbm90aWZ5KGDguJrguLHguJnguJfguLbguIEgU2tpbGwgIiR7bmFtZX0iIOC5geC4peC5ieC4p2ApOwogICAgICBvcGVuU2tpbGxzKCk7CiAgICB9IGVsc2Ugbm90aWZ5KCLguJrguLHguJnguJfguLbguIEgU2tpbGwg4LmE4Lih4LmI4Liq4Liz4LmA4Lij4LmH4LiIIiwgdHJ1ZSk7CiAgfSk7CgogICQoImxhc0xvZ2luRm9ybSIpPy5hZGRFdmVudExpc3RlbmVyKCJzdWJtaXQiLCBhc3luYyBlID0+IHsKICAgIGUucHJldmVudERlZmF1bHQoKTsKICAgIGUuc3RvcFByb3BhZ2F0aW9uKCk7CiAgICBjb25zdCBwdyA9ICgkKCJsYXNMb2dpblB3Iik/LnZhbHVlIHx8ICIiKS50cmltKCk7CiAgICBjb25zdCByID0gYXdhaXQgbGFzQXBpKCIvYXBpL2xvZ2luIiwgewogICAgICBtZXRob2Q6ICJQT1NUIiwKICAgICAgaGVhZGVyczogeyAiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24iIH0sCiAgICAgIGJvZHk6IEpTT04uc3RyaW5naWZ5KHsgcGFzc3dvcmQ6IHB3IH0pLAogICAgfSk7CiAgICBjb25zdCBkID0gYXdhaXQgci5qc29uKCkuY2F0Y2goKCkgPT4gKHt9KSk7CiAgICBpZiAoci5vayAmJiBkLm9rICE9PSBmYWxzZSkgewogICAgICBpZiAoZC50b2tlbikgeyB0cnkgeyBzZXNzaW9uU3RvcmFnZS5zZXRJdGVtKCJsYXNfdG9rZW4iLCBkLnRva2VuKTsgfSBjYXRjaCB7fSB9CiAgICAgICQoImxhc0xvZ2luT3ZlcmxheSIpLmhpZGRlbiA9IHRydWU7CiAgICAgICQoImxhc0xvZ2luRXJyIikuaGlkZGVuID0gdHJ1ZTsKICAgICAgJCgibGFzTG9naW5QdyIpLnZhbHVlID0gIiI7CiAgICAgIHN5bmNNb2RlKCk7IGxvYWRXZWJDaGF0c0Zyb21TZXJ2ZXIoKTsKICAgICAgaWYgKHR5cGVvZiBTQiAhPT0gInVuZGVmaW5lZCIpIFNCLmNoZWNrKCk7CiAgICAgIGlmICh0eXBlb2YgY2hlY2tIZWFsdGggPT09ICJmdW5jdGlvbiIpIGNoZWNrSGVhbHRoKCk7CiAgICAgIGlmICh0eXBlb2YgcmVmcmVzaFNhbmRib3ggPT09ICJmdW5jdGlvbiIpIHJlZnJlc2hTYW5kYm94KCk7CiAgICAgIGlmICh0eXBlb2Ygd2luZG93Ll9fbGFzUmVmcmVzaFN5c0JhciA9PT0gImZ1bmN0aW9uIikgd2luZG93Ll9fbGFzUmVmcmVzaFN5c0JhcigpOwogICAgfSBlbHNlIHsKICAgICAgJCgibGFzTG9naW5FcnIiKS50ZXh0Q29udGVudCA9ICLguKPguKvguLHguKrguJzguYjguLLguJnguYTguKHguYjguJbguLnguIHguJXguYnguK3guIciOwogICAgICAkKCJsYXNMb2dpbkVyciIpLmhpZGRlbiA9IGZhbHNlOwogICAgfQogIH0pOwoKICAkKCJsYXNMb2dvdXRCdG4iKT8uYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCBhc3luYyAoKSA9PiB7CiAgICBhd2FpdCBsYXNBcGkoIi9hcGkvbG9nb3V0IiwgeyBtZXRob2Q6ICJQT1NUIiB9KS5jYXRjaCgoKSA9PiB7fSk7IHRyeSB7IHNlc3Npb25TdG9yYWdlLnJlbW92ZUl0ZW0oImxhc190b2tlbiIpOyB9IGNhdGNoIHt9CiAgICBsb2NhdGlvbi5yZWxvYWQoKTsKICB9KTsKCiAgLy8gTm90aWZ5ICsgc29mdCBjaGltZSB3aGVuIGFzc2lzdGFudCBmaW5pc2hlcyBzdHJlYW1pbmcgKGRldGVjdGVkIHZpYSAjc2VuZCBzdG9wcGluZyBidXN5IHN0YXRlKQogIGxldCB3YXNCdXN5ID0gZmFsc2U7CiAgc2V0SW50ZXJ2YWwoKCkgPT4gewogICAgY29uc3QgYnVzeSA9IGRvY3VtZW50LmJvZHkuY2xhc3NMaXN0LmNvbnRhaW5zKCJidXN5IikgfHwgISFjb250cm9sbGVyOwogICAgaWYgKHdhc0J1c3kgJiYgIWJ1c3kpIHsKICAgICAgbGFzQ2hpbWUoKTsKICAgICAgaWYgKGRvY3VtZW50LmhpZGRlbiAmJiAiTm90aWZpY2F0aW9uIiBpbiB3aW5kb3cgJiYgTm90aWZpY2F0aW9uLnBlcm1pc3Npb24gPT09ICJncmFudGVkIikgewogICAgICAgIG5ldyBOb3RpZmljYXRpb24oIkxvY2FsQUkg4LiV4Lit4Lia4LmA4Liq4Lij4LmH4LiI4LmB4Lil4LmJ4LinIiwgeyBib2R5OiBjdXJyZW50Py50aXRsZSB8fCAi4LmA4Lib4Li04LiU4Lir4LiZ4LmJ4Liy4LmA4Lin4LmH4Lia4LmA4Lie4Li34LmI4Lit4LiU4Li54LiE4Liz4LiV4Lit4LiaIiB9KTsKICAgICAgfQogICAgfQogICAgd2FzQnVzeSA9IGJ1c3k7CiAgfSwgNjAwKTsKCiAgLy8gSW5pdAogIChhc3luYyAoKSA9PiB7CiAgICBjb25zdCBvayA9IGF3YWl0IGNoZWNrQXV0aCgpOwogICAgaWYgKG9rKSB7CiAgICAgIHN5bmNNb2RlKCk7CiAgICAgIGxvYWRXZWJDaGF0c0Zyb21TZXJ2ZXIoKTsKICAgICAgaWYgKHR5cGVvZiBTQiAhPT0gInVuZGVmaW5lZCIpIFNCLmNoZWNrKCk7CiAgICB9CiAgfSkoKTsKfSkoKTsKCgovKiA9PT0gTG9jYWxBSSB2MTA6IE1pbmVjcmFmdC1zdHlsZSBgL2AgQ29tbWFuZCBBdXRvY29tcGxldGUgKyBNZXNzYWdlIFF1ZXVlID09PSAqLwooZnVuY3Rpb24oKSB7CiAgY29uc3QgU0xBU0hfQ01EUyA9IFsKICAgIHsgY21kOiAiL25ldyIsIGRlc2M6ICLguYDguKPguLTguYjguKHguYHguIrguJXguYPguKvguKHguYgiIH0sCiAgICB7IGNtZDogIi9tb2RlIHNhZmUiLCBkZXNjOiAi4Liq4Lil4Lix4Lia4LmA4Lib4LmH4LiZ4LmC4Lir4Lih4LiUIFNBRkUgKOC4guC4reC4ouC4t+C4meC4ouC4seC4meC4hOC4s+C4quC4seC5iOC4h+C5gOC4quC4teC5iOC4ouC4hykiIH0sCiAgICB7IGNtZDogIi9tb2RlIGF1dG8iLCBkZXNjOiAi4Liq4Lil4Lix4Lia4LmA4Lib4LmH4LiZ4LmC4Lir4Lih4LiUIEFVVE8gKOC4l+C4s+C4h+C4suC4meC4reC4tOC4quC4o+C4sOC5gOC4leC5h+C4oeC4l+C4teC5iCkiIH0sCiAgICB7IGNtZDogIi90dXJibyIsIGRlc2M6ICLguYDguJvguLTguJTguYLguKvguKHguJQgVFVSQk8g4LmD4Lir4LmJ4Lia4Lit4LiX4LiX4Liz4LiH4Liy4LiZ4LmA4Lij4LmH4Lin4Liq4Li44LiUICjguKPguLHguJkgVG9vbCDguILguJnguLLguJkpIiB9LAogICAgeyBjbWQ6ICIvaHlwZXIiLCBkZXNjOiAi4LmA4Lib4Li04LiU4LmC4Lir4Lih4LiUIEhZUEVSICjguJfguLPguJXguYjguK3guYDguJnguLfguYjguK3guIcgKyDguJXguKPguKfguIjguKPguLHguJkgKyDguYLguITguKXguJnguJrguK3guJfguIrguYjguKfguKIpIiB9LAogICAgeyBjbWQ6ICIvbm9ybWFsIiwgZGVzYzogIuC4geC4peC4seC4muC5gOC4m+C5h+C4meC5guC4q+C4oeC4lOC4hOC4p+C4suC4oeC5gOC4o+C5h+C4p+C4m+C4geC4leC4tCIgfSwKICAgIHsgY21kOiAiL3NraWxscyIsIGRlc2M6ICLguYDguJvguLTguJTguKvguJnguYnguLLguJXguYjguLLguIfguIjguLHguJTguIHguLLguKMgU2tpbGxzICjguJXguLTguJTguJXguLHguKcgJiDguYDguKPguLXguKLguJnguKPguLnguYnguYDguJ7guLTguYjguKEpIiB9LAogICAgeyBjbWQ6ICIvdGFza3MiLCBkZXNjOiAi4LiU4Li54LiH4Liy4LiZ4Lit4Lix4LiV4LmC4LiZ4Lih4Lix4LiV4Li0IC8g4LiC4LmJ4Liy4Lih4LiE4Li34LiZIiB9LAogICAgeyBjbWQ6ICIvc3RhdHVzIiwgZGVzYzogIuC4lOC4ueC4quC4luC4suC4meC4sOC4o+C4sOC4muC4muC4l+C4seC5ieC4h+C4q+C4oeC4lCAoQ2xhdWRlIENvZGUgTW9kZSkiIH0sCiAgICB7IGNtZDogIi9kb2N0b3IiLCBkZXNjOiAi4LiV4Lij4Lin4LiI4Liq4Li44LiC4Lig4Liy4Lie4Lij4Liw4Lia4LiaLCBTYW5kYm94LCBTa2lsbHMg4LmB4Lil4LiwIFJTQSIgfSwKICAgIHsgY21kOiAiL2RpZmYiLCBkZXNjOiAi4LiU4Li54LmE4Lif4Lil4LmM4LiX4Li14LmI4LmB4LiB4LmJ4LmE4LiC4Lil4LmI4Liy4Liq4Li44LiU4LmD4LiZIFdvcmtzcGFjZSIgfSwKICAgIHsgY21kOiAiL3VwZGF0ZSIsIGRlc2M6ICLguJXguKPguKfguIjguYDguKfguK3guKPguYzguIrguLHguJkgJiDguK3guLHguJvguYDguJTguJXguKPguLDguJrguJrguJ7guKPguYnguK3guKHguKrguLPguKPguK3guIfguYTguJ/guKXguYzguK3guLHguJXguYLguJnguKHguLHguJXguLQiIH0sCiAgICB7IGNtZDogIi90ZWxlbWV0cnkiLCBkZXNjOiAi4LiU4Li54Liq4LiW4Li04LiV4Li04LiB4Liy4Lij4Lij4Lix4LiZLCBUb29sIENhbGxzIOC5geC4peC4sCBUb2tlbiDguJfguLXguYjguJvguKPguLDguKvguKLguLHguJQiIH0sCiAgICB7IGNtZDogIi9yc2EiLCBkZXNjOiAi4LmA4Lib4Li04LiU4Lir4LiZ4LmJ4Liy4LiV4LmI4Liy4LiH4LmA4LiC4LmJ4Liy4Lij4Lir4Lix4Liq4LmB4LiK4LiXIFJTQS0yMDQ4ICYg4LiV4Lix4Lin4LiW4Lit4LiU4Lij4Lir4Lix4LiqIiB9LAogICAgeyBjbWQ6ICIvd3MiLCBkZXNjOiAi4LmA4Lib4Li04LiU4LmB4Lic4LiHIFdvcmtzcGFjZSAvIFNhbmRib3giIH0sCiAgICB7IGNtZDogIi9ydW4gIiwgZGVzYzogIuC4quC4seC5iOC4h+C5g+C4q+C5iSBBSSDguYDguILguLXguKLguJnguYHguKXguLDguKPguLHguJnguJfguJTguKrguK3guJrguYLguITguYnguJTguYPguJkgU2FuZGJveCIgfSwKICAgIHsgY21kOiAiL2tiIiwgZGVzYzogIuC5guC4q+C4peC4lOC4hOC4p+C4suC4oeC4o+C4ueC5iSBXaW5kb3dzIEtCICh3aW5kb3dzLWtiKSIgfSwKICAgIHsgY21kOiAiL3RoZW1lIiwgZGVzYzogIuC4quC4peC4seC4muC4mOC4teC4oeC4quC4p+C5iOC4suC4hyAvIOC4oeC4t+C4lCIgfSwKICAgIHsgY21kOiAiL2V4cG9ydCIsIGRlc2M6ICLguKrguYjguIfguK3guK3guIHguJvguKPguLDguKfguLHguJXguLTguYHguIrguJXguJvguLHguIjguIjguLjguJrguLHguJkiIH0sCiAgICB7IGNtZDogIi9oZWxwIiwgZGVzYzogIuC5geC4quC4lOC4h+C4o+C4suC4ouC4geC4suC4o+C4hOC4s+C4quC4seC5iOC4hyAvIOC4l+C4seC5ieC4h+C4q+C4oeC4lCIgfSwKICBdOwoKICBjb25zdCBpbnAgPSAkKCJpbnB1dCIpOwogIGNvbnN0IG1lbnUgPSAkKCJsYXNTbGFzaE1lbnUiKTsKICBsZXQgbWF0Y2hlcyA9IFtdOwogIGxldCBhY3RpdmVJZHggPSAwOwoKICB3aW5kb3cuX19sYXNRdWV1ZSA9IHdpbmRvdy5fX2xhc1F1ZXVlIHx8IFtdOwogIHdpbmRvdy5fX2xhc1VwZGF0ZVF1ZXVlID0gZnVuY3Rpb24oKSB7CiAgICBjb25zdCBiID0gJCgibGFzUXVldWVCYWRnZSIpOwogICAgaWYgKCFiKSByZXR1cm47CiAgICBpZiAoIXdpbmRvdy5fX2xhc1F1ZXVlLmxlbmd0aCkgeyBiLmhpZGRlbiA9IHRydWU7IGIudGV4dENvbnRlbnQgPSAiIjsgcmV0dXJuOyB9CiAgICBiLmhpZGRlbiA9IGZhbHNlOwogICAgYi50ZXh0Q29udGVudCA9IGDguKPguK3guKrguYjguIfguJXguYjguK0gJHt3aW5kb3cuX19sYXNRdWV1ZS5sZW5ndGh9IOC4guC5ieC4reC4hOC4p+C4suC4oSAo4Lie4Li04Lih4Lie4LmM4LiV4LmI4Lit4LmE4LiU4LmJ4LiV4Lil4Lit4LiUKWA7CiAgfTsKCiAgZnVuY3Rpb24gY2xvc2VNZW51KCkgewogICAgaWYgKCFtZW51KSByZXR1cm47CiAgICBtZW51LmhpZGRlbiA9IHRydWU7CiAgICBtYXRjaGVzID0gW107CiAgICBhY3RpdmVJZHggPSAwOwogIH0KCiAgZnVuY3Rpb24gcmVuZGVyTWVudSgpIHsKICAgIGlmICghbWVudSB8fCAhaW5wKSByZXR1cm47CiAgICBjb25zdCB2YWwgPSBpbnAudmFsdWU7CiAgICBpZiAoIXZhbC5zdGFydHNXaXRoKCIvIikgfHwgdmFsLmluY2x1ZGVzKCJcbiIpKSB7IGNsb3NlTWVudSgpOyByZXR1cm47IH0KICAgIGNvbnN0IHEgPSB2YWwudG9Mb3dlckNhc2UoKTsKICAgIG1hdGNoZXMgPSBTTEFTSF9DTURTLmZpbHRlcihjID0+IGMuY21kLnRvTG93ZXJDYXNlKCkuc3RhcnRzV2l0aChxKSB8fCBjLmRlc2MudG9Mb3dlckNhc2UoKS5pbmNsdWRlcyhxLnNsaWNlKDEpKSk7CiAgICBpZiAoIW1hdGNoZXMubGVuZ3RoKSB7IGNsb3NlTWVudSgpOyByZXR1cm47IH0KICAgIGlmIChhY3RpdmVJZHggPj0gbWF0Y2hlcy5sZW5ndGgpIGFjdGl2ZUlkeCA9IDA7CiAgICBtZW51LmlubmVySFRNTCA9ICIiOwogICAgbWF0Y2hlcy5mb3JFYWNoKChpdGVtLCBpKSA9PiB7CiAgICAgIGNvbnN0IGJ0biA9IGRvY3VtZW50LmNyZWF0ZUVsZW1lbnQoImJ1dHRvbiIpOwogICAgICBidG4udHlwZSA9ICJidXR0b24iOwogICAgICBidG4uY2xhc3NOYW1lID0gImxhcy1zbGFzaC1pdGVtIiArIChpID09PSBhY3RpdmVJZHggPyAiIGFjdGl2ZSIgOiAiIik7CiAgICAgIGJ0bi5pbm5lckhUTUwgPSBgPHNwYW4gY2xhc3M9Imxhcy1zbGFzaC1jbWQiPiR7aXRlbS5jbWR9PC9zcGFuPjxzcGFuIGNsYXNzPSJsYXMtc2xhc2gtZGVzYyI+JHtpdGVtLmRlc2N9PC9zcGFuPmA7CiAgICAgIGJ0bi5vbm1vdXNlZG93biA9IGUgPT4gewogICAgICAgIGUucHJldmVudERlZmF1bHQoKTsKICAgICAgICBwaWNrKGl0ZW0pOwogICAgICB9OwogICAgICBtZW51LmFwcGVuZENoaWxkKGJ0bik7CiAgICB9KTsKICAgIG1lbnUuaGlkZGVuID0gZmFsc2U7CiAgfQoKICBmdW5jdGlvbiBwaWNrKGl0ZW0pIHsKICAgIGlucC52YWx1ZSA9IGl0ZW0uY21kOwogICAgZ3JvdygpOwogICAgY2xvc2VNZW51KCk7CiAgICBpbnAuZm9jdXMoKTsKICAgIGlmICghaXRlbS5jbWQuZW5kc1dpdGgoIiAiKSkgewogICAgICBpZiAod2luZG93Ll9fbGFzSGFuZGxlU2xhc2goaXRlbS5jbWQpKSB7CiAgICAgICAgaW5wLnZhbHVlID0gIiI7CiAgICAgICAgZ3JvdygpOwogICAgICB9CiAgICB9CiAgfQoKICB3aW5kb3cuX19sYXNIYW5kbGVTbGFzaCA9IGZ1bmN0aW9uKHJhdykgewogICAgY29uc3QgdCA9IChyYXcgfHwgIiIpLnRyaW0oKTsKICAgIGlmICghdC5zdGFydHNXaXRoKCIvIikpIHJldHVybiBmYWxzZTsKICAgIGlmICh0ID09PSAiL25ldyIpIHsgJCgibmV3Q2hhdCIpPy5jbGljaygpOyByZXR1cm4gdHJ1ZTsgfQogICAgaWYgKHQgPT09ICIvbW9kZSBzYWZlIikgewogICAgICBmZXRjaChhcGlCYXNlKGNmZykgKyAiL2FwaS9tb2RlIiwgeyBtZXRob2Q6ICJQT1NUIiwgY3JlZGVudGlhbHM6ICJpbmNsdWRlIiwgaGVhZGVyczogeyAiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24iIH0sIGJvZHk6IEpTT04uc3RyaW5naWZ5KHsgbW9kZTogInNhZmUiIH0pIH0pCiAgICAgICAgLnRoZW4oKCkgPT4geyBjb25zdCBiID0gJCgibGFzTW9kZUJ0biIpOyBpZiAoYikgeyBiLnRleHRDb250ZW50ID0gIlNBRkUiOyBiLmNsYXNzTmFtZSA9ICJsYXMtYnRuIHNhZmUiOyB9IG5vdGlmeSgi4Liq4Lil4Lix4Lia4LmA4Lib4LmH4LiZ4LmC4Lir4Lih4LiUIFNBRkUg4LmB4Lil4LmJ4LinIik7IH0pOwogICAgICByZXR1cm4gdHJ1ZTsKICAgIH0KICAgIGlmICh0ID09PSAiL21vZGUgYXV0byIpIHsKICAgICAgZmV0Y2goYXBpQmFzZShjZmcpICsgIi9hcGkvbW9kZSIsIHsgbWV0aG9kOiAiUE9TVCIsIGNyZWRlbnRpYWxzOiAiaW5jbHVkZSIsIGhlYWRlcnM6IHsgIkNvbnRlbnQtVHlwZSI6ICJhcHBsaWNhdGlvbi9qc29uIiB9LCBib2R5OiBKU09OLnN0cmluZ2lmeSh7IG1vZGU6ICJhdXRvIiB9KSB9KQogICAgICAgIC50aGVuKCgpID0+IHsgY29uc3QgYiA9ICQoImxhc01vZGVCdG4iKTsgaWYgKGIpIHsgYi50ZXh0Q29udGVudCA9ICJBVVRPIjsgYi5jbGFzc05hbWUgPSAibGFzLWJ0biBhdXRvIjsgfSBub3RpZnkoIuC4quC4peC4seC4muC5gOC4m+C5h+C4meC5guC4q+C4oeC4lCBBVVRPIOC5geC4peC5ieC4pyIpOyB9KTsKICAgICAgcmV0dXJuIHRydWU7CiAgICB9CiAgICBpZiAodCA9PT0gIi9za2lsbHMiKSB7ICQoImxhc1NraWxsc0J0biIpPy5jbGljaygpOyByZXR1cm4gdHJ1ZTsgfQogICAgaWYgKHQgPT09ICIvdGFza3MiKSB7ICQoImxhc1Rhc2tzQnRuIik/LmNsaWNrKCk7IHJldHVybiB0cnVlOyB9CiAgICBpZiAodCA9PT0gIi90dXJibyIgfHwgdCA9PT0gIi9mYXN0IikgeyBpZiAodHlwZW9mIHdpbmRvdy5fX2xhc1NldFNwZWVkID09PSAiZnVuY3Rpb24iKSB3aW5kb3cuX19sYXNTZXRTcGVlZCgidHVyYm8iKTsgcmV0dXJuIHRydWU7IH0KICAgIGlmICh0ID09PSAiL2h5cGVyIikgeyBpZiAodHlwZW9mIHdpbmRvdy5fX2xhc1NldFNwZWVkID09PSAiZnVuY3Rpb24iKSB3aW5kb3cuX19sYXNTZXRTcGVlZCgiaHlwZXIiKTsgcmV0dXJuIHRydWU7IH0KICAgIGlmICh0ID09PSAiL25vcm1hbCIpIHsgaWYgKHR5cGVvZiB3aW5kb3cuX19sYXNTZXRTcGVlZCA9PT0gImZ1bmN0aW9uIikgd2luZG93Ll9fbGFzU2V0U3BlZWQoIm5vcm1hbCIpOyByZXR1cm4gdHJ1ZTsgfQogICAgaWYgKHQgPT09ICIvc3RhdHVzIiB8fCB0ID09PSAiL2RvY3RvciIpIHsgJCgibGFzU3lzQnRuIik/LmNsaWNrKCk7IHJldHVybiB0cnVlOyB9CiAgICBpZiAodCA9PT0gIi9kaWZmIiB8fCB0ID09PSAiL3VwZGF0ZSIgfHwgdCA9PT0gIi90ZWxlbWV0cnkiKSB7ICQoImxhc1N5c0J0biIpPy5jbGljaygpOyByZXR1cm4gdHJ1ZTsgfQogICAgaWYgKHQgPT09ICIvcnNhIikgeyAkKCJsYXNSc2FCdG4iKT8uY2xpY2soKTsgcmV0dXJuIHRydWU7IH0KICAgIGlmICh0ID09PSAiL3dzIikgeyAkKCJ3c0J0biIpPy5jbGljaygpOyByZXR1cm4gdHJ1ZTsgfQogICAgaWYgKHQgPT09ICIvdGhlbWUiKSB7ICQoInRoZW1lIik/LmNsaWNrKCk7IHJldHVybiB0cnVlOyB9CiAgICBpZiAodCA9PT0gIi9leHBvcnQiKSB7CiAgICAgIGNvbnN0IGJ0biA9IGRvY3VtZW50LnF1ZXJ5U2VsZWN0b3IoIiNleHBvcnRCdG4sIFtkYXRhLWFjdGlvbj0nZXhwb3J0J10iKTsKICAgICAgaWYgKGJ0bikgYnRuLmNsaWNrKCk7IGVsc2Ugbm90aWZ5KCLguYPguIrguYnguYDguKHguJnguLnguILguYnguLLguIfguIvguYnguLLguKLguYDguJ7guLfguYjguK3guKrguYjguIfguK3guK3guIHguYHguIrguJUiKTsKICAgICAgcmV0dXJuIHRydWU7CiAgICB9CiAgICBpZiAodCA9PT0gIi9rYiIpIHsKICAgICAgaW5wLnZhbHVlID0gIuC4iuC5iOC4p+C4ouC5guC4q+C4peC4lCBza2lsbCB3aW5kb3dzLWtiIOC5geC4peC4sOC4nuC4o+C5ieC4reC4oeC4leC4reC4muC4hOC4s+C4luC4suC4oSBXaW5kb3dzIjsKICAgICAgcmV0dXJuIGZhbHNlOwogICAgfQogICAgaWYgKHQgPT09ICIvaGVscCIpIHsKICAgICAgbm90aWZ5KFNMQVNIX0NNRFMubWFwKGMgPT4gYy5jbWQudHJpbSgpKS5qb2luKCIgwrcgIikpOwogICAgICByZXR1cm4gdHJ1ZTsKICAgIH0KICAgIGlmICh0LnN0YXJ0c1dpdGgoIi9ydW4gIikpIHsKICAgICAgcmV0dXJuIGZhbHNlOyAvLyBMZXQgQUkgcmVjZWl2ZSB0aGUgcHJvbXB0IGFuZCBydW4gaW4gU2FuZGJveAogICAgfQogICAgcmV0dXJuIGZhbHNlOwogIH07CgogIGlmIChpbnApIHsKICAgIGlucC5hZGRFdmVudExpc3RlbmVyKCJpbnB1dCIsIHJlbmRlck1lbnUpOwogICAgaW5wLmFkZEV2ZW50TGlzdGVuZXIoImZvY3VzIiwgKCkgPT4geyBpZiAoaW5wLnZhbHVlLnN0YXJ0c1dpdGgoIi8iKSkgcmVuZGVyTWVudSgpOyB9KTsKICAgIGlucC5hZGRFdmVudExpc3RlbmVyKCJibHVyIiwgKCkgPT4gc2V0VGltZW91dChjbG9zZU1lbnUsIDE0MCkpOwogICAgaW5wLmFkZEV2ZW50TGlzdGVuZXIoImtleWRvd24iLCBlID0+IHsKICAgICAgaWYgKCFtZW51IHx8IG1lbnUuaGlkZGVuIHx8ICFtYXRjaGVzLmxlbmd0aCkgcmV0dXJuOwogICAgICBpZiAoZS5rZXkgPT09ICJBcnJvd0Rvd24iKSB7IGUucHJldmVudERlZmF1bHQoKTsgZS5zdG9wUHJvcGFnYXRpb24oKTsgYWN0aXZlSWR4ID0gKGFjdGl2ZUlkeCArIDEpICUgbWF0Y2hlcy5sZW5ndGg7IHJlbmRlck1lbnUoKTsgfQogICAgICBlbHNlIGlmIChlLmtleSA9PT0gIkFycm93VXAiKSB7IGUucHJldmVudERlZmF1bHQoKTsgZS5zdG9wUHJvcGFnYXRpb24oKTsgYWN0aXZlSWR4ID0gKGFjdGl2ZUlkeCAtIDEgKyBtYXRjaGVzLmxlbmd0aCkgJSBtYXRjaGVzLmxlbmd0aDsgcmVuZGVyTWVudSgpOyB9CiAgICAgIGVsc2UgaWYgKGUua2V5ID09PSAiVGFiIikgeyBlLnByZXZlbnREZWZhdWx0KCk7IGUuc3RvcFByb3BhZ2F0aW9uKCk7IHBpY2sobWF0Y2hlc1thY3RpdmVJZHhdKTsgfQogICAgICBlbHNlIGlmIChlLmtleSA9PT0gIkVzY2FwZSIpIHsgZS5wcmV2ZW50RGVmYXVsdCgpOyBlLnN0b3BQcm9wYWdhdGlvbigpOyBjbG9zZU1lbnUoKTsgfQogICAgICBlbHNlIGlmIChlLmtleSA9PT0gIkVudGVyIiAmJiAhZS5zaGlmdEtleSkgewogICAgICAgIGNvbnN0IGN1ciA9IG1hdGNoZXNbYWN0aXZlSWR4XTsKICAgICAgICBpZiAoY3VyICYmIGlucC52YWx1ZS50cmltKCkgIT09IGN1ci5jbWQudHJpbSgpKSB7CiAgICAgICAgICBlLnByZXZlbnREZWZhdWx0KCk7IGUuc3RvcFByb3BhZ2F0aW9uKCk7IHBpY2soY3VyKTsKICAgICAgICB9IGVsc2UgewogICAgICAgICAgY2xvc2VNZW51KCk7CiAgICAgICAgfQogICAgICB9CiAgICB9LCB0cnVlKTsKICB9CgogIC8vIEF1dG8tc2VuZCBxdWV1ZWQgbWVzc2FnZXMgd2hlbiBBSSBmaW5pc2hlcyByZXBseWluZwogIHNldEludGVydmFsKCgpID0+IHsKICAgIGlmICghY29udHJvbGxlciAmJiAhcmVhZGluZyAmJiB3aW5kb3cuX19sYXNRdWV1ZS5sZW5ndGggPiAwKSB7CiAgICAgIGNvbnN0IG5leHQgPSB3aW5kb3cuX19sYXNRdWV1ZS5zaGlmdCgpOwogICAgICB3aW5kb3cuX19sYXNVcGRhdGVRdWV1ZSgpOwogICAgICBpZiAoQXJyYXkuaXNBcnJheShuZXh0LmZpbGVzKSAmJiBuZXh0LmZpbGVzLmxlbmd0aCkgcGVuZGluZyA9IG5leHQuZmlsZXM7CiAgICAgIHNlbmQobmV4dC50ZXh0IHx8ICIiKTsKICAgIH0KICAgIGlmIChpbnAgJiYgaW5wLmRpc2FibGVkKSBpbnAuZGlzYWJsZWQgPSBmYWxzZTsKICB9LCA0NTApOwp9KSgpOwoKCi8qID09PSBMb2NhbEFJIHYxMTogUlNBLTIwNDggRW5jcnlwdGlvbiAmIERlY3J5cHRvciBNb2RhbCA9PT0gKi8KKGZ1bmN0aW9uKCkgewogIGNvbnN0IGFwaSA9IChwLCBvID0ge30pID0+IGZldGNoKGFwaUJhc2UoY2ZnKSArIHAsIHsgY3JlZGVudGlhbHM6ICJpbmNsdWRlIiwgLi4ubyB9KTsKICBhc3luYyBmdW5jdGlvbiBvcGVuUnNhTW9kYWwoKSB7CiAgICAkKCJsYXNSc2FPdmVybGF5IikuaGlkZGVuID0gZmFsc2U7CiAgICBjb25zdCBzdCA9ICQoImxhc1JzYVN0YXR1cyIpOwogICAgc3QudGV4dENvbnRlbnQgPSAi4LiB4Liz4Lil4Lix4LiH4LiV4Lij4Lin4LiI4Liq4Lit4Lia4Liq4LiW4Liy4LiZ4Liw4LiB4Liy4Lij4LmA4LiC4LmJ4Liy4Lij4Lir4Lix4LiqLi4uIjsKICAgIHRyeSB7CiAgICAgIGNvbnN0IHIgPSBhd2FpdCBhcGkoIi9hcGkvY3J5cHRvL3N0YXR1cyIsIHsgY2FjaGU6ICJuby1zdG9yZSIgfSk7CiAgICAgIGNvbnN0IGQgPSBhd2FpdCByLmpzb24oKTsKICAgICAgc3QuaW5uZXJIVE1MID0KICAgICAgICBgPGRpdj48Yj7guK3guLHguKXguIHguK3guKPguLTguJfguLbguKE6PC9iPiAke2QuYmFja2VuZCB8fCAiLSJ9PC9kaXY+YCArCiAgICAgICAgYDxkaXY+PGI+S2V5IEZpbmdlcnByaW50OjwvYj4gPGNvZGU+JHtkLmZpbmdlcnByaW50IHx8ICItIn08L2NvZGU+PC9kaXY+YCArCiAgICAgICAgYDxkaXY+PGI+4LmB4LiK4LiV4LmA4LiX4Lit4Lij4LmM4Lih4Li04LiZ4Lix4LilOjwvYj4g4LmA4LiC4LmJ4Liy4Lij4Lir4Lix4Liq4LmB4Lil4LmJ4LinICR7ZC50ZXJtaW5hbF9lbmNyeXB0ZWR9IC8g4LmA4LiU4Li04Lih4Lii4Lix4LiH4LmE4Lih4LmI4LmA4LiC4LmJ4Liy4Lij4Lir4Lix4LiqICR7ZC50ZXJtaW5hbF9wbGFpbnRleHR9PC9kaXY+YCArCiAgICAgICAgYDxkaXY+PGI+4LmB4LiK4LiV4LmA4Lin4LmH4LiaOjwvYj4g4LmA4LiC4LmJ4Liy4Lij4Lir4Lix4Liq4LmB4Lil4LmJ4LinICR7ZC53ZWJfZW5jcnlwdGVkfSAvIOC5gOC4lOC4tOC4oeC4ouC4seC4h+C5hOC4oeC5iOC5gOC4guC5ieC4suC4o+C4q+C4seC4qiAke2Qud2ViX3BsYWludGV4dH08L2Rpdj5gOwogICAgfSBjYXRjaCAoZSkgewogICAgICBzdC50ZXh0Q29udGVudCA9ICLguYTguKHguYjguKrguLLguKHguLLguKPguJbguJXguKPguKfguIjguKrguK3guJrguKrguJbguLLguJnguLDguYTguJTguYk6ICIgKyBlLm1lc3NhZ2U7CiAgICB9CiAgfQogICQoImxhc1JzYUJ0biIpPy5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIG9wZW5Sc2FNb2RhbCk7CiAgJCgibGFzUnNhQ2xvc2UiKT8uYWRkRXZlbnRMaXN0ZW5lcigiY2xpY2siLCAoKSA9PiAkKCJsYXNSc2FPdmVybGF5IikuaGlkZGVuID0gdHJ1ZSk7CiAgJCgibGFzUnNhVXBncmFkZUJ0biIpPy5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIGFzeW5jICgpID0+IHsKICAgIGNvbnN0IHIgPSBhd2FpdCBhcGkoIi9hcGkvY3J5cHRvL3VwZ3JhZGUiLCB7IG1ldGhvZDogIlBPU1QiIH0pOwogICAgaWYgKHIub2spIHsKICAgICAgY29uc3QgZCA9IGF3YWl0IHIuanNvbigpOwogICAgICBub3RpZnkoYOC4reC4seC4m+C5gOC4geC4o+C4lOC5geC4iuC4leC5gOC4m+C5h+C4mSBSU0Eg4LmB4Lil4LmJ4LinICjguYDguJfguK3guKPguYzguKHguLTguJnguLHguKUgKyR7ZC50ZXJtaW5hbD8udXBncmFkZWQgfHwgMH0sIOC5gOC4p+C5h+C4miArJHtkLndlYj8udXBncmFkZWQgfHwgMH0pYCk7CiAgICAgIG9wZW5Sc2FNb2RhbCgpOwogICAgfSBlbHNlIG5vdGlmeSgi4Lit4Lix4Lib4LmA4LiB4Lij4LiU4LmE4Lih4LmI4Liq4Liz4LmA4Lij4LmH4LiIIiwgdHJ1ZSk7CiAgfSk7CiAgJCgibGFzUnNhRGVjcnlwdEJ0biIpPy5hZGRFdmVudExpc3RlbmVyKCJjbGljayIsIGFzeW5jICgpID0+IHsKICAgIGNvbnN0IHJhdyA9ICQoImxhc1JzYUlucHV0IikudmFsdWUudHJpbSgpOwogICAgaWYgKCFyYXcpIHJldHVybjsKICAgIHRyeSB7CiAgICAgIGNvbnN0IHIgPSBhd2FpdCBhcGkoIi9hcGkvY3J5cHRvL2RlY3J5cHQiLCB7CiAgICAgICAgbWV0aG9kOiAiUE9TVCIsCiAgICAgICAgaGVhZGVyczogeyAiQ29udGVudC1UeXBlIjogImFwcGxpY2F0aW9uL2pzb24iIH0sCiAgICAgICAgYm9keTogSlNPTi5zdHJpbmdpZnkoeyBlbnZlbG9wZTogSlNPTi5wYXJzZShyYXcpIH0pLAogICAgICB9KTsKICAgICAgY29uc3QgZCA9IGF3YWl0IHIuanNvbigpOwogICAgICBpZiAoci5vayAmJiBkLm9rKSB7CiAgICAgICAgJCgibGFzUnNhT3V0cHV0IikudmFsdWUgPSBKU09OLnN0cmluZ2lmeShkLmRhdGEsIG51bGwsIDIpOwogICAgICAgIG5vdGlmeSgi4LiW4Lit4LiU4Lij4Lir4Lix4Liq4Liq4Liz4LmA4Lij4LmH4LiIIik7CiAgICAgIH0gZWxzZSB7CiAgICAgICAgJCgibGFzUnNhT3V0cHV0IikudmFsdWUgPSAi4LiW4Lit4LiU4Lij4Lir4Lix4Liq4LmE4Lih4LmI4Liq4Liz4LmA4Lij4LmH4LiIOiAiICsgKGQuZXJyb3IgfHwgIlVua25vd24gZXJyb3IiKTsKICAgICAgfQogICAgfSBjYXRjaCAoZSkgewogICAgICAkKCJsYXNSc2FPdXRwdXQiKS52YWx1ZSA9ICJKU09OIOC5hOC4oeC5iOC4luC4ueC4geC4leC5ieC4reC4hzogIiArIGUubWVzc2FnZTsKICAgIH0KICB9KTsKICAkKCJsYXNSc2FDb3B5T3V0Iik/LmFkZEV2ZW50TGlzdGVuZXIoImNsaWNrIiwgKCkgPT4gewogICAgY29uc3QgdiA9ICQoImxhc1JzYU91dHB1dCIpLnZhbHVlOwogICAgaWYgKHYpIG5hdmlnYXRvci5jbGlwYm9hcmQ/LndyaXRlVGV4dCh2KS50aGVuKCgpID0+IG5vdGlmeSgi4LiE4Lix4LiU4Lil4Lit4LiB4LmB4Lil4LmJ4LinIikpOwogIH0pOwp9KSgpOwoKPC9zY3JpcHQ+CgoKCgoKCgoKCgoKCgo8L2JvZHk+CjwvaHRtbD4K"


# ==============================================================================
# CODE SANDBOX (ISOLATED EXECUTION)
# ==============================================================================
class SandboxManager:
    def __init__(self, root: Path):
        self.root = root

    def run(self, language: str, code: str, timeout_sec: int = 30, keep_files: bool = False) -> dict[str, Any]:
        lang = (language or "python").strip().lower()
        alias = {"py": "python", "js": "javascript", "node": "javascript", "ps": "powershell", "ps1": "powershell", "bat": "batch", "cmd": "batch", "sh": "bash", "c++": "cpp"}
        lang = alias.get(lang, lang)
        timeout_sec = max(1, min(int(timeout_sec or 30), 120))

        run_id = f"sb_{int(time.time())}_{secrets.token_hex(3)}"
        work = self.root / run_id
        work.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()

        try:
            if lang == "python":
                f = work / "main.py"
                f.write_text(code, encoding="utf-8")
                cmd = [sys.executable, str(f)]
            elif lang == "javascript":
                node = shutil.which("node")
                if not node:
                    return {"error": "ไม่พบ Node.js ในเครื่อง (ติดตั้ง Node.js เพื่อรัน JavaScript)"}
                f = work / "main.js"
                f.write_text(code, encoding="utf-8")
                cmd = [node, str(f)]
            elif lang == "powershell":
                f = work / "main.ps1"
                f.write_text(code, encoding="utf-8-sig")
                cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(f)]
            elif lang == "batch":
                f = work / "main.bat"
                f.write_text(code, encoding="utf-8")
                cmd = ["cmd.exe", "/c", str(f)]
            elif lang == "bash":
                sh_bin = shutil.which("bash")
                if not sh_bin:
                    return {"error": "ไม่พบ bash บน Windows"}
                f = work / "main.sh"
                f.write_text(code, encoding="utf-8")
                cmd = [sh_bin, str(f)]
            elif lang in ("c", "cpp"):
                comp = shutil.which("g++" if lang == "cpp" else "gcc")
                if not comp:
                    return {"error": f"ไม่พบ {'g++' if lang == 'cpp' else 'gcc'} ในเครื่อง"}
                f = work / ("main.cpp" if lang == "cpp" else "main.c")
                exe = work / "main.exe"
                f.write_text(code, encoding="utf-8")
                c_res = subprocess.run([comp, str(f), "-o", str(exe)], cwd=str(work), capture_output=True, text=True, timeout=timeout_sec, errors="replace")
                if c_res.returncode != 0:
                    return {
                        "language": lang,
                        "exit_code": c_res.returncode,
                        "stdout": c_res.stdout[-4000:],
                        "stderr": c_res.stderr[-4000:],
                        "elapsed_sec": round(time.perf_counter() - t0, 3),
                        "sandbox_dir": str(work),
                    }
                cmd = [str(exe)]
            else:
                return {"error": f"ไม่รองรับภาษา '{language}' (รองรับ: python, javascript, powershell, batch, bash, c, cpp)"}

            proc = subprocess.run(cmd, cwd=str(work), capture_output=True, text=True, timeout=timeout_sec, errors="replace")
            files = [p.name for p in work.iterdir() if p.is_file() and not p.name.startswith("main.")]
            return {
                "language": lang,
                "exit_code": proc.returncode,
                "stdout": proc.stdout[-8000:],
                "stderr": proc.stderr[-4000:],
                "elapsed_sec": round(time.perf_counter() - t0, 3),
                "generated_files": files,
                "sandbox_dir": str(work) if keep_files or files else "(cleaned)",
            }
        except subprocess.TimeoutExpired:
            return {"error": f"รันเกินเวลา {timeout_sec} วินาที (Timeout)", "exit_code": -1, "elapsed_sec": round(time.perf_counter() - t0, 3)}
        except Exception as exc:
            return {"error": str(exc), "exit_code": -1}
        finally:
            if not keep_files:
                # Keep only if non-main files were generated; otherwise remove temp run folder
                try:
                    extras = [p for p in work.iterdir() if not p.name.startswith("main.")]
                    if not extras:
                        shutil.rmtree(work, ignore_errors=True)
                except Exception:
                    pass


SANDBOX_MANAGER = SandboxManager(SANDBOX_DIR)


def run_in_sandbox(language: str, code: str, timeout_sec: int = 30, keep_files: bool = False) -> dict[str, Any]:
    return SANDBOX_MANAGER.run(language=language, code=code, timeout_sec=timeout_sec, keep_files=keep_files)


# ==============================================================================
# OVERNIGHT AI TASK ORCHESTRATOR (AI-DIRECTED JUMPING + WAKE LOCK)
# ==============================================================================
class OvernightTaskManager:
    def __init__(self, tasks_dir: Path):
        self.tasks_dir = tasks_dir
        self.lock = threading.Lock()
        self.tasks: dict[str, dict[str, Any]] = {}
        self.cancel_flags: dict[str, threading.Event] = {}
        self.active_task_id: str | None = None
        self.cfg: dict[str, Any] = {}
        self._load_existing()

    def set_config(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg

    def _load_existing(self) -> None:
        for p in sorted(self.tasks_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:30]:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                self.tasks[data["id"]] = data
                if data.get("status") == "running":
                    data["status"] = "queued_resume"
            except Exception:
                pass

    def _save_task(self, task: dict[str, Any]) -> None:
        task["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        (self.tasks_dir / f"{task['id']}.json").write_text(json.dumps(task, ensure_ascii=False, indent=2), encoding="utf-8")

    def _append_log(self, task_id: str, line: str) -> None:
        log_path = self.tasks_dir / f"{task_id}.log"
        stamp = datetime.now().strftime("%H:%M:%S")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {line}\n")

    def _update_wake_lock(self) -> None:
        if not sys.platform.startswith("win"):
            return
        try:
            any_running = any(t.get("status") == "running" for t in self.tasks.values())
            # ES_CONTINUOUS | ES_SYSTEM_REQUIRED = 0x80000001; release = 0x80000000
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if any_running else 0x80000000)
        except Exception:
            pass

    def dispatch(self, title: str, goal: str, max_steps: int = 500, jumped_from: str = "") -> dict[str, Any]:
        task_id = f"task_{datetime.now().strftime('%m%d_%H%M%S')}_{secrets.token_hex(2)}"
        max_steps = max(1, min(int(max_steps or 500), 5000))
        task = {
            "id": task_id,
            "title": title,
            "goal": goal,
            "status": "running",
            "steps_done": 0,
            "max_steps": max_steps,
            "jumped_from": jumped_from,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "result_summary": "",
            "log_file": str(self.tasks_dir / f"{task_id}.log"),
        }
        ev = threading.Event()
        with self.lock:
            self.tasks[task_id] = task
            self.cancel_flags[task_id] = ev
            self.active_task_id = task_id
            self._save_task(task)
            self._update_wake_lock()

        self._append_log(task_id, f"STARTED: {title} | Goal: {goal}")
        t = threading.Thread(target=self._worker, args=(task_id,), daemon=True)
        t.start()
        return {"status": "started", "task_id": task_id, "title": title, "wake_lock": "active"}

    def jump_to(self, new_title: str, new_goal: str, from_task_id: str = "", pause_previous: bool = True, max_steps: int = 500) -> dict[str, Any]:
        src = from_task_id or self.active_task_id or ""
        if pause_previous and src and src in self.tasks:
            ev = self.cancel_flags.get(src)
            if ev:
                ev.set()
            with self.lock:
                if self.tasks[src]["status"] == "running":
                    self.tasks[src]["status"] = "paused_by_jump"
                    self.tasks[src]["result_summary"] = f"Jumped to new task: {new_title}"
                    self._save_task(self.tasks[src])
                    self._append_log(src, f"PAUSED_BY_JUMP -> {new_title}")
        return self.dispatch(title=new_title, goal=new_goal, max_steps=max_steps, jumped_from=src)

    def _worker(self, task_id: str) -> None:
        task = self.tasks[task_id]
        ev = self.cancel_flags[task_id]
        cfg = dict(self.cfg or load_config())
        system_prompt = (
            "คุณคือ LocalAI Autonomous Overnight Worker ที่ทำงานต่อเนื่องในพื้นหลังได้เอง "
            "เขียนไฟล์ แก้ไขไฟล์ รัน Sandbox ทดสอบโค้ด และทำงานให้เสร็จสมบูรณ์ตามเป้าหมาย "
            "เมื่อเสร็จสิ้นให้สรุปผลลัพธ์และไฟล์ที่สร้าง/แก้ไขทั้งหมดอย่างชัดเจน"
        )
        history: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": f"เป้าหมายงานข้ามคืน ({task['title']}):\n{task['goal']}"}]}]
        try:
            for step in range(1, task["max_steps"] + 1):
                if ev.is_set():
                    with self.lock:
                        if task["status"] == "running":
                            task["status"] = "cancelled"
                        self._save_task(task)
                    self._append_log(task_id, "CANCELLED / STOPPED")
                    return

                self._append_log(task_id, f"Step {step}/{task['max_steps']} calling AI...")
                try:
                    task_prompt = f"เป้าหมายงานข้ามคืน ({task['title']}):\n{task['goal']}"
                    if cfg.get("backend") == "ollama":
                        reply = run_ollama_turn(cfg, [], task_prompt, system_prompt=system_prompt, schemas=MAIN_BASE_SCHEMAS, label=f"Task:{task_id}")
                    else:
                        reply = run_gemini_turn(cfg, [], task_prompt, system_prompt=system_prompt, schemas=get_main_schemas(), label=f"Task:{task_id}")
                except Exception as exc:
                    self._append_log(task_id, f"Transient error at step {step}: {exc} — waiting 8s")
                    time.sleep(8)
                    continue

                with self.lock:
                    task["steps_done"] = step
                    task["result_summary"] = (reply or "")[:600]
                    self._save_task(task)
                self._append_log(task_id, f"Step {step} done: {(reply or '')[:200]}")

                # One full agentic turn in run_gemini_turn already loops tool calls until final answer!
                with self.lock:
                    task["status"] = "completed"
                    self._save_task(task)
                self._append_log(task_id, "COMPLETED")
                if STATE.get("notify_enabled", True):
                    send_windows_notification(f"งานข้ามคืนเสร็จแล้ว: {task['title']}", (reply or "")[:150])
                return
        except Exception as exc:
            with self.lock:
                task["status"] = "failed"
                task["result_summary"] = str(exc)
                self._save_task(task)
            self._append_log(task_id, f"FAILED: {exc}")
        finally:
            self._update_wake_lock()

    def list_all(self) -> dict[str, Any]:
        with self.lock:
            items = sorted(self.tasks.values(), key=lambda x: x.get("updated_at", ""), reverse=True)[:20]
        return {"count": len(items), "tasks": items}

    def resume_pending(self) -> int:
        resumed = 0
        with self.lock:
            pending_ids = [tid for tid, t in self.tasks.items() if t.get("status") == "queued_resume"]
        for tid in pending_ids:
            with self.lock:
                self.tasks[tid]["status"] = "running"
                self.cancel_flags[tid] = threading.Event()
                self._save_task(self.tasks[tid])
            self._append_log(tid, "AUTO-RESUMED after restart")
            threading.Thread(target=self._worker, args=(tid,), daemon=True).start()
            resumed += 1
        if resumed:
            self._update_wake_lock()
        return resumed

    def cancel(self, task_id: str) -> dict[str, Any]:
        ev = self.cancel_flags.get(task_id)
        if ev:
            ev.set()
        with self.lock:
            if task_id in self.tasks:
                self.tasks[task_id]["status"] = "cancelled"
                self._save_task(self.tasks[task_id])
                self._update_wake_lock()
                return {"status": "cancelled", "task_id": task_id}
        return {"error": f"ไม่พบ task_id {task_id}"}


OVERNIGHT_MANAGER = OvernightTaskManager(TASKS_DIR)


def dispatch_overnight_task(title: str, goal: str, max_steps: int = 500) -> dict[str, Any]:
    return OVERNIGHT_MANAGER.dispatch(title=title, goal=goal, max_steps=max_steps)


def jump_to_task(new_title: str, new_goal: str, from_task_id: str = "", pause_previous: bool = True, max_steps: int = 500) -> dict[str, Any]:
    return OVERNIGHT_MANAGER.jump_to(new_title=new_title, new_goal=new_goal, from_task_id=from_task_id, pause_previous=pause_previous, max_steps=max_steps)


def check_overnight_tasks() -> dict[str, Any]:
    return OVERNIGHT_MANAGER.list_all()


def cancel_overnight_task(task_id: str) -> dict[str, Any]:
    return OVERNIGHT_MANAGER.cancel(task_id=task_id)


# ==============================================================================
# WEB SERVER + LAN + ANYWHERE TUNNEL + AUTH / LOGOUT MODE
# ==============================================================================
def _hash_password(password: str, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{password}".encode("utf-8")).hexdigest()


def _get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"



def save_web_chat(chat_obj: dict[str, Any]) -> dict[str, Any]:
    cid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(chat_obj.get("id", ""))) or f"web_{int(time.time())}"
    payload = {
        "id": cid,
        "title": str(chat_obj.get("title", "แชตใหม่"))[:80],
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "messages": chat_obj.get("messages", [])[-100:],
    }
    (WEB_CHATS_DIR / f"{cid}.json").write_text(json.dumps(CHAT_CRYPTO.encrypt_obj(payload), ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def list_web_chats(limit: int = 50) -> list[dict[str, Any]]:
    files = sorted(WEB_CHATS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for p in files[:limit]:
        try:
            raw_w = json.loads(p.read_text(encoding="utf-8"))
            if CHAT_CRYPTO.is_encrypted(raw_w):
                out.append(CHAT_CRYPTO.decrypt_obj(raw_w))
            else:
                out.append(raw_w)
                try:
                    p.write_text(json.dumps(CHAT_CRYPTO.encrypt_obj(raw_w), ensure_ascii=False, indent=2), encoding="utf-8")
                except Exception:
                    pass
        except Exception:
            pass
    return out


def delete_web_chat(chat_id: str) -> bool:
    cid = re.sub(r"[^A-Za-z0-9_.-]", "_", chat_id)
    p = WEB_CHATS_DIR / f"{cid}.json"
    if p.exists():
        p.unlink()
        return True
    return False


class WebServerManager:
    def __init__(self):
        self.server: http.server.ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port: int = 8080
        self.sessions: dict[str, dict[str, Any]] = {}
        self.tunnel_proc: subprocess.Popen | None = None
        self.public_url: str = ""
        self.cfg: dict[str, Any] = {}
        self.lock = threading.Lock()
        self.last_plain_pin: str = ""

    def ensure_auth_configured(self, cfg: dict[str, Any], password: str = "") -> str:
        if password:
            salt = secrets.token_hex(8)
            cfg["web_auth_salt"] = salt
            cfg["web_auth_hash"] = _hash_password(password, salt)
            save_config(cfg)
            self.last_plain_pin = password
            return password
        # Generate a fresh random passcode on EVERY launch (security + zero forgotten password)
        pin = secrets.token_hex(3).upper()  # 6-char readable hex passcode
        salt = secrets.token_hex(8)
        cfg["web_auth_salt"] = salt
        cfg["web_auth_hash"] = _hash_password(pin, salt)
        save_config(cfg)
        with self.lock:
            self.sessions.clear()
        self.last_plain_pin = pin
        print(f"\n╭─────────────────────────────────────────╮", flush=True)
        print(f"│  [LocalAI Passcode รอบนี้]  {pin}       │", flush=True)
        print(f"╰─────────────────────────────────────────╯\n", flush=True)
        return pin

    def verify_password(self, password: str) -> bool:
        cfg = self.cfg or load_config()
        salt = cfg.get("web_auth_salt", "")
        expected = cfg.get("web_auth_hash", "")
        if not expected:
            return True
        return secrets.compare_digest(_hash_password(password, salt), expected)

    def create_session(self, ip: str) -> str:
        tok = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions[tok] = {"created": time.time(), "ip": ip}
        return tok

    def is_authenticated(self, handler: http.server.BaseHTTPRequestHandler) -> bool:
        cfg = self.cfg or load_config()
        if not cfg.get("web_auth_hash"):
            return True
        auth = handler.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:].strip()
            if token in self.sessions or self.verify_password(token):
                return True
        raw_cookie = handler.headers.get("Cookie", "")
        if raw_cookie:
            c = http.cookies.SimpleCookie()
            try:
                c.load(raw_cookie)
                if "las_session" in c and c["las_session"].value in self.sessions:
                    return True
            except Exception:
                pass
        return False

    def logout_token(self, handler: http.server.BaseHTTPRequestHandler) -> None:
        raw_cookie = handler.headers.get("Cookie", "")
        if raw_cookie:
            c = http.cookies.SimpleCookie()
            try:
                c.load(raw_cookie)
                if "las_session" in c:
                    self.sessions.pop(c["las_session"].value, None)
            except Exception:
                pass

    def logout_all(self) -> int:
        with self.lock:
            n = len(self.sessions)
            self.sessions.clear()
            return n

    def _start_cloudflared(self, port: int) -> str:
        cf = shutil.which("cloudflared")
        local_cf = BASE_DIR / "cloudflared.exe"
        if not cf and local_cf.exists():
            cf = str(local_cf)
        if not cf:
            try:
                url = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
                urllib.request.urlretrieve(url, str(local_cf))
                cf = str(local_cf)
            except Exception:
                return ""
        try:
            self.stop_tunnel()
            self.tunnel_proc = subprocess.Popen(
                [cf, "tunnel", "--url", f"http://127.0.0.1:{port}"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
            )
            deadline = time.time() + 18
            while time.time() < deadline and self.tunnel_proc.poll() is None:
                line = self.tunnel_proc.stdout.readline()
                if not line:
                    time.sleep(0.2)
                    continue
                m = re.search(r"https://[a-z0-9-]+\\.trycloudflare\\.com", line, re.IGNORECASE)
                if m:
                    self.public_url = m.group(0)
                    return self.public_url
        except Exception:
            pass
        return ""

    def stop_tunnel(self) -> None:
        if self.tunnel_proc and self.tunnel_proc.poll() is None:
            self.tunnel_proc.terminate()
        self.tunnel_proc = None
        self.public_url = ""

    def start(self, cfg: dict[str, Any], port: int = 8080, public: bool = False, password: str = "", open_browser: bool = True) -> dict[str, Any]:
        self.cfg = cfg
        pin_info = self.ensure_auth_configured(cfg, password=password)

        if self.server is None:
            chosen = int(port or 8080)
            for p in range(chosen, chosen + 15):
                try:
                    self.server = _make_http_server(p, self)
                    self.port = p
                    break
                except OSError:
                    continue
            if self.server is None:
                return {"error": f"ไม่สามารถเปิดพอร์ต {chosen}-{chosen+14} ได้"}
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()

        if public and not self.public_url:
            self._start_cloudflared(self.port)

        lan_ip = _get_lan_ip()
        local_url = f"http://127.0.0.1:{self.port}"
        lan_url = f"http://{lan_ip}:{self.port}"
        if open_browser:
            try:
                webbrowser.open(local_url)
            except Exception:
                pass
        return {
            "status": "running",
            "local_url": local_url,
            "lan_url": lan_url,
            "public_url": self.public_url or "(ยังไม่ได้เปิด Public Tunnel — ส่ง public=true เพื่อเปิด)",
            "password_or_pin": pin_info,
            "active_sessions": len(self.sessions),
        }

    def stop(self) -> dict[str, Any]:
        self.stop_tunnel()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        self.sessions.clear()
        return {"status": "stopped"}

    def status(self) -> dict[str, Any]:
        if not self.server:
            return {"status": "stopped"}
        return {
            "status": "running",
            "local_url": f"http://127.0.0.1:{self.port}",
            "lan_url": f"http://{_get_lan_ip()}:{self.port}",
            "public_url": self.public_url or "(LAN/Local only)",
            "active_sessions": len(self.sessions),
        }


WEB_MANAGER = WebServerManager()


def _make_http_server(port: int, mgr: WebServerManager) -> http.server.ThreadingHTTPServer:
    html_bytes = base64.b64decode(EMBEDDED_WEB_UI_B64)

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send_json(self, code: int, obj: Any, extra_headers: dict[str, str] | None = None) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            n = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(min(n, 10_000_000))
            return json.loads(raw.decode("utf-8")) if raw else {}

        def do_GET(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            if path == "/ping":
                self._send_json(200, {"ok": True, "service": "LocalAI", "time": datetime.now().isoformat(timespec="seconds")})
                return
            if path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if path == "/api/auth/status":
                cfg = mgr.cfg or load_config()
                self._send_json(200, {
                    "auth_required": bool(cfg.get("web_auth_hash")),
                    "authenticated": mgr.is_authenticated(self),
                })
                return

            if not mgr.is_authenticated(self):
                self._send_json(401, {"error": "Unauthorized"})
                return

            if path == "/health":
                self._send_json(200, {"status": "ok"})
                return

            if path == "/info":
                import shutil
                runtimes = {
                    "py": bool(shutil.which("python3") or shutil.which("python") or sys.executable),
                    "js": bool(shutil.which("node")),
                    "sh": bool(shutil.which("bash") or shutil.which("sh")),
                    "c": bool(shutil.which("gcc") or shutil.which("cc")),
                    "cpp": bool(shutil.which("g++")),
                }
                self._send_json(200, {"ok": True, "runtimes": runtimes, "maxUpload": 20 * 1024 * 1024, "workspace": str(SANDBOX_DIR)})
                return

            if path == "/files":
                files = []
                for fp in sorted(SANDBOX_DIR.rglob("*")):
                    if fp.is_file():
                        rel = fp.relative_to(SANDBOX_DIR).as_posix()
                        files.append({"path": rel, "size": fp.stat().st_size})
                self._send_json(200, {"files": files})
                return

            if path == "/file":
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                rel = (qs.get("path", [""])[0] or "").lstrip("/\\")
                target = (SANDBOX_DIR / rel).resolve()
                if not rel or SANDBOX_DIR.resolve() not in target.parents or not target.is_file():
                    self._send_json(404, {"error": "File not found"})
                    return
                import mimetypes
                ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                raw = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Content-Disposition", f'inline; filename="{target.name}"')
                self.end_headers()
                self.wfile.write(raw)
                return

            if path == "/v1/models":
                cfg = mgr.cfg or load_config()
                active = cfg.get("gemini_model") if cfg.get("backend") == "gemini" else cfg.get("ollama_model")
                model_ids = []
                for mid in [active or DEFAULT_GEMINI_MODEL, "gemini-4-hydrogen", "gemini-4-carbon", "gemini-4-neon", "gemini-3.8-flash", "gemini-3.5-flash-lite"]:
                    if mid and mid not in model_ids:
                        model_ids.append(mid)
                models = [
                    {"id": mid, "architecture": {"input_modalities": ["text", "image"]}, "status": {"value": "loaded"}}
                    for mid in model_ids
                ]
                self._send_json(200, {"data": models})
                return

            if path == "/models.json":
                cfg = mgr.cfg or load_config()
                active = cfg.get("gemini_model") if cfg.get("backend") == "gemini" else cfg.get("ollama_model")
                self._send_json(200, {
                    "default": active or DEFAULT_GEMINI_MODEL,
                    "models": [
                        {"id": "gemini-4-hydrogen", "name": "Gemini 4 Hydrogen (แนะนำ)", "size": "Free + Paid · 1M", "note": "ฉลาดและเร็วที่สุดสำหรับโค้ด/เอเจนต์ ใช้ได้ทั้งคีย์ฟรีและเสียเงิน", "vision": True},
                        {"id": "gemini-4-carbon", "name": "Gemini 4 Carbon (ฉลาดสุด)", "size": "Paid · 1M", "note": "Reasoning แข็งแกร่งที่สุด วิศวกรรมซอฟต์แวร์/ความปลอดภัย", "vision": True},
                        {"id": "gemini-4-neon", "name": "Gemini 4 Neon (Frontier)", "size": "Paid · 1M", "note": "คะแนนโค้ดและงานวิเคราะห์สูงสุดแบบสมดุล", "vision": True},
                        {"id": "gemini-3.8-flash", "name": "Gemini 3.8 Flash", "size": "Free + Paid · 1M", "note": "ประหยัด เร็ว รองรับงานยาว", "vision": True},
                        {"id": "gemini-3.5-flash-lite", "name": "Gemini 3.5 Flash-Lite", "size": "Free · เร็วสุด", "note": "ประหยัดโทเคนและไวที่สุดสำหรับงานย่อย/สำรอง", "vision": True},
                    ],
                })
                return

            if path == "/api/tasks":
                self._send_json(200, OVERNIGHT_MANAGER.list_all())
                return



            if path == "/api/mode":
                self._send_json(200, {"mode": STATE.get("safety_mode", "safe")})
                return

            if path == "/api/speed":
                self._send_json(200, {"speed": STATE.get("speed_mode", "normal")})
                return

            if path == "/api/telemetry":
                self._send_json(200, SESSION_TELEMETRY)
                return

            if path == "/api/diff":
                self._send_json(200, {"changes": list(reversed(CHANGE_LOG[-50:]))})
                return

            if path == "/api/update/check":
                self._send_json(200, updater_status())
                return

            if path == "/api/doctor":
                import shutil
                cfg = mgr.cfg or load_config()
                backend = cfg.get("backend", "gemini")
                model = cfg.get("gemini_model") if backend == "gemini" else cfg.get("ollama_model")
                c_stat = CHAT_CRYPTO.status()
                skills = SKILL_MANAGER.list_skills()
                checks = [
                    {"name": "python", "ok": bool(sys.executable), "detail": sys.version.split()[0]},
                    {"name": "node", "ok": bool(shutil.which("node")), "detail": shutil.which("node") or "not installed"},
                    {"name": "sandbox_dir", "ok": SANDBOX_DIR.exists(), "detail": str(SANDBOX_DIR)},
                    {"name": "rsa_crypto", "ok": bool(c_stat.get("fingerprint")), "detail": c_stat.get("backend", "-")},
                    {"name": "token_saver_skill", "ok": any(s["name"] == "token-saver-quality" for s in skills), "detail": "always-on enforced"},
                    {"name": "windows_kb_skill", "ok": any(s["name"] == "windows-kb" for s in skills), "detail": "on-demand ready"},
                ]
                self._send_json(200, {
                    "ok": True,
                    "mode": STATE.get("safety_mode", "safe"),
                    "backend": backend,
                    "model": model or DEFAULT_GEMINI_MODEL,
                    "is_cloud": os.environ.get("LOCALAI_CLOUD", "0") == "1",
                    "token_saver_enforced": True,
                    "rsa_backend": c_stat.get("backend"),
                    "rsa_fingerprint": c_stat.get("fingerprint"),
                    "terminal_encrypted": c_stat.get("terminal_encrypted", 0),
                    "web_encrypted": c_stat.get("web_encrypted", 0),
                    "skills_count": len(skills),
                    "checks": checks,
                })
                return

            if path == "/api/crypto/status":
                self._send_json(200, CHAT_CRYPTO.status())
                return

            if path == "/api/crypto/public_key":
                self._send_json(200, {"fingerprint": CHAT_CRYPTO.fingerprint, "public_key": CHAT_CRYPTO.export_public_key()})
                return

            if path == "/api/web_chats":
                self._send_json(200, {"chats": list_web_chats(), "dir": str(WEB_CHATS_DIR)})
                return

            if path == "/api/skills":
                self._send_json(200, {"skills": SKILL_MANAGER.list_skills()})
                return

            if path == "/api/system":
                st = get_system_status()
                st["web_chats_dir"] = str(WEB_CHATS_DIR)
                st["terminal_chats_dir"] = str(CHATS_DIR)
                self._send_json(200, st)
                return

            self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            if path == "/api/login":
                data = self._read_json()
                pw = str(data.get("password", "")).strip()
                if mgr.verify_password(pw):
                    tok = mgr.create_session(self.client_address[0])
                    self._send_json(200, {"ok": True, "token": tok}, {"Set-Cookie": f"las_session={tok}; Path=/; HttpOnly; SameSite=Lax"})
                else:
                    self._send_json(401, {"ok": False, "error": "รหัสผ่านไม่ถูกต้อง"})
                return

            if path == "/api/logout":
                mgr.logout_token(self)
                self._send_json(200, {"ok": True}, {"Set-Cookie": "las_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"})
                return

            if not mgr.is_authenticated(self):
                self._send_json(401, {"error": "Unauthorized"})
                return

            if path == "/models/load":
                data = self._read_json()
                mid = str(data.get("model", "")).strip()
                if mid:
                    cfg = mgr.cfg or load_config()
                    if cfg.get("backend") == "ollama":
                        cfg["ollama_model"] = mid
                    else:
                        cfg["gemini_model"] = mid
                    save_config(cfg)
                self._send_json(200, {"ok": True})
                return

            if path == "/api/web_chats":
                data = self._read_json()
                saved = save_web_chat(data)
                self._send_json(200, {"ok": True, "chat": saved})
                return

            if path == "/api/mode":
                data = self._read_json()
                m = str(data.get("mode", "safe")).lower()
                if m in ("safe", "auto"):
                    STATE["safety_mode"] = m
                    cfg = mgr.cfg or load_config()
                    cfg["safety_mode"] = m
                    save_config(cfg)
                self._send_json(200, {"mode": STATE.get("safety_mode", "safe")})
                return

            if path == "/api/skills":
                data = self._read_json()
                res = SKILL_MANAGER.save_skill(str(data.get("name", "")), str(data.get("description", "")), str(data.get("content", "")))
                self._send_json(200, res)
                return

            if path == "/run":
                import subprocess, shutil
                data = self._read_json()
                lang = str(data.get("lang", "py")).lower().strip()
                code = str(data.get("code", ""))
                name = str(data.get("name", "")).strip() or f"run_{int(time.time())}"
                timeout_s = max(1, min(int(data.get("timeout", 30) or 30), 120))
                ext_map = {"py": ".py", "python": ".py", "js": ".js", "node": ".js", "sh": ".sh", "bash": ".sh", "c": ".c", "cpp": ".cpp", "ps1": ".ps1"}
                ext = ext_map.get(lang, ".py")
                if not name.endswith(ext):
                    name = name + ext
                safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", name)
                target = (SANDBOX_DIR / safe_name).resolve()
                if SANDBOX_DIR.resolve() not in target.parents:
                    self._send_json(400, {"error": "Invalid path"})
                    return
                target.write_text(code, encoding="utf-8")
                if lang in ("py", "python"):
                    cmd = [sys.executable, str(target)]
                elif lang in ("js", "node"):
                    cmd = [shutil.which("node") or "node", str(target)]
                elif lang in ("sh", "bash"):
                    cmd = [shutil.which("bash") or "sh", str(target)]
                elif lang == "ps1":
                    cmd = [shutil.which("pwsh") or "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(target)]
                else:
                    cmd = [sys.executable, str(target)]
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                t0 = time.perf_counter()
                why = ""
                rc = 0
                try:
                    proc = subprocess.Popen(cmd, cwd=str(SANDBOX_DIR), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace")
                    out, err = proc.communicate(timeout=timeout_s)
                    rc = proc.returncode or 0
                    if out:
                        self.wfile.write((json.dumps({"t": "o", "d": out}, ensure_ascii=False) + "\n").encode("utf-8"))
                    if err:
                        self.wfile.write((json.dumps({"t": "e", "d": err}, ensure_ascii=False) + "\n").encode("utf-8"))
                except subprocess.TimeoutExpired:
                    try: proc.kill()
                    except Exception: pass
                    rc = -1; why = f"timeout ({timeout_s}s)"
                except Exception as exc:
                    rc = -1; why = str(exc)
                ms = int((time.perf_counter() - t0) * 1000)
                files = [{"path": fp.relative_to(SANDBOX_DIR).as_posix(), "size": fp.stat().st_size} for fp in sorted(SANDBOX_DIR.rglob("*")) if fp.is_file()]
                self.wfile.write((json.dumps({"t": "end", "code": rc, "why": why, "ms": ms, "files": files}, ensure_ascii=False) + "\n").encode("utf-8"))
                self.wfile.flush()
                return

            if path == "/api/update/backup":
                self._send_json(200, updater_backup())
                return

            if path == "/api/update/rollback":
                self._send_json(200, updater_rollback())
                return

            if path == "/api/crypto/upgrade":
                self._send_json(200, {
                    "ok": True,
                    "terminal": CHAT_CRYPTO.upgrade_directory(CHATS_DIR),
                    "web": CHAT_CRYPTO.upgrade_directory(WEB_CHATS_DIR),
                    "status": CHAT_CRYPTO.status(),
                })
                return

            if path == "/api/crypto/decrypt":
                data = self._read_json()
                env = data.get("envelope")
                try:
                    if not isinstance(env, dict):
                        raise ValueError("Missing envelope object")
                    dec = CHAT_CRYPTO.decrypt_obj(env)
                    self._send_json(200, {"ok": True, "data": dec})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if path == "/api/speed":
                data = self._read_json()
                sp = str(data.get("speed", "normal")).lower().strip()
                if sp in ("normal", "turbo", "hyper"):
                    STATE["speed_mode"] = sp
                    cfg = mgr.cfg or load_config()
                    cfg["speed_mode"] = sp
                    save_config(cfg)
                self._send_json(200, {"speed": STATE.get("speed_mode", "normal")})
                return

            if path == "/api/sandbox":
                data = self._read_json()
                res = SANDBOX_MANAGER.run(
                    language=str(data.get("language", "python")),
                    code=str(data.get("code", "")),
                    timeout_sec=int(data.get("timeout_sec", 30)),
                )
                self._send_json(200, res)
                return

            if path == "/v1/chat/completions":
                data = self._read_json()
                msgs = data.get("messages", [])
                cfg = dict(mgr.cfg or load_config())
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self.end_headers()

                sse_lock = threading.Lock()
                sse_done = threading.Event()

                def _safe_send(raw_bytes: bytes) -> None:
                    with sse_lock:
                        if sse_done.is_set():
                            return
                        try:
                            self.wfile.write(raw_bytes)
                            self.wfile.flush()
                        except Exception:
                            sse_done.set()

                def send_delta(content: str = "", reasoning: str = "") -> None:
                    delta = {}
                    if reasoning:
                        delta["reasoning_content"] = reasoning
                    if content:
                        delta["content"] = content
                    chunk = {"choices": [{"delta": delta}]}
                    _safe_send(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))

                # Immediate heartbeat so frontend exits waiting state instantly
                send_delta(reasoning="กำลังประมวลผลคำสั่ง...")

                def _keepalive_loop() -> None:
                    while not sse_done.wait(12.0):
                        _safe_send(b": keepalive\n\n")

                threading.Thread(target=_keepalive_loop, daemon=True).start()
                WEB_STREAM_HOOK.fn = lambda msg: _safe_send(
                    f"data: {json.dumps({'choices': [{'delta': {'reasoning_content': msg}}]}, ensure_ascii=False)}\n\n".encode("utf-8")
                )
                try:
                    # Convert OpenAI chat messages to Gemini / Ollama format
                    sys_parts = [m["content"] for m in msgs if m.get("role") == "system" and isinstance(m.get("content"), str)]
                    sys_prompt = "\n".join(sys_parts) or "คุณคือ LocalAI Bot ผู้ช่วยอัจฉริยะบน Windows"
                    t0 = time.perf_counter()
                    if cfg.get("backend") == "ollama":
                        o_msgs = [m for m in msgs if m.get("role") != "system"]
                        last_txt = ""
                        if o_msgs and o_msgs[-1].get("role") == "user":
                            c_last = o_msgs.pop().get("content", "")
                            last_txt = c_last if isinstance(c_last, str) else "\n".join(x.get("text", "") for x in c_last if x.get("type") == "text")
                        reply = run_ollama_turn(cfg, o_msgs, last_txt, system_prompt=sys_prompt, schemas=MAIN_BASE_SCHEMAS, label="WebUI")
                    else:
                        g_hist = []
                        for m in msgs:
                            if m.get("role") == "system":
                                continue
                            role = "model" if m.get("role") == "assistant" else "user"
                            c = m.get("content", "")
                            parts = []
                            if isinstance(c, str):
                                parts.append({"text": c})
                            elif isinstance(c, list):
                                for item in c:
                                    if item.get("type") == "text":
                                        parts.append({"text": item.get("text", "")})
                                    elif item.get("type") == "image_url":
                                        url = item.get("image_url", {}).get("url", "")
                                        if "," in url:
                                            hdr, b64d = url.split(",", 1)
                                            mime = hdr.split(";")[0].replace("data:", "") or "image/png"
                                            parts.append({"inlineData": {"mimeType": mime, "data": b64d}})
                            if parts:
                                g_hist.append({"role": role, "parts": parts})
                        last_txt = ""
                        if g_hist and g_hist[-1].get("role") == "user":
                            last_parts = g_hist[-1].get("parts", [])
                            has_img = any("inlineData" in p for p in last_parts)
                            if not has_img:
                                g_hist.pop()
                                last_txt = "\n".join(p.get("text", "") for p in last_parts if "text" in p)
                            else:
                                last_txt = "กรุณาดูรูปภาพที่แนบด้านบนแล้วตอบตามคำขอ"
                        reply = run_gemini_turn(cfg, g_hist, last_txt, system_prompt=sys_prompt, schemas=get_main_schemas(), label="WebUI")
                    elapsed = max(0.1, time.perf_counter() - t0)
                    tps = len(reply) / 4.0 / elapsed
                    send_delta(content=reply)
                    _safe_send(f"data: {json.dumps({'choices': [], 'timings': {'predicted_per_second': tps}})}\n\n".encode("utf-8"))
                except Exception as exc:
                    send_delta(content=f"⚠️ เกิดข้อผิดพลาด: {exc}")
                finally:
                    _safe_send(b"data: [DONE]\n\n")
                    sse_done.set()
                    WEB_STREAM_HOOK.fn = None
                return

            self._send_json(404, {"error": "Not found"})

        def do_PUT(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if not mgr.is_authenticated(self):
                self._send_json(401, {"error": "Unauthorized"})
                return
            if parsed.path == "/file":
                qs = urllib.parse.parse_qs(parsed.query)
                rel = (qs.get("path", [""])[0] or "").lstrip("/\\")
                target = (SANDBOX_DIR / rel).resolve()
                if not rel or SANDBOX_DIR.resolve() not in target.parents:
                    self._send_json(400, {"error": "Invalid path"})
                    return
                n = int(self.headers.get("Content-Length", "0") or 0)
                if n > 20 * 1024 * 1024:
                    self._send_json(413, {"error": "File too large (max 20MB)"})
                    return
                body = self.rfile.read(n)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
                self._send_json(200, {"ok": True, "path": target.relative_to(SANDBOX_DIR).as_posix(), "size": len(body)})
                return
            self._send_json(404, {"error": "Not found"})

        def do_DELETE(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if not mgr.is_authenticated(self):
                self._send_json(401, {"error": "Unauthorized"})
                return
            if path == "/file":
                qs = urllib.parse.parse_qs(parsed.query)
                rel = (qs.get("path", [""])[0] or "").lstrip("/\\")
                target = (SANDBOX_DIR / rel).resolve()
                if not rel or SANDBOX_DIR.resolve() not in target.parents or not target.is_file():
                    self._send_json(404, {"error": "File not found"})
                    return
                target.unlink()
                self._send_json(200, {"ok": True})
                return
            if path.startswith("/api/skills/"):
                sname = urllib.parse.unquote(path[len("/api/skills/"):])
                res = SKILL_MANAGER.delete_skill(sname)
                self._send_json(200 if "status" in res else 400, res)
                return
            if path.startswith("/api/web_chats/"):
                cid = urllib.parse.unquote(path[len("/api/web_chats/"):])
                ok = delete_web_chat(cid)
                self._send_json(200, {"ok": ok})
                return
            self._send_json(404, {"error": "Not found"})

    class ReusableHTTPServer(http.server.ThreadingHTTPServer):
        allow_reuse_address = True

    return ReusableHTTPServer(("0.0.0.0", port), Handler)


def manage_web_server(action: str = "start", port: int = 8080, public: bool = False, password: str = "", open_browser: bool = True) -> dict[str, Any]:
    act = (action or "start").strip().lower()
    cfg = load_config()
    if act == "start":
        return WEB_MANAGER.start(cfg=cfg, port=port, public=public, password=password, open_browser=open_browser)
    if act == "stop":
        return WEB_MANAGER.stop()
    if act == "status":
        return WEB_MANAGER.status()
    if act == "set_password":
        if not password:
            return {"error": "กรุณาระบุ password ใหม่"}
        WEB_MANAGER.ensure_auth_configured(cfg, password=password)
        return {"status": "password_updated"}
    if act == "logout_all":
        cnt = WEB_MANAGER.logout_all()
        return {"status": "logged_out_all", "cleared_sessions": cnt}
    return {"error": f"ไม่รู้จัก action '{action}' (ใช้ start, stop, status, set_password, logout_all)"}




# ==============================================================================
# PRO SKILL SYSTEM (AI AUTO-DISCOVERY & UNLIMITED USER SKILLS)
# ==============================================================================
ALWAYS_ON_SKILLS = ("token-saver-quality",)

BUILTIN_PRO_SKILLS: dict[str, tuple[str, str]] = {
    "token-saver-quality": (
        "ติดตัวทุกรอบ: ประหยัด token สูงสุดแต่รักษาคุณภาพ ความแม่นยำ และความสามารถเรียนรู้/อัปเดต Skill อัตโนมัติ",
        """# Core Skill: Token-Saver + High Quality + Self-Learning
- ตอบตรงประเด็น กระชับ ไม่มีน้ำหรือคำเกริ่น/คำปิดท้ายซ้ำซ้อน
- เรียกใช้ Tool เท่าที่จำเป็น: อ่านไฟล์เฉพาะช่วงที่เกี่ยวข้อง (limit/offset หรือ search_content ก่อน read เต็มไฟล์) หลีกเลี่ยงการอ่านไฟล์ใหญ่ซ้ำ
- รวมหลายขั้นตอนที่ทำคู่ขนานได้ แต่ไม่เดาคำสั่ง/ค่าที่ยังไม่รู้ — ตรวจจริงก่อนสรุป
- เมื่อเจอวิธีแก้ปัญหาใหม่ ข้อผิดพลาดที่แก้ได้ กฎเครื่องผู้ใช้ หรือความรู้ใหม่ที่ใช้ซ้ำได้ **ทั้งบน PC และ Cloud** ให้เรียก `save_skill(name, description, content)` เพื่อเรียนรู้หรืออัปเดต Skill เดิมทันที (เขียนแบบกระชับ หนาแน่น ประหยัด token)
- ถ้าเป็นงานเกี่ยวกับ Windows (PowerShell/cmd/winget/DISM/BSOD/Registry/WSL2/Security) ให้เรียก `load_skill("windows-kb")` ก่อนตอบหรือสั่งคำสั่งสำคัญ""",
    ),
    "windows-kb": (
        "ฐานความรู้ Windows 11 26H2 / 10 ESU, PowerShell 5.1 vs 7, cmd, winget, DISM/sfc, BSOD, Event Log, Registry, WSL2 และความปลอดภัย",
        "# AI Knowledge Base 1: Windows\nอัปเดต: 2026-12-17 · ภาษา: ไทย + English terms\n\n## 0. กติกาสำหรับ AI ที่อ่านไฟล์นี้\n- ถามหรือตรวจรุ่นก่อน: `winver`, `$PSVersionTable`\n- บอกว่าคำสั่งทำอะไร ก่อนให้ผู้ใช้รัน\n- คำสั่งลบ/ฟอร์แมต/แก้ registry/boot: เตือน + ให้สำรอง + ขอยืนยัน\n- ใช้สิทธิ์ admin เฉพาะเมื่อจำเป็น\n- ห้ามแนะนำปิด Defender, Firewall, UAC เป็นวิธีแก้ถาวร\n- ห้ามแต่งคำสั่งหรือ parameter ไม่แน่ใจให้ใช้ `Get-Help <cmd> -Full` หรือ `<cmd> /?`\n- ข้อมูลรุ่นซอฟต์แวร์เปลี่ยนได้ ตรวจกับเอกสารทางการ\n\n## 1. รุ่น Windows\n- Windows 11 รุ่นล่าสุด: 26H2 (ออก ก.ย. 2026)\n- Windows 10: หมดซัพพอร์ตปกติ 14 ต.ค. 2025; ESU สำหรับผู้ใช้ทั่วไปขยายถึง 12 ต.ค. 2027 (ต้องลงทะเบียน)\n- Windows 11 ต้องการ: TPM 2.0, UEFI + Secure Boot, CPU ที่รองรับ, RAM 4GB+, ดิสก์ 64GB+\n- Windows Server ล่าสุดสาย LTSC: Server 2025\n- Home ไม่มี: gpedit.msc, Hyper-V, Windows Sandbox, BitLocker เต็มรูปแบบ (มี Device Encryption)\n\n## 2. เลิกใช้แล้ว\n| ของเก่า | ใช้แทน |\n|---|---|\n| `wmic` (ถูกถอดออก) | `Get-CimInstance` |\n| PowerShell 2.0 (ถอดแล้ว) | PowerShell 7 |\n| VBScript (deprecated) | PowerShell |\n| Internet Explorer | Edge (IE mode) |\n| `netsh advfirewall` ยังใช้ได้ | แนะนำ `*-NetFirewallRule` |\n\n## 3. Shell\n- **Windows Terminal**: แอปรวมแท็บ รันได้ทุก shell\n- **PowerShell 7** (`pwsh`): รุ่น LTS 7.6 ข้ามแพลตฟอร์ม ติดตั้ง `winget install --id Microsoft.PowerShell --source winget`\n- **Windows PowerShell 5.1** (`powershell`): ติดมากับ Windows\n- **cmd**: batch เก่า\n- **WSL2**: Linux จริงบน Windows\n- เปิด admin: Win+X → Terminal (Admin)\n- Windows 11 24H2+ มี `sudo` เปิดใน Settings > System > For developers\n\n### กับดักที่ AI พลาดบ่อย\n- 5.1 ไม่มี `&&` `||` (มีใน 7)\n- 5.1: `curl` เป็น alias ของ `Invoke-WebRequest`; ใช้ `curl.exe`\n- 5.1: `>` เขียนไฟล์เป็น UTF-16; 7 เป็น UTF-8 ไม่มี BOM\n- ไทยเพี้ยนใน console: `chcp 65001` และบันทึกสคริปต์เป็น UTF-8 (5.1 ต้องมี BOM)\n- `setx` ตัดค่าที่ยาวเกิน 1024 ตัว ห้ามใช้ต่อ PATH\n- ตัวแปร env: cmd `%VAR%`, PowerShell `$env:VAR`\n- เปลี่ยน env ถาวรแล้วต้องเปิด terminal ใหม่\n- path มีช่องว่างต้องครอบ `\"...\"`; รัน exe ในเครื่องหมายคำพูดใน PowerShell ต้องใช้ `& \"C:\\Program Files\\x\\x.exe\"`\n- path มี `[ ]` ใช้ `-LiteralPath`\n- ` (backtick) คือ escape ของ PowerShell; `^` คือของ cmd\n- `\"$var\"` แทนค่า, `'$var'` ไม่แทนค่า\n\n### Execution Policy\nดู `Get-ExecutionPolicy -List` · ตั้ง `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` · ไฟล์จากเน็ตถูกบล็อก: ตรวจเนื้อหาก่อน แล้ว `Unblock-File .\\s.ps1`\n\n## 4. คีย์ลัด\n| คีย์ | ผล |\n|---|---|\n| Win+E / Win+I / Win+X | Explorer / Settings / เมนู admin |\n| Win+R / Win+S | Run / ค้นหา |\n| Win+D / Win+L | โชว์ desktop / ล็อกจอ |\n| Win+V | ประวัติ clipboard |\n| Win+Shift+S | แคปหน้าจอ |\n| Win+PrtSc | แคปลงไฟล์ |\n| Win+ลูกศร / Win+Z | จัดหน้าต่าง / Snap layout |\n| Win+Tab / Win+Ctrl+D | Task View / desktop เสมือนใหม่ |\n| Win+. | อีโมจิ |\n| Win+P | จอเสริม |\n| Win+Ctrl+Shift+B | รีสตาร์ทไดรเวอร์จอ |\n| Ctrl+Shift+Esc | Task Manager |\n| Ctrl+Shift+Enter | รันแบบ admin จาก Start |\n| Shift+Delete | ลบถาวร |\n| F2 / Alt+Enter | เปลี่ยนชื่อ / Properties |\n| Ctrl+Shift+N | โฟลเดอร์ใหม่ |\n| Shift+คลิกขวา | Copy as path, เมนูเต็ม |\n\n## 5. คำสั่ง Win+R\n| คำสั่ง | เปิด |\n|---|---|\n| `services.msc` | Services |\n| `devmgmt.msc` | Device Manager |\n| `diskmgmt.msc` | Disk Management |\n| `eventvwr.msc` | Event Viewer |\n| `taskschd.msc` | Task Scheduler |\n| `compmgmt.msc` | Computer Management |\n| `gpedit.msc` / `secpol.msc` | Policy (Pro+) |\n| `ncpa.cpl` | Network adapters |\n| `appwiz.cpl` | ถอนโปรแกรม |\n| `sysdm.cpl` | System Properties, env vars |\n| `powercfg.cpl` | Power |\n| `msconfig` | boot, safe mode |\n| `msinfo32` / `dxdiag` | ข้อมูลเครื่อง / กราฟิกเสียง |\n| `resmon` / `perfmon /rel` | Resource / Reliability Monitor |\n| `cleanmgr` / `mdsched` | ล้างดิสก์ / ตรวจ RAM |\n| `regedit` / `winver` | Registry / รุ่น |\n| `shell:startup` / `shell:common startup` | โฟลเดอร์เปิดตอนบูต |\n| `ms-settings:windowsupdate` | Windows Update |\n| `ms-settings:appsfeatures` | แอป |\n| `ms-settings:storagesense` | พื้นที่ |\n\n## 6. Path และไฟล์\n| ตัวแปร | ที่ |\n|---|---|\n| `%USERPROFILE%` | `C:\\Users\\<name>` |\n| `%APPDATA%` | `...\\AppData\\Roaming` |\n| `%LOCALAPPDATA%` | `...\\AppData\\Local` |\n| `%PROGRAMDATA%` | `C:\\ProgramData` |\n| `%TEMP%` | ไฟล์ชั่วคราว |\n| `%WINDIR%` | `C:\\Windows` |\n\n- hosts: `%WINDIR%\\System32\\drivers\\etc\\hosts` (แก้ด้วย admin)\n- ห้ามใช้ในชื่อ: `\\ / : * ? \" < > |`; ชื่อสงวน CON, NUL, AUX, PRN, COM1, LPT1\n- ไม่แยกตัวพิมพ์เล็กใหญ่ (ค่าปกติ)\n- Path ยาวเกิน 260: ตั้ง `HKLM\\SYSTEM\\CurrentControlSet\\Control\\FileSystem\\LongPathsEnabled=1` และ `git config --global core.longpaths true`\n- File system: NTFS (ปกติ), exFAT (แฟลชข้าม OS), FAT32 (ไฟล์ ≤4GB), ReFS (Dev Drive/Server)\n- สิทธิ์: `icacls \"D:\\data\" /grant \"Users:(OI)(CI)M\" /T`\n- ยึดเจ้าของ: `takeown /f \"D:\\old\" /r /d y` (ใช้กับข้อมูลตัวเอง ห้ามทำกับ C:\\Windows)\n- ลิงก์: `mklink /D link target`, junction `mklink /J link target`\n- คัดลอกใหญ่: `robocopy C:\\src D:\\dst /E /XO /R:2 /W:2 /LOG:copy.log`\n- `robocopy /MIR` ลบไฟล์ปลายทางที่ต้นทางไม่มี ทดสอบด้วย `/L` ก่อน\n- robocopy exit code 0-7 = สำเร็จ, 8+ = ล้มเหลว\n\n## 7. PowerShell\n\n### ค้นหาความรู้ในตัว\n`Get-Command *net*` · `Get-Help Get-Process -Examples` · `Get-Process` ส่งต่อ `Get-Member` ดู property\n\n### ตารางเทียบ\n| งาน | PowerShell | cmd | bash |\n|---|---|---|---|\n| ดูไฟล์ | `Get-ChildItem` | `dir` | `ls` |\n| ย้ายโฟลเดอร์ | `Set-Location` | `cd /d` | `cd` |\n| อ่านไฟล์ | `Get-Content` | `type` | `cat` |\n| ก๊อป | `Copy-Item` | `copy` | `cp` |\n| ลบ | `Remove-Item` | `del` / `rmdir /s` | `rm` |\n| หาข้อความ | `Select-String` | `findstr` | `grep` |\n| หาโปรแกรม | `Get-Command` | `where` | `which` |\n| process | `Get-Process` | `tasklist` | `ps` |\n| ปิด process | `Stop-Process` | `taskkill` | `kill` |\n\n### สูตรใช้จริง\n- ไฟล์ใหญ่สุด 20 ไฟล์:\n  `Get-ChildItem C:\\Users -Recurse -File -ErrorAction SilentlyContinue | Sort-Object Length -Descending | Select-Object -First 20 FullName,@{n='GB';e={[math]::Round($_.Length/1GB,2)}}`\n- ใครใช้พอร์ต 3000: `Get-NetTCPConnection -LocalPort 3000 -State Listen | Select-Object OwningProcess` แล้ว `Get-Process -Id <PID>`\n- ค้นในไฟล์: `Get-ChildItem -Recurse -Filter *.log | Select-String -Pattern 'error'`\n- ดู log สด: `Get-Content app.log -Tail 50 -Wait`\n- กิน RAM สุด: `Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 10`\n- แฮช: `Get-FileHash .\\file.iso -Algorithm SHA256`\n- ซิป: `Compress-Archive .\\dir out.zip` · `Expand-Archive out.zip .\\out`\n- เรียก API: `Invoke-RestMethod https://api.github.com/repos/PowerShell/PowerShell`\n- โหลดไฟล์: `Invoke-WebRequest <url> -OutFile f.zip`\n- JSON: `Get-Content c.json -Raw | ConvertFrom-Json` · `ConvertTo-Json -Depth 10`\n- CSV: `Import-Csv a.csv | Where-Object Price -as [int] -gt 100 | Export-Csv b.csv -NoTypeInformation -Encoding utf8`\n- เปลี่ยนชื่อชุด (ลองก่อน): `Get-ChildItem *.jpeg | Rename-Item -NewName { $_.BaseName + '.jpg' } -WhatIf`\n- เปิดโฟลเดอร์ปัจจุบัน: `explorer .`\n- คลิปบอร์ด: `Get-Clipboard`, `Set-Clipboard`\n- Service: `Get-Service spooler` · `Restart-Service spooler`\n\n### แม่แบบสคริปต์ (รันลองด้วย `-WhatIf`)\n```powershell\n#Requires -Version 7\n[CmdletBinding(SupportsShouldProcess)]\nparam(\n  [Parameter(Mandatory)][ValidateScript({ Test-Path $_ -PathType Container })][string]$Path,\n  [ValidateRange(1,3650)][int]$Days = 30\n)\nSet-StrictMode -Version Latest\n$ErrorActionPreference = 'Stop'\ntry {\n  Get-ChildItem -LiteralPath $Path -File -Recurse |\n    Where-Object LastWriteTime -lt (Get-Date).AddDays(-$Days) |\n    ForEach-Object {\n      if ($PSCmdlet.ShouldProcess($_.FullName, 'Remove')) { Remove-Item -LiteralPath $_.FullName }\n    }\n} catch {\n  Write-Error $_\n  exit 1\n}\n```\n\n## 8. Batch\n```bat\n@echo off\nsetlocal EnableExtensions EnableDelayedExpansion\nchcp 65001 >nul\ncd /d \"%~dp0\"\nnet session >nul 2>&1 || (echo Please run as administrator & pause & exit /b 1)\nset /a n=0\nfor %%F in (*.txt) do (\n  set /a n+=1\n  echo !n! %%~nxF\n)\nendlocal\nexit /b 0\n```\n- `%~dp0` โฟลเดอร์ของสคริปต์ · `%1` อาร์กิวเมนต์ · `%errorlevel%` ผลคำสั่งล่าสุด · เรียก batch อื่นใช้ `call`\n\n## 9. ข้อมูลเครื่อง\n| อยากรู้ | คำสั่ง |\n|---|---|\n| รุ่น OS | `Get-CimInstance Win32_OperatingSystem` |\n| CPU | `Get-CimInstance Win32_Processor` |\n| RAM | `Get-CimInstance Win32_PhysicalMemory` |\n| ดิสก์ | `Get-PhysicalDisk` |\n| พื้นที่ | `Get-Volume` |\n| การ์ดจอ | `Get-CimInstance Win32_VideoController` |\n| Serial | `Get-CimInstance Win32_BIOS` |\n| สรุปรวม | `Get-ComputerInfo` / `systeminfo` |\n| UEFI/Legacy | `msinfo32` ดู BIOS Mode |\n| แบตเสื่อม | `powercfg /batteryreport` |\n| ใครปลุกเครื่อง | `powercfg /lastwake` |\n\n## 10. เครือข่าย: ไล่ปัญหาตามลำดับ\n1. `ipconfig /all` — ได้ IP ไหม (169.254.x.x = DHCP ล้มเหลว)\n2. `ping <gateway>` — ถึง router ไหม\n3. `ping 1.1.1.1` — ออกเน็ตได้ไหม\n4. `Resolve-DnsName example.com` — DNS ดีไหม\n5. `Test-NetConnection example.com -Port 443` — พอร์ตเปิดไหม\n6. `tracert example.com` / `pathping example.com` — ติดตรงไหน\n\nแก้:\n- `ipconfig /release` แล้ว `ipconfig /renew`\n- `ipconfig /flushdns`\n- `netsh winsock reset` + `netsh int ip reset` แล้วรีสตาร์ท (admin)\n- Settings > Network > Advanced > Network reset (ลบค่าเครือข่าย/VPN)\n- พอร์ตที่เปิดฟัง: `netstat -ano`\n- เปิดพอร์ตเฉพาะ private: `New-NetFirewallRule -DisplayName \"Dev8080\" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Private`\n- แชร์ไฟล์: `\\\\PCNAME\\share`, `net use Z: \\\\PC\\share`\n- Remote Desktop: พอร์ต 3389, Pro+ เป็นเครื่องรับได้, ห้ามเปิดตรงสู่อินเทอร์เน็ต ใช้ VPN\n\n## 11. ซ่อมระบบ\nลำดับซ่อมไฟล์ระบบ (admin):\n1. `DISM /Online /Cleanup-Image /RestoreHealth`\n2. `sfc /scannow`\n3. `chkdsk C: /scan` (ออนไลน์) หรือ `chkdsk C: /f /r` (นัดตอนบูต ใช้นาน)\n\n- ดิสก์ใกล้พัง: สำรองข้อมูลก่อน chkdsk /r เสมอ\n- สุขภาพดิสก์: `Get-PhysicalDisk | Get-StorageReliabilityCounter`\n- เข้า WinRE: Shift+Restart หรือ `shutdown /r /o /t 0`\n- เข้า UEFI: `shutdown /r /fw /t 0`\n- Safe Mode: WinRE > Troubleshoot > Advanced > Startup Settings > 4/5\n- System Restore: `rstrui`\n- Boot เสีย (UEFI): WinRE cmd → หา partition EFI → `bcdboot C:\\Windows /s S: /f UEFI`\n- Windows Update ค้าง: รัน troubleshooter ก่อน แล้ว `Stop-Service wuauserv,bits` → เปลี่ยนชื่อ `C:\\Windows\\SoftwareDistribution` → `Start-Service wuauserv,bits`\n- ซ่อมแบบเก็บไฟล์: Settings > System > Recovery > \"Fix problems using Windows Update\"\n- Clean boot: `msconfig` > Services > Hide Microsoft services > Disable all\n\n### เครื่องช้า\nTask Manager (CPU/RAM/Disk 100%?) → Startup apps → พื้นที่ว่าง C: ≥15% → สแกน malware → อัปเดตไดรเวอร์ → ความร้อน/ฝุ่น → HDD เปลี่ยนเป็น SSD\n\n### พื้นที่เต็ม\nStorage Sense → `cleanmgr` → ดู Downloads → `DISM /Online /Cleanup-Image /StartComponentCleanup` → `powercfg /h off` (เสีย hibernate + fast startup) → ห้ามลบ `WinSxS` `Installer` ด้วยมือ\n\n### BSOD\n| Stop code | สงสัย |\n|---|---|\n| MEMORY_MANAGEMENT | RAM → `mdsched` |\n| IRQL_NOT_LESS_OR_EQUAL | ไดรเวอร์ |\n| PAGE_FAULT_IN_NONPAGED_AREA | ไดรเวอร์/RAM |\n| SYSTEM_SERVICE_EXCEPTION | ไดรเวอร์/ไฟล์ระบบ |\n| INACCESSIBLE_BOOT_DEVICE | ดิสก์/โหมด storage ใน BIOS/บูต |\n| WHEA_UNCORRECTABLE_ERROR | ฮาร์ดแวร์/ความร้อน/overclock |\n| DPC_WATCHDOG_VIOLATION | ไดรเวอร์/firmware SSD |\n\nDump: `C:\\Windows\\Minidump` เปิดด้วย WinDbg → `!analyze -v`\n\n### Event log\n`Get-WinEvent -FilterHashtable @{LogName='System';Level=1,2;StartTime=(Get-Date).AddDays(-1)} -MaxEvents 50`\n- Event 41 = ดับไม่ปกติ · 1001 = BugCheck · 6008 = ปิดเครื่องไม่คาดคิด · 7000/7001 = service เริ่มไม่ได้\n\n### Error code\n| Code | ความหมาย |\n|---|---|\n| 0x80070005 | ไม่มีสิทธิ์ |\n| 0x80070002 | ไม่พบไฟล์ |\n| 0x80070070 | พื้นที่ไม่พอ |\n| 0x80073712 | component store เสีย → DISM |\n| 0x800F081F | หา source ไม่เจอ → DISM /Source |\n| 0xC000007B | ปนกัน 32/64-bit หรือ runtime เสีย |\n| VCRUNTIME140.dll หาย | ลง VC++ Redistributable จาก Microsoft (ห้ามโหลด DLL จากเว็บอื่น) |\n\n## 12. ลงโปรแกรม: winget\n- หา `winget search vscode` · ลง `winget install --id Microsoft.VisualStudioCode -e`\n- อัปเดต `winget upgrade --all` · ถอน `winget uninstall --id <id>`\n- ย้ายเครื่อง `winget export -o apps.json` → `winget import -i apps.json`\n- ID ใช้บ่อย: `Git.Git`, `OpenJS.NodeJS.LTS`, `Microsoft.PowerShell`, `Microsoft.WindowsTerminal`, `Microsoft.PowerToys`, `7zip.7zip`, `Microsoft.DotNet.SDK.10`, `EclipseAdoptium.Temurin.25.JDK`, `astral-sh.uv`, `Docker.DockerDesktop`, `GoLang.Go`, `Rustlang.Rustup`\n\n## 13. ความปลอดภัย\n- สแกน: `Update-MpSignature` · `Start-MpScan -ScanType QuickScan` · สถานะ `Get-MpComputerStatus`\n- Offline scan: `Start-MpWDOScan` (รีสตาร์ท)\n- เข้ารหัสดิสก์: `manage-bde -status` เก็บ recovery key นอกเครื่องก่อนเปิด BitLocker หรืออัปเดต BIOS\n- ใช้บัญชี standard ประจำวัน, เปิด Windows Hello / passkey\n- SmartScreen เตือน = ตรวจผู้พัฒนา + signature: `Get-AuthenticodeSignature .\\setup.exe`\n- ทดลองไฟล์แปลก: Windows Sandbox (Pro+) หรือ VM\n- กัน ransomware: Controlled folder access + สำรอง 3-2-1\n- ของน่าสงสัยตอนบูต: Autoruns (Sysinternals), Process Explorer\n- สัญญาณหลอก: เว็บ/สายโทรอ้าง support ให้ลงโปรแกรมรีโมต, หน้าเว็บให้กด Win+R วางคำสั่ง (ClickFix) → ห้ามทำ\n\n## 14. Registry\n| Hive | ใช้ |\n|---|---|\n| HKLM | ทั้งเครื่อง |\n| HKCU | ผู้ใช้ปัจจุบัน |\n| HKCR | ชนิดไฟล์/COM |\n| HKU | ทุกผู้ใช้ |\n\n- สำรอง: `reg export HKCU\\Software\\MyApp backup.reg`\n- อ่าน: `Get-ItemProperty HKCU:\\Software\\MyApp`\n- เขียน: `New-Item HKCU:\\Software\\MyApp -Force` แล้ว `Set-ItemProperty HKCU:\\Software\\MyApp -Name Mode -Value 1`\n- เปิดตอนบูต: `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`\n\n## 15. ตั้งเวลางาน\n```powershell\n$action = New-ScheduledTaskAction -Execute 'pwsh.exe' -Argument '-NoProfile -File C:\\Scripts\\backup.ps1'\n$trigger = New-ScheduledTaskTrigger -Daily -At 9am\nRegister-ScheduledTask -TaskName 'DailyBackup' -Action $action -Trigger $trigger\n```\nปัญหาบ่อย: path สัมพัทธ์ (ตั้ง Start in), ไม่ได้ติ๊ก \"Run whether user is logged on\", drive แมปไม่มีใน session, ดู Last Run Result (0x0 = สำเร็จ)\n\n## 16. WSL2\n- ลง `wsl --install` · ดู `wsl -l -v` · อัปเดต `wsl --update` · ปิด `wsl --shutdown`\n- สำรอง `wsl --export Ubuntu ubuntu.tar` · กู้ `wsl --import U2 D:\\wsl\\U2 ubuntu.tar`\n- เข้าไฟล์ Linux จาก Windows: `\\\\wsl.localhost\\Ubuntu`\n- ไฟล์ Windows ใน Linux: `/mnt/c/...` (ช้า; เก็บโปรเจกต์ใน `~`)\n- จำกัด RAM: `%USERPROFILE%\\.wslconfig` → `[wsl2]` `memory=6GB`\n- `wsl --unregister` ลบข้อมูล distro ทั้งหมด\n\n## 17. สำรองและกู้\n- 3-2-1: 3 สำเนา, 2 สื่อ, 1 นอกสถานที่\n- File History / Windows Backup / OneDrive (sync ไม่เท่ากับ backup)\n- สร้าง USB ติดตั้ง: Media Creation Tool หรือ Rufus\n- กู้ไฟล์ลบ: Recycle Bin → Previous Versions → หยุดเขียนดิสก์ → `winfr C: D: /regular /n \\Users\\me\\Documents\\`\n- Reset this PC: เลือก Keep my files ได้ แต่แอปหาย\n\n## 18. ดิสก์ (อันตราย)\n- `diskpart` → `list disk` → `select disk N` → `clean` ลบ partition table ทั้งลูก เช็กเลขดิสก์ซ้ำเสมอ\n- MBR→GPT ไม่ลบข้อมูล: `mbr2gpt /validate /allowFullOS` แล้ว `mbr2gpt /convert /allowFullOS` (สำรองก่อน)\n- ขยาย partition: `diskmgmt.msc` ต้องมีที่ว่างติดกันด้านขวา\n\n## 19. รูปแบบตอบที่ดีสำหรับ AI\nอาการ → ถามรุ่น/ข้อความ error → วิธีเสี่ยงต่ำก่อน → คำสั่ง + สิ่งที่คาดว่าเห็น → ถ้าไม่หายทำอะไรต่อ → วิธีย้อนกลับ",
    ),
    "windows-automation": (
        "แนวทางสั่งงาน Windows, PowerShell, แอป, ตารางเวลา และการตรวจสถานะอย่างปลอดภัย",
        """- เช็กโหมด SAFE/AUTO ก่อนคำสั่งเสี่ยง (ลบ/แก้ Registry/ปิดโปรเซสสำคัญ)
- ใช้ PowerShell 5.1/7 ให้ถูกไวยากรณ์ (5.1 ไม่มี && และ curl เป็น alias ของ Invoke-WebRequest)
- รันคำสั่งที่อาจแก้ระบบพร้อมอธิบายสั้นๆ ว่าทำอะไร""",
    ),
    "coding-review": (
        "แนวทางเขียนโค้ด รีวิว แก้บั๊ก และทดสอบใน Sandbox ให้ผ่านก่อนส่งมอบ",
        """- เขียนโค้ดให้สะอาด กระทัดรัด จัดการ error ครบ
- ใช้ Sandbox (`/run` หรือ `run_in_sandbox`) ทดสอบจริงก่อนสรุป
- แก้ไฟล์เฉพาะจุดด้วย `edit_file` เพื่อประหยัด token และทำ backup อัตโนมัติ""",
    ),
    "research-brief": (
        "แนวทางสรุปข้อมูลข่าวสาร/เอกสารหลายแหล่งให้กระชับ เชื่อถือได้",
        """- ดึงเฉพาะสาระสำคัญ ตัวเลข และข้อสรุปที่นำไปใช้ต่อได้ทันที
- ใช้หัวข้อ/ตารางสั้นๆ เมื่อเปรียบเทียบหลายตัวเลือก
- แยกข้อเท็จจริงที่ตรวจแล้วออกจากข้อสันนิษฐาน""",
    ),
}


class SkillManager:
    def __init__(self, skills_dir: Path):
        self.skills_dir = skills_dir
        self.lock = threading.Lock()
        self._seed_defaults()

    def _seed_defaults(self) -> None:
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        for name, (desc, body) in BUILTIN_PRO_SKILLS.items():
            p = self.skills_dir / f"{name}.md"
            if not p.exists():
                p.write_text(f"---\nname: {name}\ndescription: {desc}\n---\n{body.strip()}\n", encoding="utf-8")

    def _parse_skill(self, p: Path) -> dict[str, Any]:
        raw = p.read_text(encoding="utf-8", errors="replace")
        name = p.stem
        desc = ""
        body = raw
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", raw, re.DOTALL)
        if m:
            hdr, body = m.group(1), m.group(2)
            for line in hdr.splitlines():
                if line.startswith("name:"):
                    name = line.split(":", 1)[1].strip()
                elif line.startswith("description:"):
                    desc = line.split(":", 1)[1].strip()
        return {
            "name": name,
            "description": desc or "Custom Skill",
            "content": body.strip(),
            "path": str(p),
            "always_on": name in ALWAYS_ON_SKILLS,
        }

    def list_skills(self) -> list[dict[str, Any]]:
        with self.lock:
            out = []
            for p in sorted(self.skills_dir.glob("*.md")):
                info = self._parse_skill(p)
                out.append({"name": info["name"], "description": info["description"], "always_on": info["always_on"]})
            return out

    def load_skill(self, name: str) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "-", (name or "").strip()).lower()
        p = self.skills_dir / f"{clean}.md"
        if not p.exists():
            for cand in self.skills_dir.glob("*.md"):
                if clean in cand.stem.lower():
                    p = cand
                    break
        if not p.exists():
            return {"error": f"ไม่พบ Skill '{name}'"}
        return self._parse_skill(p)

    def save_skill(self, name: str, description: str, content: str) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "-", (name or "").strip()).strip("-").lower()
        if not clean:
            return {"error": "ชื่อ Skill ไม่ถูกต้อง"}
        p = self.skills_dir / f"{clean}.md"
        existed = p.exists()
        p.write_text(f"---\nname: {clean}\ndescription: {description or 'Custom Skill'}\n---\n{content.strip()}\n", encoding="utf-8")
        return {"status": "updated" if existed else "saved", "name": clean, "path": str(p)}

    def delete_skill(self, name: str) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "-", (name or "").strip()).lower()
        if clean in ALWAYS_ON_SKILLS:
            return {"error": f"Skill '{clean}' เป็น Skill หลักที่ติดตัวทุกรอบ ลบไม่ได้"}
        p = self.skills_dir / f"{clean}.md"
        if p.exists():
            p.unlink()
            return {"status": "deleted", "name": clean}
        return {"error": f"ไม่พบ Skill '{name}'"}

    def always_on_prompt(self) -> str:
        blocks = []
        for sname in ALWAYS_ON_SKILLS:
            p = self.skills_dir / f"{sname}.md"
            content = ""
            if p.exists():
                info = self._parse_skill(p)
                content = info.get("content", "").strip()
            if not content and sname in BUILTIN_PRO_SKILLS:
                content = BUILTIN_PRO_SKILLS[sname][1].strip()
            if content:
                blocks.append(content)
        return "\n\n".join(blocks)

    def catalog_prompt(self) -> str:
        parts = []
        ao = self.always_on_prompt()
        if ao:
            parts.append(ao)
        items = [s for s in self.list_skills() if not s.get("always_on")]
        if items:
            lines = ["Skills เสริม (โหลดเมื่อจำเป็นด้วย load_skill(name); อัปเดต/เพิ่มด้วย save_skill):"]
            for s in items:
                d = (s["description"] or "")[:95]
                lines.append(f"- {s['name']}: {d}")
            parts.append("\n".join(lines))
        return "\n\n".join(parts)


SKILL_MANAGER = SkillManager(SKILLS_DIR)


def list_skills() -> dict[str, Any]:
    items = SKILL_MANAGER.list_skills()
    return {"count": len(items), "skills": items}


def load_skill(name: str) -> dict[str, Any]:
    return SKILL_MANAGER.load_skill(name=name)


def save_skill(name: str, description: str, content: str) -> dict[str, Any]:
    return SKILL_MANAGER.save_skill(name=name, description=description, content=content)


def delete_skill(name: str) -> dict[str, Any]:
    return SKILL_MANAGER.delete_skill(name=name)


# ==============================================================================
# UNLIMITED CUSTOM TOOL LEARNING (ANY LANGUAGE)
# ==============================================================================
class CustomToolManager:
    def __init__(self, tools_dir: Path):
        self.tools_dir = tools_dir
        self.lock = threading.Lock()
        self.tools: dict[str, dict[str, Any]] = {}
        self._load_all()

    def _load_all(self) -> None:
        for meta_file in sorted(self.tools_dir.glob("*.json")):
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                name = meta.get("name", "")
                if name:
                    self.tools[name] = meta
            except Exception:
                pass

    def learn(self, name: str, description: str, language: str, code: str, parameters_json: str = "{}") -> dict[str, Any]:
        clean_name = re.sub(r"[^a-zA-Z0-9_]", "_", (name or "").strip()).strip("_").lower()
        if not clean_name:
            return {"error": "ชื่อ tool ไม่ถูกต้อง (ใช้ตัวอักษรอังกฤษ/ตัวเลข/_)"}
        lang = (language or "python").strip().lower()
        ext_map = {"python": "py", "py": "py", "javascript": "js", "js": "js", "node": "js", "powershell": "ps1", "ps1": "ps1", "batch": "bat", "bat": "bat", "bash": "sh", "sh": "sh", "c": "c", "cpp": "cpp"}
        ext = ext_map.get(lang, lang if lang.isalnum() else "py")
        try:
            params = json.loads(parameters_json) if parameters_json.strip() else {}
            if "type" not in params:
                params = {"type": "object", "properties": params}
        except Exception:
            params = {"type": "object", "properties": {"input": {"type": "string"}}}

        code_file = self.tools_dir / f"{clean_name}.{ext}"
        code_file.write_text(code, encoding="utf-8")
        meta = {
            "name": clean_name,
            "description": description or f"Custom tool ({lang})",
            "language": lang,
            "code_file": str(code_file),
            "parameters": params,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        (self.tools_dir / f"{clean_name}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        with self.lock:
            self.tools[clean_name] = meta
        return {"status": "learned", "name": clean_name, "language": lang, "file": str(code_file), "total_custom_tools": len(self.tools)}

    def forget(self, name: str) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_]", "_", (name or "").strip()).lower()
        with self.lock:
            meta = self.tools.pop(clean, None)
        if not meta:
            return {"error": f"ไม่พบ custom tool '{name}'"}
        for p in (self.tools_dir / f"{clean}.json", Path(meta.get("code_file", ""))):
            try:
                if p.exists():
                    p.unlink()
            except Exception:
                pass
        return {"status": "deleted", "name": clean}

    def list_all(self) -> dict[str, Any]:
        with self.lock:
            items = [{"name": k, "language": v.get("language"), "description": v.get("description"), "created_at": v.get("created_at")} for k, v in self.tools.items()]
        return {"count": len(items), "tools": items}

    def schemas(self) -> list[dict[str, Any]]:
        with self.lock:
            return [{"name": m["name"], "description": m["description"], "parameters": m.get("parameters", {"type": "object", "properties": {}})} for m in self.tools.values()]

    def run_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            meta = self.tools.get(name)
        if not meta:
            return {"error": f"ไม่พบ custom tool '{name}'"}
        code_path = Path(meta["code_file"])
        if not code_path.exists():
            return {"error": f"ไม่พบไฟล์โค้ดของ tool '{name}'"}
        lang = meta.get("language", "python").lower()
        env = os.environ.copy()
        args_json = json.dumps(args or {}, ensure_ascii=False)
        env["LOCALAI_TOOL_ARGS"] = args_json

        if lang in ("python", "py"):
            cmd = [sys.executable, str(code_path)]
        elif lang in ("javascript", "js", "node"):
            node = shutil.which("node")
            if not node:
                return {"error": "ไม่พบ Node.js"}
            cmd = [node, str(code_path)]
        elif lang in ("powershell", "ps1"):
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(code_path)]
        elif lang in ("batch", "bat"):
            cmd = ["cmd.exe", "/c", str(code_path)]
        elif lang in ("bash", "sh"):
            sh_bin = shutil.which("bash") or "bash"
            cmd = [sh_bin, str(code_path)]
        else:
            code_txt = code_path.read_text(encoding="utf-8", errors="replace")
            return SANDBOX_MANAGER.run(lang, code_txt)

        try:
            proc = subprocess.run(cmd, input=args_json, env=env, capture_output=True, text=True, timeout=45, errors="replace")
            out = proc.stdout.strip()
            try:
                parsed = json.loads(out)
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
            return {"exit_code": proc.returncode, "stdout": out[-6000:], "stderr": proc.stderr.strip()[-3000:]}
        except Exception as exc:
            return {"error": str(exc)}


CUSTOM_TOOL_MANAGER = CustomToolManager(CUSTOM_TOOLS_DIR)


def learn_custom_tool(name: str, description: str, language: str, code: str, parameters_json: str = "{}") -> dict[str, Any]:
    return CUSTOM_TOOL_MANAGER.learn(name=name, description=description, language=language, code=code, parameters_json=parameters_json)


def list_custom_tools() -> dict[str, Any]:
    return CUSTOM_TOOL_MANAGER.list_all()


def forget_custom_tool(name: str) -> dict[str, Any]:
    return CUSTOM_TOOL_MANAGER.forget(name=name)


# ==============================================================================
# ALWAYS-ON SERVICES (ANY LANGUAGE, AUTO-RESTART WATCHDOG, BOOT STARTUP)
# ==============================================================================
class AlwaysOnServiceManager:
    def __init__(self, services_dir: Path):
        self.services_dir = services_dir
        self.lock = threading.Lock()
        self.services: dict[str, dict[str, Any]] = {}
        self.stop_events: dict[str, threading.Event] = {}

    def _build_cmd(self, lang: str, svc_dir: Path, code: str) -> tuple[list[str], Path]:
        ext_map = {"python": "py", "py": "py", "javascript": "js", "js": "js", "node": "js", "powershell": "ps1", "ps1": "ps1", "batch": "bat", "bat": "bat", "bash": "sh", "sh": "sh", "go": "go", "c": "c", "cpp": "cpp"}
        ext = ext_map.get(lang, lang if lang.isalnum() else "py")
        src_file = svc_dir / f"service.{ext}"
        src_file.write_text(code, encoding="utf-8")

        if ext == "py":
            return [sys.executable, "-u", str(src_file)], src_file
        if ext == "js":
            return [shutil.which("node") or "node", str(src_file)], src_file
        if ext == "ps1":
            return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(src_file)], src_file
        if ext == "bat":
            return ["cmd.exe", "/c", str(src_file)], src_file
        if ext == "sh":
            return [shutil.which("bash") or "bash", str(src_file)], src_file
        if ext == "go":
            return [shutil.which("go") or "go", "run", str(src_file)], src_file
        if ext in ("c", "cpp"):
            comp = shutil.which("g++" if ext == "cpp" else "gcc") or ("g++" if ext == "cpp" else "gcc")
            exe = svc_dir / ("service.exe" if sys.platform.startswith("win") else "service.out")
            subprocess.run([comp, str(src_file), "-o", str(exe)], cwd=str(svc_dir), check=True)
            return [str(exe)], src_file
        return [sys.executable, "-u", str(src_file)], src_file

    def deploy(self, name: str, language: str, code: str, auto_restart: bool = True, start_on_boot: bool = False) -> dict[str, Any]:
        clean = re.sub(r"[^a-zA-Z0-9_-]", "_", (name or "svc").strip()).strip("_") or f"svc_{int(time.time())}"
        lang = (language or "python").strip().lower()
        svc_dir = self.services_dir / clean
        svc_dir.mkdir(parents=True, exist_ok=True)
        if not confirm_if_needed(f"เปิดบริการรันตลอด '{clean}' ({lang})"):
            return {"status": "cancelled"}
        try:
            cmd, src_file = self._build_cmd(lang, svc_dir, code)
        except Exception as exc:
            return {"error": f"คอมไพล์/เตรียมบริการไม่สำเร็จ: {exc}"}

        # Stop existing if redeploying
        self.stop(clean)

        log_file = svc_dir / "service.log"
        ev = threading.Event()
        rec = {
            "name": clean,
            "language": lang,
            "status": "running",
            "restarts": 0,
            "auto_restart": bool(auto_restart),
            "start_on_boot": bool(start_on_boot),
            "cmd": cmd,
            "src_file": str(src_file),
            "log_file": str(log_file),
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        with self.lock:
            self.services[clean] = rec
            self.stop_events[clean] = ev

        if start_on_boot and sys.platform.startswith("win"):
            try:
                startup = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
                if startup.exists():
                    boot_bat = startup / f"LocalAI_Service_{clean}.bat"
                    boot_bat.write_text("@echo off" + chr(10) + "start /b "" " + " ".join(f'"{c}"' for c in cmd) + chr(10), encoding="utf-8")
            except Exception:
                pass

        def _watchdog() -> None:
            while not ev.is_set():
                try:
                    with open(log_file, "a", encoding="utf-8") as lf:
                        lf.write(f"[{datetime.now().strftime('%H:%M:%S')}] Starting: {' '.join(cmd)}\n")
                        lf.flush()
                        proc = subprocess.Popen(cmd, cwd=str(svc_dir), stdout=lf, stderr=subprocess.STDOUT)
                        while proc.poll() is None:
                            if ev.is_set():
                                proc.terminate()
                                break
                            time.sleep(0.5)
                        rc = proc.returncode
                except Exception as exc:
                    rc = -1
                    with open(log_file, "a", encoding="utf-8") as lf:
                        lf.write(f"[{datetime.now().strftime('%H:%M:%S')}] Error: {exc}\n")

                if ev.is_set() or not auto_restart:
                    with self.lock:
                        if clean in self.services:
                            self.services[clean]["status"] = "stopped" if ev.is_set() else f"exited({rc})"
                    return
                with self.lock:
                    if clean in self.services:
                        self.services[clean]["restarts"] += 1
                time.sleep(3)

        threading.Thread(target=_watchdog, daemon=True).start()
        return {"status": "running_always_on", "name": clean, "language": lang, "log_file": str(log_file), "auto_restart": auto_restart}

    def stop(self, name: str) -> dict[str, Any]:
        ev = self.stop_events.get(name)
        if ev:
            ev.set()
        with self.lock:
            if name in self.services:
                self.services[name]["status"] = "stopped"
                return {"status": "stopped", "name": name}
        return {"status": "not_running", "name": name}

    def manage(self, action: str = "list", name: str = "") -> dict[str, Any]:
        act = (action or "list").strip().lower()
        if act == "list":
            with self.lock:
                return {"count": len(self.services), "services": list(self.services.values())}
        if act == "stop" and name:
            return self.stop(name)
        if act == "logs" and name:
            lf = self.services_dir / name / "service.log"
            if lf.exists():
                return {"name": name, "logs": lf.read_text(encoding="utf-8", errors="replace")[-4000:]}
            return {"error": f"ไม่พบ log ของ '{name}'"}
        return {"error": "ใช้ action: list, stop, logs"}


SERVICE_MANAGER = AlwaysOnServiceManager(SERVICES_DIR)


def deploy_always_on_service(name: str, language: str, code: str, auto_restart: bool = True, start_on_boot: bool = False) -> dict[str, Any]:
    return SERVICE_MANAGER.deploy(name=name, language=language, code=code, auto_restart=auto_restart, start_on_boot=start_on_boot)


def manage_always_on_service(action: str = "list", name: str = "") -> dict[str, Any]:
    return SERVICE_MANAGER.manage(action=action, name=name)


MAX_AI_AGENT_CLONES = 10


class CloneManager:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        backend = cfg.get("backend", "gemini")
        self.max_workers = 10 if backend == "gemini" else PROFILE["max_clones_ollama"]
        self.max_ai_agents = MAX_AI_AGENT_CLONES
        self.executor = ThreadPoolExecutor(max_workers=self.max_workers)
        self.lock = threading.Lock()
        self.clones: dict[str, dict[str, Any]] = {}
        self.futures: list[Any] = []
        self.counter = 0

    def _active_agent_count(self) -> int:
        return sum(1 for c in self.clones.values() if c.get("clone_type") == "agent" and c.get("status") == "running")

    def spawn(self, name: str, role: str, task: str, allow_tools: str = "coding", clone_type: str = "") -> dict[str, Any]:
        ctype = (clone_type or ("agent" if allow_tools == "full" else "normal")).strip().lower()
        if ctype not in ("normal", "agent"):
            ctype = "agent" if allow_tools == "full" else "normal"
        with self.lock:
            if ctype == "agent":
                active_agents = self._active_agent_count()
                if active_agents >= self.max_ai_agents:
                    return {
                        "error": f"บอท AI Agent โคลนครบ {self.max_ai_agents} ตัวแล้ว (รอให้ตัวเดิมเสร็จก่อน หรือใช้บอทปกติซึ่งโคลนได้ไม่จำกัด)",
                        "active_agents": active_agents,
                        "max_ai_agents": self.max_ai_agents,
                    }
            self.counter += 1
            clone_id = f"{'agent' if ctype == 'agent' else 'bot'}_{self.counter}"
            record = {
                "id": clone_id,
                "name": name or (f"Agent-{self.counter}" if ctype == "agent" else f"Bot-{self.counter}"),
                "role": role or "Specialist",
                "task": task,
                "allow_tools": allow_tools,
                "clone_type": ctype,
                "status": "running",
                "result": None,
            }
            self.clones[clone_id] = record
        if ACTIVE_SPINNER:
            ACTIVE_SPINNER.update(f"Cloned {record['name']} ({ctype}/{role})...")
        if ctype == "normal":
            # Normal bots have NO queue/pool cap — launch directly in lightweight daemon thread
            t = threading.Thread(target=self._run_worker, args=(clone_id, role, task, allow_tools), daemon=True)
            t.start()
            self.futures.append(t)
        else:
            fut = self.executor.submit(self._run_worker, clone_id, role, task, allow_tools)
            self.futures.append(fut)
        return {
            "clone_id": clone_id,
            "name": record["name"],
            "clone_type": ctype,
            "allow_tools": allow_tools,
            "status": "running",
            "max_ai_agents": self.max_ai_agents,
            "max_normal_clones": "unlimited",
        }

    def _run_worker(self, clone_id: str, role: str, task: str, allow_tools: str = "coding") -> None:
        proj = str(STATE["project_dir"]) if STATE["project_dir"] else "(ยังไม่ได้กำหนดโฟลเดอร์โปรเจกต์)"
        worker_prompt = f"คุณคือ AI โคลนเฉพาะทาง บทบาท: {role}\nโฟลเดอร์โปรเจกต์ปัจจุบัน: {proj}\nจงทำงานที่ได้รับมอบหมายให้สำเร็จเพื่อช่วยลดภาระ AI หลัก แล้วสรุปผลลัพธ์ภาษาไทยอย่างชัดเจน"
        worker_history: list[dict[str, Any]] = []
        if allow_tools == "full":
            w_schemas = get_main_schemas()
        elif allow_tools == "coding":
            w_schemas = CLONE_CODING_SCHEMAS
        else:
            w_schemas = CLONE_TOOL_SCHEMAS
        try:
            backend = self.cfg.get("backend", "gemini")
            if backend == "gemini":
                output = run_gemini_turn(self.cfg, worker_history, task, system_prompt=worker_prompt, schemas=w_schemas, label=clone_id)
            else:
                output = run_ollama_turn(self.cfg, worker_history, task, system_prompt=worker_prompt, schemas=w_schemas, label=clone_id)
            status = "done"
        except Exception as exc:
            output = f"เกิดข้อผิดพลาด: {exc}"
            status = "error"
        with self.lock:
            self.clones[clone_id]["status"] = status
            self.clones[clone_id]["result"] = output

    def wait_all(self) -> dict[str, Any]:
        if ACTIVE_SPINNER:
            ACTIVE_SPINNER.update("Waiting for cloned AI workers...")
        for f in list(self.futures):
            if isinstance(f, threading.Thread):
                f.join()
            else:
                f.result()
        return self.list_all()

    def list_all(self) -> dict[str, Any]:
        with self.lock:
            items = [dict(v) for v in self.clones.values()]
        n_normal = sum(1 for c in items if c.get("clone_type") == "normal")
        n_agent = sum(1 for c in items if c.get("clone_type") == "agent")
        return {
            "total": len(items),
            "normal_clones": n_normal,
            "agent_clones": n_agent,
            "max_normal_clones": "unlimited",
            "max_ai_agents": self.max_ai_agents,
            "clones": items,
        }


CLONE_MANAGER: CloneManager | None = None


def spawn_clone_bot(name: str, role: str, task: str, allow_tools: str = "coding", clone_type: str = "") -> dict[str, Any]:
    return CLONE_MANAGER.spawn(name=name, role=role, task=task, allow_tools=allow_tools, clone_type=clone_type) if CLONE_MANAGER else {"error": "ระบบโคลน AI ยังไม่พร้อม"}


def delegate_parallel_clones(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    if not CLONE_MANAGER:
        return {"error": "ระบบโคลน AI ยังไม่พร้อม"}
    spawned = []
    for item in tasks:
        spawned.append(CLONE_MANAGER.spawn(
            name=str(item.get("name", "Worker")),
            role=str(item.get("role", "Specialist")),
            task=str(item.get("task", "")),
            allow_tools=str(item.get("allow_tools", "coding")),
        ))
    res = CLONE_MANAGER.wait_all()
    return {"spawned": len(spawned), "results": res}


def wait_for_clones() -> dict[str, Any]:
    return CLONE_MANAGER.wait_all() if CLONE_MANAGER else {"error": "ระบบโคลน AI ยังไม่พร้อม"}


def list_clones() -> dict[str, Any]:
    return CLONE_MANAGER.list_all() if CLONE_MANAGER else {"error": "ระบบโคลน AI ยังไม่พร้อม"}


# ==============================================================================
# TOOL REGISTRIES
# ==============================================================================
TOOL_FUNCTIONS = {
    "set_project": set_project,
    "search_files": search_files,
    "search_content": search_content,
    "list_directory": list_directory,
    "read_text_file": read_text_file,
    "write_file": write_file,
    "edit_file": edit_file,
    "web_fetch": web_fetch,
    "open_url": open_url,
    "download_file": download_file,
    "launch_app": launch_app,
    "run_shell_command": run_shell_command,
    "run_background_task": run_background_task,
    "list_background_tasks": list_background_tasks,
    "stop_background_task": stop_background_task,
    "capture_screen": capture_screen,
    "screen_action": screen_action,
    "list_open_windows": list_open_windows,
    "clipboard_action": clipboard_action,
    "check_installed_tools": check_installed_tools,
    "get_system_status": get_system_status,
    "spawn_clone_bot": spawn_clone_bot,
    "wait_for_clones": wait_for_clones,
    "list_clones": list_clones,
    "run_in_sandbox": run_in_sandbox,
    "dispatch_overnight_task": dispatch_overnight_task,
    "jump_to_task": jump_to_task,
    "check_overnight_tasks": check_overnight_tasks,
    "cancel_overnight_task": cancel_overnight_task,
    "manage_web_server": manage_web_server,
    "fetch_internet_file": fetch_internet_file,
    "delegate_parallel_clones": delegate_parallel_clones,
    "system_power_or_service": system_power_or_service,
    "remember_fact": remember_fact,
    "recall_facts": recall_facts,
    "inspect_system_files": inspect_system_files,
    "notify_user": notify_user,
    "manage_windows_apps": manage_windows_apps,
    "manage_schedule": manage_schedule,
    "zip_or_unzip": zip_or_unzip,
    "system_media_or_volume": system_media_or_volume,
    "list_skills": list_skills,
    "load_skill": load_skill,
    "save_skill": save_skill,
    "delete_skill": delete_skill,
    "learn_custom_tool": learn_custom_tool,
    "list_custom_tools": list_custom_tools,
    "forget_custom_tool": forget_custom_tool,
    "deploy_always_on_service": deploy_always_on_service,
    "manage_always_on_service": manage_always_on_service,
}

SHARED_SCHEMAS = [
    {"name": "search_files", "description": "สแกนหาไฟล์แบบฉลาด (ค้นหาหลายที่อัตโนมัติ: auto, desktop, downloads, documents, home, และไดรฟ์อื่นๆ)", "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "folder": {"type": "string"}, "extension": {"type": "string"}, "max_results": {"type": "integer"}}}},
    {"name": "search_content", "description": "ค้นหาข้อความหรือโค้ดภายในไฟล์ข้อความ/โค้ด (grep)", "parameters": {"type": "object", "properties": {"text_query": {"type": "string"}, "folder": {"type": "string"}, "extension": {"type": "string"}, "max_results": {"type": "integer"}}, "required": ["text_query"]}},
    {"name": "list_directory", "description": "ดูรายการไฟล์ในโฟลเดอร์", "parameters": {"type": "object", "properties": {"folder": {"type": "string"}, "max_items": {"type": "integer"}}}},
    {"name": "read_text_file", "description": "อ่านเนื้อหาไฟล์ข้อความหรือโค้ด", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "max_chars": {"type": "integer"}}, "required": ["file_path"]}},
    {"name": "web_fetch", "description": "ดึงเนื้อหาข้อความจากหน้าเว็บ URL มาอ่านสรุป", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "max_chars": {"type": "integer"}}, "required": ["url"]}},
    {"name": "list_open_windows", "description": "ดูโปรแกรมและชื่อแท็บ/หน้าต่างที่เปิดอยู่บน Windows", "parameters": {"type": "object", "properties": {}}},
    {"name": "check_installed_tools", "description": "เช็กโปรแกรมติดตั้งในเครื่อง (ffmpeg, blender, python, git, npx, yt-dlp)", "parameters": {"type": "object", "properties": {}}},
    {"name": "get_system_status", "description": "เช็ก RAM คงเหลือ พื้นที่ว่าง โหมด โปรเจกต์ และ MCP", "parameters": {"type": "object", "properties": {}}},
]

CLONE_TOOL_SCHEMAS = list(SHARED_SCHEMAS)
CLONE_CODING_SCHEMAS = SHARED_SCHEMAS + [
    {"name": "write_file", "description": "สร้างหรือเขียนไฟล์", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "content": {"type": "string"}}, "required": ["file_path", "content"]}},
    {"name": "edit_file", "description": "แก้ไข/แทรกข้อความในไฟล์เดิม", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "mode": {"type": "string"}, "text": {"type": "string"}, "target_text": {"type": "string"}}, "required": ["file_path", "mode", "text"]}},
    {"name": "run_in_sandbox", "description": "รันโค้ดใน Sandbox แยกปลอดภัย", "parameters": {"type": "object", "properties": {"language": {"type": "string"}, "code": {"type": "string"}, "timeout_sec": {"type": "integer"}}, "required": ["language", "code"]}},
    {"name": "fetch_internet_file", "description": "ดึงไฟล์/ZIP/โค้ดจากอินเทอร์เน็ตมาใช้งาน", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "save_to": {"type": "string"}, "filename": {"type": "string"}, "extract_archive": {"type": "boolean"}, "read_text": {"type": "boolean"}}, "required": ["url"]}},
]

MAIN_BASE_SCHEMAS = SHARED_SCHEMAS + [
    {"name": "set_project", "description": "สร้าง/กำหนดโฟลเดอร์โปรเจกต์เฉพาะเมื่อผู้ใช้สั่ง", "parameters": {"type": "object", "properties": {"target_path_or_name": {"type": "string"}}, "required": ["target_path_or_name"]}},
    {"name": "write_file", "description": "สร้างหรือเขียนไฟล์ใหม่ลงในโปรเจกต์หรือ path เต็ม (มีสำรองไฟล์และแสดง diff)", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "content": {"type": "string"}}, "required": ["file_path", "content"]}},
    {"name": "edit_file", "description": "แทรก/ต่อท้าย/แทนที่ข้อความภายในไฟล์เดิม (mode: append, prepend, replace, insert_after)", "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "mode": {"type": "string"}, "text": {"type": "string"}, "target_text": {"type": "string"}}, "required": ["file_path", "mode", "text"]}},
    {"name": "capture_screen", "description": "จับภาพหน้าจอคอมปัจจุบันเพื่อให้ AI มองเห็นหน้าจอและพิกัด x,y", "parameters": {"type": "object", "properties": {"max_width": {"type": "integer"}}}},
    {"name": "screen_action", "description": "คลิก/ดับเบิลคลิก/คลิกขวา/พิมพ์ข้อความ/กดคีย์ลัดบนหน้าจอ", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "x": {"type": "integer"}, "y": {"type": "integer"}, "text": {"type": "string"}, "key": {"type": "string"}}, "required": ["action"]}},
    {"name": "open_url", "description": "เปิดเว็บไซต์ในเบราว์เซอร์", "parameters": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
    {"name": "download_file", "description": "ดาวน์โหลดไฟล์จาก URL", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "filename": {"type": "string"}, "save_to": {"type": "string"}}, "required": ["url"]}},
    {"name": "launch_app", "description": "เปิดโปรแกรม แอป หรือไฟล์บน Windows", "parameters": {"type": "object", "properties": {"app_or_path": {"type": "string"}}, "required": ["app_or_path"]}},
    {"name": "run_shell_command", "description": "รันคำสั่ง CMD/PowerShell (python, ffmpeg, blender, yt-dlp, git)", "parameters": {"type": "object", "properties": {"command": {"type": "string"}, "timeout_sec": {"type": "integer"}}, "required": ["command"]}},
    {"name": "run_background_task", "description": "รันคำสั่งหรือระบบในพื้นหลังแบบไม่บล็อกแชท", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "command": {"type": "string"}}, "required": ["name", "command"]}},
    {"name": "list_background_tasks", "description": "ดูสถานะและ log ล่าสุดของงานพื้นหลังทั้งหมด", "parameters": {"type": "object", "properties": {}}},
    {"name": "stop_background_task", "description": "หยุดงานพื้นหลังตาม task_id", "parameters": {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}},
    {"name": "clipboard_action", "description": "อ่านหรือคัดลอกข้อความลง Clipboard (action: read/write)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "text": {"type": "string"}}, "required": ["action"]}},
    {"name": "spawn_clone_bot", "description": "โคลน AI ลูกทำงานอิสระในพื้นหลัง", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "role": {"type": "string"}, "task": {"type": "string"}}, "required": ["name", "role", "task"]}},
    {"name": "wait_for_clones", "description": "รอให้ AI โคลนทำงานเสร็จแล้วรวมผลลัพธ์", "parameters": {"type": "object", "properties": {}}},
    {"name": "list_clones", "description": "ดูสถานะและผลลัพธ์ของ AI โคลนทั้งหมด", "parameters": {"type": "object", "properties": {}}},
    {"name": "run_in_sandbox", "description": "รันโค้ดใน Sandbox แยกปลอดภัย (รองรับ python, javascript, powershell, batch, bash, c, cpp)", "parameters": {"type": "object", "properties": {"language": {"type": "string"}, "code": {"type": "string"}, "timeout_sec": {"type": "integer"}, "keep_files": {"type": "boolean"}}, "required": ["language", "code"]}},
    {"name": "dispatch_overnight_task", "description": "สั่งงาน AI ทำงานอัตโนมัติข้ามคืนในพื้นหลัง (กันเครื่องหลับ + เก็บ log)", "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "goal": {"type": "string"}, "max_steps": {"type": "integer"}}, "required": ["title", "goal"]}},
    {"name": "jump_to_task", "description": "ให้ AI กระโดดไปทำ task ใหม่ทันที (พักหรือสลับจาก task เดิมตามคำสั่ง AI)", "parameters": {"type": "object", "properties": {"new_title": {"type": "string"}, "new_goal": {"type": "string"}, "from_task_id": {"type": "string"}, "pause_previous": {"type": "boolean"}, "max_steps": {"type": "integer"}}, "required": ["new_title", "new_goal"]}},
    {"name": "check_overnight_tasks", "description": "เช็กสถานะและความคืบหน้าของงานข้ามคืนทั้งหมด", "parameters": {"type": "object", "properties": {}}},
    {"name": "cancel_overnight_task", "description": "ยกเลิกงานข้ามคืนตาม task_id", "parameters": {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}},
    {"name": "manage_web_server", "description": "เปิด/ปิด/ตั้งรหัส/ดูสถานะเว็บ Local AI Studio (LAN และ Public URL จากที่ไหนก็ได้ พร้อมโหมด Log out)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "port": {"type": "integer"}, "public": {"type": "boolean"}, "password": {"type": "string"}, "open_browser": {"type": "boolean"}}, "required": ["action"]}},
    {"name": "fetch_internet_file", "description": "ดึงไฟล์จากอินเทอร์เน็ต (ZIP/โค้ด/ข้อมูล) แตกไฟล์และอ่านหรือรันใน Sandbox ได้ทันที", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "save_to": {"type": "string"}, "filename": {"type": "string"}, "extract_archive": {"type": "boolean"}, "read_text": {"type": "boolean"}, "run_in_sandbox_lang": {"type": "string"}}, "required": ["url"]}},
    {"name": "delegate_parallel_clones", "description": "โคลนบอทลูกหลายตัวทำงานพร้อมกันในรอบเดียวเพื่อลดภาระ AI หลัก (tasks: [{name, role, task, allow_tools}])", "parameters": {"type": "object", "properties": {"tasks": {"type": "array", "items": {"type": "object"}}}, "required": ["tasks"]}},
    {"name": "system_power_or_service", "description": "คำสั่งระบบ: restart_bot, restart_pc, shutdown_pc, cancel_shutdown, sleep_pc, lock_pc, kill_process, flush_dns, clean_temp", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "delay_sec": {"type": "integer"}, "target": {"type": "string"}}, "required": ["action"]}},
    {"name": "remember_fact", "description": "บันทึกข้อมูลหรือความชอบสำคัญลงความจำถาวรข้ามรอบ", "parameters": {"type": "object", "properties": {"key": {"type": "string"}, "value": {"type": "string"}}, "required": ["key", "value"]}},
    {"name": "recall_facts", "description": "ดึงข้อมูลที่เคยบันทึกไว้ในความจำถาวร", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}},
    {"name": "inspect_system_files", "description": "เข้าถึงไฟล์และโฟลเดอร์ระบบ Windows (windows, system32, hosts, program_files, programdata, appdata, localappdata, temp หรือ path เต็ม)", "parameters": {"type": "object", "properties": {"target": {"type": "string"}, "query": {"type": "string"}, "max_items": {"type": "integer"}}}},
    {"name": "notify_user", "description": "ส่งการแจ้งเตือนเด้งมุมจอ Windows พร้อมเสียงเมื่อทำงานเสร็จหรือมีเรื่องสำคัญ", "parameters": {"type": "object", "properties": {"title": {"type": "string"}, "message": {"type": "string"}, "sound": {"type": "boolean"}}, "required": ["title", "message"]}},
    {"name": "manage_windows_apps", "description": "ดูแอปที่ติดตั้งใน Windows หรือสั่ง focus / minimize / close หน้าต่างโปรแกรม", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "query": {"type": "string"}}, "required": ["action"]}},
    {"name": "manage_schedule", "description": "สร้าง/ดู/ลบตารางงานอัตโนมัติใน Windows Task Scheduler (list, create, delete)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "task_name": {"type": "string"}, "command": {"type": "string"}, "trigger_time": {"type": "string"}}, "required": ["action"]}},
    {"name": "zip_or_unzip", "description": "บีบอัดไฟล์/โฟลเดอร์เป็น .zip หรือแตกไฟล์ .zip (action: zip | unzip)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "source_path": {"type": "string"}, "dest_path": {"type": "string"}}, "required": ["action", "source_path"]}},
    {"name": "list_skills", "description": "ดูรายการ Skill ทั้งหมดที่มี", "parameters": {"type": "object", "properties": {}}},
    {"name": "load_skill", "description": "ให้ AI เลือกอ่านคู่มือ Skill ที่เกี่ยวข้องก่อนลงมือทำงานซับซ้อน", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "save_skill", "description": "สร้างหรืออัปเดต Skill ใหม่ไม่จำกัด", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "description": {"type": "string"}, "content": {"type": "string"}}, "required": ["name", "description", "content"]}},
    {"name": "delete_skill", "description": "ลบ Skill ที่ไม่ใช้แล้ว", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "learn_custom_tool", "description": "สร้างและเรียนรู้ tool ใหม่ได้ไม่จำกัดด้วยภาษาใดก็ได้ (python, javascript, powershell, batch, bash, c, cpp) แล้วนำมาใช้ได้ทันที", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "description": {"type": "string"}, "language": {"type": "string"}, "code": {"type": "string"}, "parameters_json": {"type": "string"}}, "required": ["name", "description", "language", "code"]}},
    {"name": "list_custom_tools", "description": "ดูรายการ custom tools ทั้งหมดที่ AI เรียนรู้ไว้", "parameters": {"type": "object", "properties": {}}},
    {"name": "forget_custom_tool", "description": "ลบ custom tool ที่เรียนรู้ไว้ออก", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}},
    {"name": "deploy_always_on_service", "description": "เขียนโปรแกรมภาษาใดก็ได้ (python, js, ps1, bat, go, c, cpp) ให้รันตลอด 24/7 พร้อมรีสตาร์ทอัตโนมัติเมื่อหลุด", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "language": {"type": "string"}, "code": {"type": "string"}, "auto_restart": {"type": "boolean"}, "start_on_boot": {"type": "boolean"}}, "required": ["name", "language", "code"]}},
    {"name": "manage_always_on_service", "description": "ดูสถานะ หยุด หรืออ่าน log ของบริการที่รันตลอด (list, stop, logs)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "name": {"type": "string"}}, "required": ["action"]}},
    {"name": "system_media_or_volume", "description": "ควบคุมเสียงและสื่อบน Windows (mute, volume_up, volume_down, play_pause, next_track, prev_track)", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "steps": {"type": "integer"}}, "required": ["action"]}},
]


def get_main_schemas() -> list[dict[str, Any]]:
    return MAIN_BASE_SCHEMAS + CUSTOM_TOOL_MANAGER.schemas() + MCP_MANAGER.schemas


def execute_tool(name: str, args: dict[str, Any], label: str = "Main") -> dict[str, Any]:
    cb = getattr(WEB_STREAM_HOOK, "fn", None)
    if cb:
        try:
            cb(f"▶ กำลังรัน {name}...\n")
        except Exception:
            pass
    if ACTIVE_SPINNER:
        ACTIVE_SPINNER.update(f"Running {name}...")
    if name in MCP_MANAGER.tool_map:
        try:
            res = MCP_MANAGER.call(name, args)
        except Exception as exc:
            res = {"error": f"MCP error: {exc}"}
    elif name in CUSTOM_TOOL_MANAGER.tools:
        res = CUSTOM_TOOL_MANAGER.run_tool(name, args)
    else:
        fn = TOOL_FUNCTIONS.get(name)
        if not fn:
            return {"error": f"ไม่พบคำสั่ง {name}"}
        try:
            res = fn(**args)
        except TypeError as exc:
            res = {"error": f"พารามิเตอร์ไม่ถูกต้อง: {exc}"}
        except Exception as exc:
            res = {"error": f"เกิดข้อผิดพลาดขณะรัน tool: {exc}"}

    status_icon = f"{C.GREEN}✓{C.RESET}" if "error" not in res else f"{C.RED}✗{C.RESET}"
    short_arg = ""
    if name == "run_shell_command":
        short_arg = f" ({str(args.get('command', ''))[:42]})"
    elif "folder" in args:
        short_arg = f" ({args['folder']})"
    elif "file_path" in args:
        short_arg = f" ({Path(str(args['file_path'])).name})"

    cb = getattr(WEB_STREAM_HOOK, "fn", None)
    if cb:
        try:
            mark = "✓" if "error" not in res else "✗"
            cb(f"{mark} Ran {name}{short_arg}\n")
        except Exception:
            pass
    line = f"  {status_icon} {C.GRAY}Ran {name}{short_arg} [{label}]{C.RESET}"
    if ACTIVE_SPINNER:
        ACTIVE_SPINNER.stop(line)
        ACTIVE_SPINNER.update("Thinking...")
        ACTIVE_SPINNER.start()
    else:
        with IO_LOCK:
            print(line)
    return res


# ==============================================================================
# HTTP CLIENT & AI BACKENDS
# ==============================================================================
def http_post_json(url: str, payload: dict[str, Any], timeout: int = 60) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    delays = [1.5, 3.0, 5.0, 8.0, 12.0, 16.0]
    with API_SEMAPHORE:
        time.sleep(0.25)  # Gentle pacing to prevent 503/429 bursts
        for attempt in range(len(delays)):
            req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                if exc.code in (429, 500, 502, 503, 504) and attempt < len(delays) - 1:
                    wait_s = delays[attempt] + random.uniform(0.2, 1.0)
                    if ACTIVE_SPINNER:
                        ACTIVE_SPINNER.update(f"Busy ({exc.code}), retry {attempt + 2}/{len(delays)} in {wait_s:.1f}s...")
                    time.sleep(wait_s)
                    continue
                if exc.code == 404:
                    raise RuntimeError(f"HTTP_404: ไม่พบโมเดล — พิมพ์ /model {DEFAULT_GEMINI_MODEL}") from exc
                if exc.code == 429:
                    raise RuntimeError("HTTP_429: ใช้งานเกินโควต้าชั่วคราว กรุณารอสักครู่") from exc
                if exc.code in (401, 403):
                    raise RuntimeError("API Key ไม่ถูกต้อง (HTTP 401/403) — พิมพ์ /config") from exc
                if exc.code in (500, 502, 503, 504):
                    raise RuntimeError(f"HTTP_{exc.code}: เซิร์ฟเวอร์ AI หนาแน่นชั่วคราว") from exc
                raise RuntimeError(f"HTTP {exc.code}: {body[:400]}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt < len(delays) - 1:
                    time.sleep(delays[attempt])
                    continue
                raise RuntimeError(f"เชื่อมต่อไม่สำเร็จ: {exc}") from exc
    raise RuntimeError("เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ")




# ==============================================================================
# v13 100x ENGINE: TELEMETRY, DIFF TRACKER, SMART PRUNER & AUTO-UPDATER
# ==============================================================================
SESSION_TELEMETRY: dict[str, Any] = {
    "started_at": datetime.now().isoformat(timespec="seconds"),
    "turns": 0,
    "tool_calls": 0,
    "tool_errors": 0,
    "model_fallbacks": 0,
    "est_tokens_saved": 0,
}
CHANGE_LOG: list[dict[str, Any]] = []


def record_file_change(path: str, action: str = "write", size_bytes: int = 0) -> None:
    CHANGE_LOG.append({
        "time": datetime.now().strftime("%H:%M:%S"),
        "action": action,
        "path": str(path),
        "size": int(size_bytes),
    })
    if len(CHANGE_LOG) > 100:
        del CHANGE_LOG[:-100]


def smart_prune_history(history: list[dict[str, Any]], keep_recent: int = 4) -> None:
    """Compacts verbose old tool outputs while keeping recent turns intact (saves tokens)."""
    if len(history) <= keep_recent * 2:
        return
    cutoff = len(history) - keep_recent * 2
    for turn in history[:cutoff]:
        parts = turn.get("parts")
        if not isinstance(parts, list):
            continue
        for p in parts:
            if isinstance(p, dict) and "functionResponse" in p:
                resp = p["functionResponse"].get("response", {})
                if isinstance(resp, dict):
                    s = json.dumps(resp, ensure_ascii=False)
                    if len(s) > 600:
                        saved = (len(s) - 220) // 4
                        SESSION_TELEMETRY["est_tokens_saved"] += max(0, saved)
                        p["functionResponse"]["response"] = {"summary": s[:200] + " ...[pruned for token saving]"}


def updater_status() -> dict[str, Any]:
    me = Path(__file__).resolve()
    sha = _hashlib.sha256(me.read_bytes()).hexdigest() if me.exists() else ""
    bak = me.with_suffix(".py.bak")
    return {
        "current_version": BOT_VERSION,
        "file": me.name,
        "sha256": sha,
        "backup_exists": bak.exists(),
        "default_model": DEFAULT_GEMINI_MODEL,
        "fallback_models": GEMINI_FALLBACK_MODELS,
    }


def updater_backup() -> dict[str, Any]:
    me = Path(__file__).resolve()
    bak = me.with_suffix(".py.bak")
    if me.exists():
        bak.write_bytes(me.read_bytes())
        return {"ok": True, "backup": bak.name, "size": bak.stat().st_size}
    return {"ok": False, "error": "Source file not found"}


def updater_rollback() -> dict[str, Any]:
    me = Path(__file__).resolve()
    bak = me.with_suffix(".py.bak")
    if not bak.exists():
        return {"ok": False, "error": "ไม่พบไฟล์สำรอง .py.bak"}
    me.write_bytes(bak.read_bytes())
    return {"ok": True, "restored_from": bak.name, "note": "กรุณารีสตาร์ตโปรแกรมเพื่อใช้เวอร์ชันที่กู้คืน"}


THINK_PROTOCOL = (
    "[THINK-BEFORE-ACT PROTOCOL] "
    "ห้ามทำแบบไม่คิดหรือเดาคำตอบ: (1) วางแผนสั้น ๆ ก่อนลงมือ "
    "(2) ตรวจไฟล์/สถานะจริงก่อนแก้ (3) หาก tool คืน error ห้ามเรียกซ้ำแบบเดิม ให้วิเคราะห์ต้นเหตุและปรับวิธี "
    "(4) เมื่อแก้โค้ดเสร็จให้ทดสอบ/ตรวจ syntax ก่อนสรุปเสมอ"
)



HYPER_TASK_KEYWORDS = (
    "งานยาว", "ข้ามคืน", "ทำทั้งโปรเจกต์", "สร้างทั้งระบบ", "สร้างเว็บ", "สร้างแอป",
    "อัปเกรดทั้งหมด", "รีแฟกเตอร์", "แก้ทั้งโปรเจกต์", "โคลนบอท", "hyper", "overnight",
    "full stack", "fullstack", "end-to-end", "entire project", "refactor", "build an app",
    "research deeply", "audit everything", "ทดสอบทั้งหมด", "ตรวจให้หมด",
)


def detect_long_task(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t:
        return False
    if any(k in t for k in HYPER_TASK_KEYWORDS):
        return True
    if len(t) >= 220 or t.count("\n") >= 4:
        return True
    return False


HYPER_DIRECTIVE = (
    "[HYPER AUTONOMOUS MODE — LONG TASK DETECTED] "
    "ทำต่อเนื่องจนกว่างานจะเสร็จสมบูรณ์ 100%: "
    "(1) แยกงานย่อยที่ทำคู่ขนานได้แล้วโคลนบอทผู้ช่วยด้วย delegate_parallel_clones หรือ spawn_clone_bot "
    "(2) หลังเขียน/แก้โค้ดต้องรันและตรวจผลจริงใน Sandbox (run_in_sandbox) หรือทดสอบซ้ำจนผ่าน "
    "(3) หากเป็นงานข้ามคืน/ยาวมาก ให้ส่งเข้า dispatch_overnight_task เพื่อรันเบื้องหลังต่อเนื่องได้แม้ผู้ใช้ปิดหน้าเว็บ "
    "(4) สรุปผลลัพธ์จริงที่ตรวจผ่านแล้วเท่านั้น"
)


def _compose_enforced_system_prompt(base_prompt: str) -> str:
    parts = [THINK_PROTOCOL]
    if STATE.get("speed_mode") == "hyper" or STATE.get("turn_hyper"):
        parts.append(HYPER_DIRECTIVE)
    if STATE.get("speed_mode") == "turbo":
        parts.append("[TURBO FAST MODE] ตอบและลงมือให้เร็วที่สุด รวมหลาย tool calls แบบคู่ขนานในรอบเดียว และตัดข้อความที่ไม่จำเป็นออก")
    if os.environ.get("LOCALAI_CLOUD", "0") == "1":
        parts.append(
            "[CLOUD SANDBOX MODE] เมื่อผู้ใช้ขอให้เขียนหรือแก้โค้ด ให้รันทดสอบใน Sandbox (run_in_sandbox) ก่อนเสมอ "
            "แล้วส่งโค้ด ผลลัพธ์การรันจริง และลิงก์ดาวน์โหลดไฟล์ (/file?path=ชื่อไฟล์) ให้ในแชททันที"
        )
    cat = SKILL_MANAGER.catalog_prompt()
    if cat:
        parts.append(cat)
    if base_prompt and base_prompt.strip():
        parts.append(base_prompt.strip())
    return "\n\n".join(parts)


def run_gemini_turn(
    cfg: dict[str, Any],
    history: list[dict[str, Any]],
    user_text: str,
    system_prompt: str = SYSTEM_PROMPT,
    schemas: list[dict[str, Any]] | None = None,
    label: str = "Main",
) -> str:
    api_key = cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("ยังไม่ได้ตั้งค่า Gemini API Key (พิมพ์ /config เพื่อตั้งค่า)")

    model = cfg.get("gemini_model") or DEFAULT_GEMINI_MODEL
    if model in DEPRECATED_MODELS:
        model = DEFAULT_GEMINI_MODEL

    trim_history(history, PROFILE["history_turns"])
    smart_prune_history(history, keep_recent=2 if STATE.get("speed_mode") == "turbo" else 4)
    SESSION_TELEMETRY["turns"] += 1
    history.append({"role": "user", "parts": [{"text": user_text}]})
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    active_schemas = schemas if schemas is not None else get_main_schemas()

    max_rounds = int(os.environ.get("MAX_TOOL_ROUNDS", str(cfg.get("max_tool_rounds", 0))) or 0)
    _auto_hyper = STATE.get("speed_mode") == "hyper" or detect_long_task(user_text)
    STATE["turn_hyper"] = _auto_hyper
    if _auto_hyper and getattr(WEB_STREAM_HOOK, "fn", None):
        try:
            WEB_STREAM_HOOK.fn("[HYPER MODE] ตรวจพบงานยาว — เปิดโหมดทำต่อเนื่อง + ตรวจรัน + โคลนบอทช่วย")
        except Exception:
            pass
    _round = 0
    _last_sig = ""
    _dup_count = 0
    while max_rounds <= 0 or _round < max_rounds:
        _round += 1
        if _round > 1 and ACTIVE_SPINNER:
            ACTIVE_SPINNER.update(f"Long task step {_round}...")
        if _round > 1 and getattr(WEB_STREAM_HOOK, "fn", None):
            try:
                WEB_STREAM_HOOK.fn(f"[Step {_round}] กำลังดำเนินการต่อ...")
            except Exception:
                pass
        payload = {
            "system_instruction": {"parts": [{"text": _compose_enforced_system_prompt(system_prompt)}]},
            "contents": history,
            "tools": [{"function_declarations": active_schemas}],
        }
        resp = None
        last_err: Exception | None = None
        candidates_models = [model] + [m for m in GEMINI_FALLBACK_MODELS if m != model]
        for m_try in candidates_models:
            try_url = f"https://generativelanguage.googleapis.com/v1beta/models/{m_try}:generateContent?key={api_key}"
            try:
                resp = http_post_json(try_url, payload, timeout=18 if STATE.get("speed_mode") == "turbo" else 25)
                break
            except RuntimeError as exc:
                last_err = exc
                msg_e = str(exc)
                if any(tag in msg_e for tag in ("HTTP_503", "HTTP_500", "HTTP_502", "HTTP_504", "HTTP_429", "HTTP_404")):
                    if ACTIVE_SPINNER:
                        SESSION_TELEMETRY["model_fallbacks"] += 1
                        ACTIVE_SPINNER.update(f"Switching backup model ({m_try} busy)...")
                    continue
                raise
        if resp is None:
            raise last_err or RuntimeError("เซิร์ฟเวอร์ AI ไม่ตอบสนอง")
        candidates = resp.get("candidates", [])
        if not candidates:
            return "ขออภัย AI ไม่สามารถสร้างคำตอบได้ในขณะนี้"

        parts = candidates[0].get("content", {}).get("parts", [])
        history.append({"role": "model", "parts": parts})

        function_calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not function_calls:
            texts = [p.get("text", "") for p in parts if "text" in p]
            return "\n".join(t for t in texts if t).strip() or "(ไม่มีข้อความตอบกลับ)"

        response_parts = []
        if len(function_calls) > 1:
            from concurrent.futures import ThreadPoolExecutor as _TPE
            max_w = 8 if (STATE.get("speed_mode") == "hyper" or STATE.get("turn_hyper")) else (6 if STATE.get("speed_mode") == "turbo" else 3)
            def _run_fc(fc_item: dict[str, Any]) -> tuple[str, Any]:
                SESSION_TELEMETRY["tool_calls"] += 1
                res = execute_tool(fc_item["name"], fc_item.get("args", {}) or {}, label=label)
                if isinstance(res, dict) and res.get("error"):
                    SESSION_TELEMETRY["tool_errors"] += 1
                return fc_item["name"], res
            with _TPE(max_workers=min(max_w, len(function_calls))) as ex:
                for fname, res in ex.map(_run_fc, function_calls):
                    response_parts.append({"functionResponse": {"name": fname, "response": res}})
        else:
            for fc in function_calls:
                SESSION_TELEMETRY["tool_calls"] += 1
                result = execute_tool(fc["name"], fc.get("args", {}) or {}, label=label)
                if isinstance(result, dict) and result.get("error"):
                    SESSION_TELEMETRY["tool_errors"] += 1
                response_parts.append({"functionResponse": {"name": fc["name"], "response": result}})
        # Soft anti-stuck detector (never cuts off unlimited long tasks!)
        cur_sig = json.dumps([(fc["name"], fc.get("args", {}) or {}) for fc in function_calls], sort_keys=True, ensure_ascii=False)
        if cur_sig == _last_sig:
            _dup_count += 1
        else:
            _last_sig = cur_sig
            _dup_count = 0
        if _dup_count >= 2:
            response_parts.append({"text": "[SYSTEM HINT] คุณเรียก tool และอาร์กิวเมนต์เดิมซ้ำ 3 รอบแล้ว กรุณาเปลี่ยนวิธีหรือสรุปความคืบหน้าแทน"})
        history.append({"role": "user", "parts": response_parts})

        if PENDING_IMAGE_PARTS:
            img_parts = list(PENDING_IMAGE_PARTS)
            PENDING_IMAGE_PARTS.clear()
            img_parts.append({"text": "นี่คือภาพหน้าจอปัจจุบันของเครื่องผู้ใช้ จงวิเคราะห์และตอบคำถามหรือดำเนินการต่อ"})
            history.append({"role": "user", "parts": img_parts})

    return f"ถึงขีดจำกัด MAX_TOOL_ROUNDS={max_rounds} แล้ว (ตั้งค่าเป็น 0 เพื่อไม่จำกัด)"


def run_ollama_turn(
    cfg: dict[str, Any],
    history: list[dict[str, Any]],
    user_text: str,
    system_prompt: str = SYSTEM_PROMPT,
    schemas: list[dict[str, Any]] | None = None,
    label: str = "Main",
) -> str:
    enforced_sys = _compose_enforced_system_prompt(system_prompt)
    if not history:
        history.append({"role": "system", "content": enforced_sys})
    elif history[0].get("role") == "system":
        history[0]["content"] = enforced_sys
    trim_history(history, PROFILE["history_turns"])
    history.append({"role": "user", "content": user_text})

    ollama_url = cfg.get("ollama_url") or "http://localhost:11434/api/chat"
    ollama_model = cfg.get("ollama_model") or PROFILE["recommended_ollama_model"]
    active_schemas = schemas if schemas is not None else get_main_schemas()
    ollama_tools = [{"type": "function", "function": schema} for schema in active_schemas]

    max_rounds = int(os.environ.get("MAX_TOOL_ROUNDS", str(cfg.get("max_tool_rounds", 0))) or 0)
    _round = 0
    while max_rounds <= 0 or _round < max_rounds:
        _round += 1
        if _round > 1 and ACTIVE_SPINNER:
            ACTIVE_SPINNER.update(f"Long task step {_round}...")
        payload = {
            "model": ollama_model,
            "messages": history,
            "tools": ollama_tools,
            "stream": False,
            "options": {"temperature": 0.2, "num_ctx": PROFILE["ollama_num_ctx"], "num_thread": PROFILE["worker_threads"]},
        }
        resp = http_post_json(ollama_url, payload, timeout=120)
        msg = resp.get("message", {})
        history.append(msg)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return (msg.get("content") or "").strip() or "(ไม่มีข้อความตอบกลับ)"

        for tc in tool_calls:
            fn = tc.get("function", {})
            raw_args = fn.get("arguments", {})
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except json.JSONDecodeError:
                    raw_args = {}
            result = execute_tool(fn.get("name", ""), raw_args or {}, label=label)
            history.append({"role": "tool", "content": json.dumps(result, ensure_ascii=False)})

    return f"ถึงขีดจำกัด MAX_TOOL_ROUNDS={max_rounds} แล้ว (ตั้งค่าเป็น 0 เพื่อไม่จำกัด)"


# ==============================================================================
# CLAUDE-CODE-STYLE CLI UI & SLASH COMMANDS
# ==============================================================================
def draw_banner(cfg: dict[str, Any], loaded_turns: int = 0) -> None:
    total_gb, avail_gb, used_pct = get_ram_gb()
    backend = cfg.get("backend", "gemini")
    model = cfg.get("gemini_model", DEFAULT_GEMINI_MODEL) if backend == "gemini" else cfg.get("ollama_model", PROFILE["recommended_ollama_model"])
    mode_txt = f"{C.MAGENTA}AUTO{C.RESET}" if STATE["safety_mode"] == "auto" else f"{C.GREEN}SAFE{C.RESET}"
    proj_txt = str(STATE["project_dir"]) if STATE["project_dir"] else f"{C.GRAY}(none — ask to create){C.RESET}"
    mcp_cnt = len(MCP_MANAGER.schemas)
    voice_txt = f"{C.GREEN}ON{C.RESET}" if STATE["voice_enabled"] else f"{C.GRAY}OFF{C.RESET}"

    print()
    print(f"  {C.CORAL}╭─ ✻ LocalAI Code CLI Pro{C.RESET} {C.GRAY}· {PROFILE['profile_name']} · theme:{STATE['theme']}{C.RESET}")
    print(f"  {C.CORAL}│{C.RESET}  {C.GRAY}Model:{C.RESET} {C.YELLOW}{model}{C.RESET}  {C.GRAY}Mode:{C.RESET} {mode_txt}  {C.GRAY}Voice:{C.RESET} {voice_txt}  {C.GRAY}RAM:{C.RESET} {avail_gb}/{total_gb} GB free ({used_pct}%)")
    print(f"  {C.CORAL}│{C.RESET}  {C.GRAY}Memory:{C.RESET} {C.CYAN}{CHATS_DIR}{C.RESET}" + (f" {C.GRAY}({loaded_turns} msgs){C.RESET}" if loaded_turns else ""))
    print(f"  {C.CORAL}│{C.RESET}  {C.GRAY}Project:{C.RESET} {proj_txt}  {C.GRAY}MCP Tools:{C.RESET} {C.GREEN}{mcp_cnt}{C.RESET}")
    print(f"  {C.CORAL}╰─{C.RESET} {C.GRAY}/help  /copy [n]  /undo  /theme  /voice  /chats  /open  /rename  /skills  /web  /mode  /help  /exit{C.RESET}\n")


def print_help() -> None:
    print(f"\n{C.CORAL}คำสั่งหลัก (ที่เหลือสั่ง AI เป็นภาษาไทยได้เลย AI จะเลือก Tool & Skill เองอัตโนมัติ):{C.RESET}")
    print(f"  {C.BOLD}/new{C.RESET}             เริ่มแชทใหม่")
    print(f"  {C.BOLD}/chats{C.RESET}           ดูรายการแชททั้งหมดพร้อมชื่อแชท")
    print(f"  {C.BOLD}/open <เลข|ชื่อ>{C.RESET} เปิดกลับเข้าไปคุยในแชทที่ต้องการ")
    print(f"  {C.BOLD}/rename <ชื่อ>{C.RESET}   เปลี่ยนชื่อแชทปัจจุบัน")
    print(f"  {C.BOLD}/skills{C.RESET}          ดู/จัดการทักษะของ AI (Skills)")
    print(f"  {C.BOLD}/web [public]{C.RESET}    เปิดเว็บ Local AI Studio (LAN หรือเข้าจากที่ไหนก็ได้)")
    print(f"  {C.BOLD}/mode{C.RESET}            สลับโหมด SAFE <-> AUTO")
    print(f"  {C.BOLD}/config{C.RESET}          ตั้งค่า API Key / โมเดล")
    print(f"  {C.BOLD}/exit{C.RESET}            ออกจากโปรแกรม\n")


def handle_mcp_command(raw_cmd: str) -> None:
    parts = raw_cmd.split()
    sub = parts[1].lower() if len(parts) > 1 else "list"
    if sub == "list":
        data = MCP_MANAGER.load_config().get("mcpServers", {})
        print(f"\n{C.CORAL}MCP Servers ({MCP_CONFIG_FILE}):{C.RESET}")
        if not data:
            print(f"  {C.GRAY}(ยังไม่มี MCP Server — พิมพ์ '/mcp add roblox' เพื่อเพิ่ม Roblox Studio MCP){C.RESET}")
        for k, v in data.items():
            conn = f"{C.GREEN}connected{C.RESET}" if k in MCP_MANAGER.clients else f"{C.GRAY}offline{C.RESET}"
            print(f"  • {C.BOLD}{k}{C.RESET} [{conn}] -> {v.get('command')} {' '.join(v.get('args', []))}")
        print(f"  {C.GRAY}Presets: {', '.join(MCP_PRESETS.keys())} (ใช้ '/mcp add <ชื่อ>' แล้ว '/mcp connect'){C.RESET}\n")
    elif sub == "add" and len(parts) >= 3:
        target = parts[2].lower()
        if target in MCP_PRESETS:
            p = MCP_PRESETS[target]
            MCP_MANAGER.add_server(target, p["command"], p["args"])
            print(f"  {C.GREEN}✓ เพิ่ม MCP preset '{target}' แล้ว ({p['description']}){C.RESET}")
            print(f"  {C.GRAY}พิมพ์ '/mcp connect' เพื่อเชื่อมต่อ (ต้องมี Node.js/npx ในเครื่อง){C.RESET}\n")
        elif len(parts) >= 4:
            MCP_MANAGER.add_server(target, parts[3], parts[4:])
            print(f"  {C.GREEN}✓ เพิ่ม MCP '{target}' แล้ว พิมพ์ '/mcp connect' เพื่อเชื่อมต่อ{C.RESET}\n")
        else:
            print(f"  {C.YELLOW}ใช้: /mcp add <roblox|filesystem|playwright> หรือ /mcp add <name> <cmd> [args...]{C.RESET}\n")
    elif sub == "connect":
        print(f"  {C.GRAY}กำลังเชื่อมต่อ MCP Servers...{C.RESET}")
        logs = MCP_MANAGER.connect_all()
        for lg in logs:
            print(f"  {lg}")
        if not logs:
            print(f"  {C.YELLOW}ยังไม่มี MCP Server ที่ตั้งค่าไว้{C.RESET}")
        print()


def print_clones_summary() -> None:
    if CLONE_MANAGER is None:
        return
    data = CLONE_MANAGER.list_all()
    if not data["clones"]:
        print(f"\n  {C.GRAY}ยังไม่มี AI โคลนที่กำลังทำงาน{C.RESET}\n")
        return
    print(f"\n{C.CORAL}AI Clones ({data['total']} · max {data['max_parallel']} parallel):{C.RESET}")
    for c in data["clones"]:
        st_color = C.GREEN if c["status"] == "done" else (C.YELLOW if c["status"] == "running" else C.RED)
        print(f"  ● [{c['id']}] {C.BOLD}{c['name']}{C.RESET} ({c['role']}) — {st_color}{c['status']}{C.RESET}")
        if c["result"]:
            print(f"    {C.GRAY}└ {str(c['result']).replace(chr(10), ' ')[:180]}{C.RESET}")
    print()


def main() -> None:
    global CLONE_MANAGER, ACTIVE_SPINNER

    cfg = load_config()
    if not cfg.get("backend"):
        cfg = interactive_setup(cfg)

    STATE["safety_mode"] = cfg.get("safety_mode", "safe")
    STATE["theme"] = cfg.get("theme", "claude")
    STATE["voice_enabled"] = bool(cfg.get("voice_enabled", False))
    STATE["notify_enabled"] = bool(cfg.get("notify_enabled", True))
    C.apply_theme(STATE["theme"])

    chat_id, history = load_latest_chat()
    STATE["chat_id"] = chat_id

    if MCP_MANAGER.load_config().get("mcpServers"):
        MCP_MANAGER.connect_all()

    CLONE_MANAGER = CloneManager(cfg)
    OVERNIGHT_MANAGER.set_config(cfg)
    OVERNIGHT_MANAGER.resume_pending()
    draw_banner(cfg, loaded_turns=len(history))

    try:
        while True:
            try:
                with IO_LOCK:
                    cols = shutil.get_terminal_size((80, 24)).columns
                    box_w = max(54, min(cols - 2, 88))
                    mode_raw = "AUTO" if STATE["safety_mode"] == "auto" else "SAFE"
                    mode_tag = f"{C.MAGENTA}{mode_raw}{C.RESET}" if mode_raw == "AUTO" else f"{C.GREEN}{mode_raw}{C.RESET}"
                    proj_label = STATE["project_dir"].name if STATE["project_dir"] else "no-project"
                    header_plain = f" {mode_raw} · {proj_label} "
                    fill_w = max(4, box_w - 3 - len(header_plain))
                    top_line = f"{C.CORAL}╭─{C.RESET} {mode_tag} {C.GRAY}·{C.RESET} {C.CYAN}{proj_label}{C.RESET} {C.CORAL}{'─' * fill_w}╮{C.RESET}"
                    bot_line = f"{C.CORAL}╰{'─' * (box_w - 2)}╯{C.RESET}"
                    print(top_line)
                    sys.stdout.write(f"\n{bot_line}\033[1A\r")
                    sys.stdout.flush()
                    user_input = input(f"{C.CORAL}│ ❯{C.RESET} ").strip()
                    sys.stdout.write(f"\r\033[K{bot_line}\n")
                    sys.stdout.flush()
            except (EOFError, KeyboardInterrupt):
                print("\nBye!")
                break

            if not user_input:
                continue

            cmd = user_input.lower()
            if cmd in {"/exit", "exit", "quit", "/quit"}:
                print("Bye!")
                break
            if cmd in {"/help", "help"}:
                print_help()
                continue
            if cmd in {"/notify", "notify"}:
                STATE["notify_enabled"] = not STATE.get("notify_enabled", True)
                cfg["notify_enabled"] = STATE["notify_enabled"]
                save_config(cfg)
                print(f"  {C.GREEN}Desktop notification: {'ON' if STATE['notify_enabled'] else 'OFF'}{C.RESET}\n")
                if STATE["notify_enabled"]:
                    send_windows_notification("LocalAI Code CLI", "เปิดระบบแจ้งเตือนเมื่อ AI ทำเสร็จแล้ว")
                continue
            if cmd in {"/voice", "voice"}:
                STATE["voice_enabled"] = not STATE["voice_enabled"]
                cfg["voice_enabled"] = STATE["voice_enabled"]
                save_config(cfg)
                print(f"  {C.GREEN}Voice alert: {'ON' if STATE['voice_enabled'] else 'OFF'}{C.RESET}\n")
                continue
            if cmd == "/theme" or cmd.startswith("/theme "):
                parts = cmd.split()
                if len(parts) > 1 and parts[1] in THEMES:
                    STATE["theme"] = parts[1]
                    cfg["theme"] = parts[1]
                    save_config(cfg)
                    C.apply_theme(parts[1])
                    draw_banner(cfg)
                else:
                    print(f"  {C.YELLOW}ธีมที่มี: {', '.join(THEMES.keys())} (เช่น /theme cyber){C.RESET}\n")
                continue
            if cmd in {"/undo", "undo"}:
                if not UNDO_STACK:
                    print(f"  {C.YELLOW}ยังไม่มีไฟล์ที่สามารถย้อนกลับได้{C.RESET}\n")
                    continue
                orig, bak = UNDO_STACK.pop()
                shutil.copy2(bak, orig)
                print(f"  {C.GREEN}✔ กู้คืนไฟล์ '{orig}' เรียบร้อย{C.RESET}\n")
                continue
            if cmd == "/mcp" or cmd.startswith("/mcp "):
                handle_mcp_command(user_input)
                continue
            if cmd == "/restart":
                print(f"\n{C.CORAL}Restarting LocalAI Code CLI...{C.RESET}")
                MCP_MANAGER.close_all()
                WEB_MANAGER.stop()
                os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])
            if cmd == "/health":
                st = get_system_status()
                st["web_server"] = WEB_MANAGER.status()
                st["overnight_tasks"] = OVERNIGHT_MANAGER.list_all()["count"]
                print(f"\n{C.CORAL}System Health:{C.RESET} {json.dumps(st, ensure_ascii=False, indent=2)}\n")
                continue
            if cmd == "/web" or cmd.startswith("/web "):
                parts = user_input.split()
                sub = parts[1].lower() if len(parts) > 1 else "start"
                if sub == "public":
                    res = manage_web_server("start", public=True, open_browser=True)
                elif sub == "pass" and len(parts) >= 3:
                    res = manage_web_server("set_password", password=parts[2])
                elif sub == "logout":
                    res = manage_web_server("logout_all")
                elif sub in ("start", "stop", "status"):
                    res = manage_web_server(sub, open_browser=(sub == "start"))
                else:
                    res = {"usage": "/web [start|public|stop|status|pass <pw>|logout]"}
                print(f"\n{C.CORAL}Web Server:{C.RESET} {json.dumps(res, ensure_ascii=False, indent=2)}\n")
                continue
            if cmd == "/skills":
                items = SKILL_MANAGER.list_skills()
                print(f"\n{C.CORAL}AI Skills ({len(items)}):{C.RESET}")
                for s in items:
                    print(f"  ✦ {C.BOLD}{s['name']}{C.RESET} — {s['description']}")
                print(f"  {C.GRAY}(สั่ง AI สร้าง/แก้ไข Skill ใหม่ได้เลย เช่น 'สร้าง skill สำหรับ...') {C.RESET}\n")
                continue
            if cmd == "/rename" or cmd.startswith("/rename "):
                new_t = user_input[len("/rename"):].strip()
                if not new_t:
                    new_t = input("  ตั้งชื่อแชทใหม่: ").strip()
                if new_t:
                    rename_current_chat(STATE["chat_id"], new_t)
                    print(f"  {C.GREEN}✓ เปลี่ยนชื่อแชทเป็น '{new_t}' แล้ว{C.RESET}\n")
                continue
            if cmd == "/open" or cmd.startswith("/open "):
                q = user_input[len("/open"):].strip()
                files = sorted(CHATS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
                target_p = None
                if q.isdigit() and 1 <= int(q) <= len(files):
                    target_p = files[int(q) - 1]
                elif q:
                    for fp in files:
                        if q.lower() in get_chat_title(fp).lower() or q.lower() in fp.stem.lower():
                            target_p = fp
                            break
                if target_p and target_p.exists():
                    raw = json.loads(target_p.read_text(encoding="utf-8"))
                    history = raw if isinstance(raw, list) else raw.get("messages", [])
                    STATE["chat_id"] = target_p.stem
                    print(f"  {C.GREEN}✓ เปิดแชท '{get_chat_title(target_p)}' ({len(history)} msgs){C.RESET}\n")
                else:
                    print(f"  {C.YELLOW}ไม่พบแชท '{q}' (พิมพ์ /chats เพื่อดูรายการ){C.RESET}\n")
                continue
            if cmd == "/tools":
                data = CUSTOM_TOOL_MANAGER.list_all()
                print(f"\n{C.CORAL}Custom Learned Tools ({data['count']}):{C.RESET}")
                for t in data["tools"]:
                    print(f"  • {C.BOLD}{t['name']}{C.RESET} [{t['language']}] — {t['description']}")
                print()
                continue
            if cmd == "/services":
                data = SERVICE_MANAGER.manage("list")
                print(f"\n{C.CORAL}Always-On Services ({data['count']}):{C.RESET}")
                for s in data["services"]:
                    print(f"  • {C.BOLD}{s['name']}{C.RESET} [{s['language']}] — {s['status']} (restarts: {s['restarts']})")
                print()
                continue
            if cmd == "/tasks" or cmd.startswith("/tasks "):
                data = OVERNIGHT_MANAGER.list_all()
                print(f"\n{C.CORAL}Overnight AI Tasks ({data['count']}):{C.RESET}")
                for t in data["tasks"]:
                    print(f"  ● [{t['id']}] {C.BOLD}{t['title']}{C.RESET} — {t['status']} ({t['steps_done']}/{t['max_steps']})")
                print()
                continue
            if cmd.startswith("/sandbox "):
                rest = user_input[len("/sandbox "):].strip()
                sp = rest.split(None, 1)
                if len(sp) == 2:
                    res = run_in_sandbox(sp[0], sp[1])
                    print(f"\n{C.CORAL}Sandbox:{C.RESET} {json.dumps(res, ensure_ascii=False, indent=2)}\n")
                else:
                    print(f"  {C.YELLOW}ใช้: /sandbox python print(123){C.RESET}\n")
                continue
            if cmd in {"/bg", "bg"}:
                data = BG_MANAGER.list_all()
                print(f"\n{C.CORAL}Background Tasks ({data['count']}):{C.RESET}")
                for t in data["tasks"]:
                    print(f"  • [{t['id']}] {t['name']} — {t['status']} (started {t['started_at']})")
                    for lg in t["last_logs"]:
                        print(f"    {C.GRAY}│ {lg}{C.RESET}")
                print()
                continue
            if cmd == "/copy" or cmd.startswith("/copy "):
                if not LAST_CODE_BLOCKS:
                    print(f"  {C.YELLOW}ยังไม่มีกล่องโค้ดในคำตอบล่าสุด{C.RESET}\n")
                    continue
                arg = cmd[5:].strip()
                idx = int(arg) - 1 if arg.isdigit() else len(LAST_CODE_BLOCKS) - 1
                if idx < 0 or idx >= len(LAST_CODE_BLOCKS):
                    print(f"  {C.RED}ไม่พบกล่องโค้ดหมายเลข {arg}{C.RESET}\n")
                    continue
                if copy_to_clipboard(LAST_CODE_BLOCKS[idx]):
                    print(f"  {C.GREEN}✔ คัดลอกโค้ดกล่องที่ #{idx + 1} ลง Clipboard เรียบร้อย{C.RESET}\n")
                else:
                    print(f"  {C.RED}ไม่สามารถเข้าถึง Clipboard ได้{C.RESET}\n")
                continue
            if cmd in {"/clones", "clones"}:
                print_clones_summary()
                continue
            if cmd in {"/chats", "chats"}:
                files = sorted(CHATS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:15]
                print(f"\n{C.CORAL}แชทที่บันทึกไว้ (พิมพ์ /open <เลขหรือชื่อ> เพื่อเข้า):{C.RESET}")
                for idx_i, fp in enumerate(files, 1):
                    t_str = get_chat_title(fp)
                    mark = f" {C.GREEN}◀ ปัจจุบัน{C.RESET}" if fp.stem == STATE["chat_id"] else ""
                    print(f"  {C.BOLD}{idx_i}.{C.RESET} {t_str}{mark}")
                print()
                continue
            if cmd in {"/new", "new"}:
                STATE["chat_id"] = datetime.now().strftime("chat_%Y%m%d_%H%M%S")
                history = []
                print(f"  {C.GREEN}เริ่มแชทใหม่: {STATE['chat_id']}{C.RESET}\n")
                continue
            if cmd in {"/clear", "clear"}:
                history.clear()
                save_chat_history(STATE["chat_id"], history)
                print(f"  {C.GREEN}ล้างประวัติแชทเรียบร้อย{C.RESET}\n")
                continue
            if cmd in {"/mode", "mode"}:
                STATE["safety_mode"] = "auto" if STATE["safety_mode"] == "safe" else "safe"
                cfg["safety_mode"] = STATE["safety_mode"]
                save_config(cfg)
                draw_banner(cfg)
                continue
            if cmd.startswith("/project ") or cmd.startswith("project "):
                target = user_input.split(" ", 1)[1].strip()
                res = set_project(target)
                if "project_dir" in res:
                    print(f"  {C.GREEN}Active project:{C.RESET} {res['project_dir']}\n")
                continue
            if cmd.startswith("/model "):
                new_model = user_input.split(" ", 1)[1].strip()
                if cfg.get("backend", "gemini") == "gemini":
                    cfg["gemini_model"] = new_model
                else:
                    cfg["ollama_model"] = new_model
                save_config(cfg)
                CLONE_MANAGER = CloneManager(cfg)
                print(f"  {C.GREEN}เปลี่ยนโมเดลเป็น:{C.RESET} {new_model}\n")
                continue
            if cmd in {"/config", "config"}:
                cfg = interactive_setup(cfg)
                CLONE_MANAGER = CloneManager(cfg)
                draw_banner(cfg, loaded_turns=len(history))
                continue

            t0 = time.perf_counter()
            ACTIVE_SPINNER = Spinner("Thinking...")
            ACTIVE_SPINNER.start()
            try:
                backend = cfg.get("backend", "gemini")
                if backend == "gemini":
                    reply = run_gemini_turn(cfg, history, user_input)
                else:
                    reply = run_ollama_turn(cfg, history, user_input)
                ACTIVE_SPINNER.stop()
                ACTIVE_SPINNER = None
                save_chat_history(STATE["chat_id"], history)
                elapsed = time.perf_counter() - t0
                with IO_LOCK:
                    render_rich_output(reply, elapsed_sec=elapsed)
                if STATE.get("notify_enabled", True) and elapsed >= 3.0:
                    send_windows_notification("LocalAI ตอบเสร็จแล้ว", reply[:140])
                speak_alert(reply)
            except Exception as exc:
                if ACTIVE_SPINNER:
                    ACTIVE_SPINNER.stop()
                    ACTIVE_SPINNER = None
                with IO_LOCK:
                    print(f"\n{C.RED}✖ Error:{C.RESET} {exc}\n")
    finally:
        MCP_MANAGER.close_all()


# (PC main() disabled in Cloud edition)


# ==============================================================================
# CLOUD 24/7 ENTRYPOINT (Render / Railway / Fly.io) — v19 Clone Policy Edition
# ==============================================================================
def _cloud_self_ping_loop(url: str) -> None:
    while True:
        time.sleep(240)
        try:
            urllib.request.urlopen(url.rstrip("/") + "/ping", timeout=10).read()
        except Exception:
            pass


def run_cloud_server() -> None:
    os.environ["LOCALAI_CLOUD"] = "1"
    cfg = load_config()
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        cfg["gemini_api_key"] = env_key
        cfg["backend"] = "gemini"
    env_model = os.environ.get("GEMINI_MODEL", "").strip()
    if env_model:
        cfg["gemini_model"] = env_model
    env_mode = os.environ.get("SAFETY_MODE", "").strip().lower()
    if env_mode in ("safe", "auto"):
        cfg["safety_mode"] = env_mode
        STATE["safety_mode"] = env_mode
    env_speed = os.environ.get("SPEED_MODE", "turbo").strip().lower()
    if env_speed in ("normal", "turbo", "hyper"):
        cfg["speed_mode"] = env_speed
        STATE["speed_mode"] = env_speed
    env_rounds = os.environ.get("MAX_TOOL_ROUNDS", "0").strip()
    if env_rounds.isdigit():
        cfg["max_tool_rounds"] = int(env_rounds)
    env_pw = os.environ.get("WEB_PASSWORD", "").strip()
    port = int(os.environ.get("PORT", "8080") or "8080")
    save_config(cfg)
    WEB_MANAGER.ensure_auth_configured(cfg, password=env_pw)
    self_url = os.environ.get("CLOUD_SELF_PING_URL", "").strip()
    if self_url:
        threading.Thread(target=_cloud_self_ping_loop, args=(self_url,), daemon=True).start()
    server = _make_http_server(port, WEB_MANAGER)
    print(f"[LocalAI Cloud v{BOT_VERSION}] Clones=normal:UNLIMITED/agent:10 | Speed={STATE.get('speed_mode')} | RSA={CHAT_CRYPTO.fingerprint} | Port={port}", flush=True)
    server.serve_forever()


if __name__ == "__main__" and os.environ.get("LOCALAI_CLOUD", "1") == "1":
    run_cloud_server()