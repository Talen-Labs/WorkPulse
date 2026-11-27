"""Windows foreground window, UIA text, and local WinRT OCR sensor emitting JSONL."""
import ctypes
from ctypes import wintypes
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

from ..common.config import TZ, get_agent_home, is_within_work_hours, load_policy, stamp

IS_WINDOWS = platform.system() == "Windows"


def emit(kind: str, payload: dict | None = None) -> None:
    row = dict(payload or {})
    row["type"] = kind
    row["captured_at"] = stamp()
    sys.stdout.write(json.dumps(row, ensure_ascii=False) + "\n")
    sys.stdout.flush()


if IS_WINDOWS:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    def get_idle_seconds() -> float:
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        millis = kernel32.GetTickCount() - lii.dwTime
        return max(0.0, millis / 1000.0)

    def is_screen_locked() -> bool:
        desk = user32.OpenInputDesktop(0, False, 0x0100)
        if desk == 0:
            return True
        user32.CloseDesktop(desk)
        return False

    def get_foreground_info() -> tuple[int, str, str]:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return 0, "", ""
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc_name = ""
        hproc = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if hproc:
            try:
                pbuf = ctypes.create_unicode_buffer(512)
                psize = wintypes.DWORD(512)
                if kernel32.QueryFullProcessImageNameW(hproc, 0, pbuf, ctypes.byref(psize)):
                    proc_name = Path(pbuf.value).name
            finally:
                kernel32.CloseHandle(hproc)
        return int(pid.value), proc_name, title

    def ps_read_uia_text(hwnd_pid: int) -> tuple[str, bool]:
        """Use built-in Windows UIAutomation via PowerShell; skip password inputs."""
        script = r"""
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$focused = [System.Windows.Automation.AutomationElement]::FocusedElement
if ($focused -ne $null -and $focused.Current.IsPassword) {
  Write-Output '{"secure":true,"text":""}'; exit 0
}
$root = [System.Windows.Automation.AutomationElement]::FromHandle((Get-Process -Id PID_PLACEHOLDER -ErrorAction SilentlyContinue | Select-Object -First 1).MainWindowHandle)
if ($root -eq $null) { Write-Output '{"secure":false,"text":""}'; exit 0 }
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Text)
$items = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)
$list = New-Object System.Collections.Generic.List[string]
for ($i=0; $i -lt [Math]::Min(60, $items.Count); $i++) {
  $cur = $items.Item($i).Current
  if (-not $cur.IsPassword -and $cur.Name) { $list.Add($cur.Name) }
}
@{ secure=$false; text=($list -join "`n") } | ConvertTo-Json -Compress
""".replace("PID_PLACEHOLDER", str(hwnd_pid))
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                text=True,
                timeout=4,
            )
            if res.returncode == 0 and res.stdout.strip():
                data = json.loads(res.stdout.strip().splitlines()[-1])
                return str(data.get("text") or "")[:6000], bool(data.get("secure", False))
        except Exception:
            pass
        return "", False

    def ps_capture_and_ocr(dest_jpg: Path) -> tuple[bool, str, int, str]:
        """Capture active window & run local free Windows 10/11 WinRT OCR."""
        dest_jpg.parent.mkdir(parents=True, exist_ok=True)
        escaped = str(dest_jpg).replace("'", "''")
        script = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
$g.Dispose()
$bmp.Save('{escaped}', [System.Drawing.Imaging.ImageFormat]::Jpeg)
$bmp.Dispose()
try {{
  $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
  $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
  $null = [Windows.Storage.StorageFile, Windows.Foundation, ContentType=WindowsRuntime]
  $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{ $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }} | Select-Object -First 1)
  $file = $asTask.MakeGenericMethod([Windows.Storage.StorageFile]).Invoke($null, @([Windows.Storage.StorageFile]::GetFileFromPathAsync('{escaped}'))).Result
  $stream = $asTask.MakeGenericMethod([Windows.Storage.Streams.IRandomAccessStream]).Invoke($null, @($file.OpenAsync([Windows.Storage.FileAccessMode]::Read))).Result
  $decoder = $asTask.MakeGenericMethod([Windows.Graphics.Imaging.BitmapDecoder]).Invoke($null, @([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream))).Result
  $sbmp = $asTask.MakeGenericMethod([Windows.Graphics.Imaging.SoftwareBitmap]).Invoke($null, @($decoder.GetSoftwareBitmapAsync())).Result
  $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
  if ($engine -eq $null) {{ $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language('zh-Hans'))) }}
  $ocr = $asTask.MakeGenericMethod([Windows.Media.Ocr.OcrResult]).Invoke($null, @($engine.RecognizeAsync($sbmp))).Result
  Write-Output (@{{ ok=$true; text=$ocr.Text }} | ConvertTo-Json -Compress)
}} catch {{
  Write-Output (@{{ ok=$false; text=''; err=$_.Exception.Message }} | ConvertTo-Json -Compress)
}}
"""
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True,
                text=True,
                timeout=12,
            )
            size = dest_jpg.stat().st_size if dest_jpg.exists() else 0
            if res.returncode == 0 and res.stdout.strip():
                info = json.loads(res.stdout.strip().splitlines()[-1])
                return bool(info.get("ok")), str(info.get("text") or ""), size, str(info.get("err") or "")
            return False, "", size, res.stderr.strip()[:200]
        except Exception as exc:
            return False, "", 0, str(exc)[:200]


def run_windows_sensor() -> None:
    if not IS_WINDOWS:
        raise RuntimeError("win_sensor.py can only run on Windows")
    home = get_agent_home()
    last_hb = 0.0
    last_text_read = 0.0
    last_capture = 0.0
    prev_key = ""
    prev_text_hash = ""
    was_locked = False

    while True:
        pol = load_policy(home)
        paused = (home / "PAUSED").exists()
        in_hours = is_within_work_hours(pol)
        locked = is_screen_locked()
        if locked != was_locked:
            emit("locked" if locked else "unlocked")
            was_locked = locked

        now_mono = time.monotonic()
        if now_mono - last_hb >= 20:
            emit(
                "sensor_health",
                {
                    "accessibility": True,
                    "screen_recording": bool(pol.get("screenshot_ocr_enabled", True)),
                    "paused": paused,
                    "suspended": locked,
                    "outside_work_hours": not in_hours,
                },
            )
            last_hb = now_mono

        if not paused and not locked and in_hours:
            pid, proc_name, title = get_foreground_info()
            excluded = set(pol.get("exclude_apps", []))
            if proc_name and proc_name in excluded:
                if prev_key != "excluded":
                    emit("excluded_app", {"app": "隐私应用（已自动跳过）"})
                    prev_key = "excluded"
            elif pid:
                key = f"{pid}:{title}"
                switched = not prev_key.startswith(f"{pid}:")
                if key != prev_key:
                    emit("activity", {"app": proc_name, "pid": pid, "window_title": title})
                    prev_key = key

                secure = False
                if switched or (now_mono - last_text_read >= 15):
                    text, secure = ps_read_uia_text(pid)
                    last_text_read = now_mono
                    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
                    if text.strip() and not secure and h != prev_text_hash:
                        emit("visible_text", {"app": proc_name, "window_title": title, "text": text, "method": "windows_uia"})
                        prev_text_hash = h

                idle = get_idle_seconds()
                interval = float(pol.get("screenshot_interval_seconds", 45))
                if pol.get("screenshot_ocr_enabled", True) and not secure and idle < 180 and (now_mono - last_capture >= interval):
                    last_capture = now_mono
                    day = dt.datetime.now(TZ).strftime("%Y-%m-%d")
                    dest = home / "local_screenshots" / day / f"{int(time.time() * 1000)}.jpg"
                    ok, ocr_text, size_bytes, err = ps_capture_and_ocr(dest)
                    payload = {
                        "app": proc_name,
                        "window_title": title,
                        "screenshot": str(dest),
                        "bytes": size_bytes,
                        "method": "windows_winrt_ocr",
                        "text": ocr_text,
                    }
                    if not ok and err:
                        payload["ocr_error"] = err
                    emit("screen", payload)

        time.sleep(3)


if __name__ == "__main__":
    run_windows_sensor()
