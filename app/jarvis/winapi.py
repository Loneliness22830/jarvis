"""Керування Windows напряму через системні функції, без сторонніх бібліотек."""
import ctypes, os, subprocess, sys, threading, time
from ctypes import wintypes as w

WINDOWS = sys.platform == "win32"


class NotSupported(RuntimeError):
    pass


VK = {"ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "enter": 0x0D, "esc": 0x1B, "escape": 0x1B,
      "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
      "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "printscreen": 0x2C,
      "pause": 0x13, "capslock": 0x14, "scrolllock": 0x91, "numlock": 0x90, "menu": 0x5D,
      "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF, "media_next": 0xB0, "media_prev": 0xB1,
      "media_stop": 0xB2, "media_play_pause": 0xB3,
      "plus": 0xBB, "=": 0xBB, "minus": 0xBD, "-": 0xBD, "comma": 0xBC, ",": 0xBC, "period": 0xBE, ".": 0xBE,
      ";": 0xBA, "/": 0xBF, "`": 0xC0, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE,
      **{f"f{i}": 0x6F + i for i in range(1, 25)}, **{f"num{i}": 0x60 + i for i in range(10)},
      **{chr(c).lower(): c for c in range(0x41, 0x5B)}, **{str(i): 0x30 + i for i in range(10)}}
EXTENDED = {0x5B, 0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x5D, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB2, 0xB3}
MODS = {"alt": 1, "ctrl": 2, "control": 2, "shift": 4, "win": 8}


def parse_keys(combo):
    names = [k.strip().lower() for k in combo.replace("++", "+plus").split("+") if k.strip()]
    if not names:
        raise ValueError("Не вказано клавіші")
    bad = [n for n in names if n not in VK]
    if bad:
        raise ValueError(f"Невідома клавіша: {bad[0]}")
    return names


if WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    ULONG_PTR = ctypes.c_size_t

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", w.DWORD), ("u", _U)]

    user32.SendInput.argtypes = (w.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    user32.SendInput.restype = w.UINT
    WNDENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user32.EnumWindows.argtypes = (WNDENUM, w.LPARAM)
    user32.GetWindowTextW.argtypes = (w.HWND, w.LPWSTR, ctypes.c_int)
    user32.GetWindowThreadProcessId.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))
    user32.PostMessageW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    user32.SendMessageTimeoutW.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.POINTER(ULONG_PTR))
    user32.RegisterHotKey.argtypes = (w.HWND, ctypes.c_int, w.UINT, w.UINT)
    user32.GetWindow.argtypes = (w.HWND, w.UINT); user32.GetWindow.restype = w.HWND
    for _f in ("IsWindowVisible", "IsIconic", "SetForegroundWindow"):
        getattr(user32, _f).argtypes = (w.HWND,)
    user32.ShowWindow.argtypes = (w.HWND, ctypes.c_int)
    kernel32.OpenProcess.restype = w.HANDLE
    kernel32.OpenProcess.argtypes = (w.DWORD, w.BOOL, w.DWORD)
    kernel32.CloseHandle.argtypes = (w.HANDLE,)
    kernel32.QueryFullProcessImageNameW.argtypes = (w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
    shell32.ShellExecuteW.argtypes = (w.HWND, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_int)
    shell32.ShellExecuteW.restype = ctypes.c_ssize_t


def _need():
    if not WINDOWS:
        raise NotSupported("Це працює лише у Windows")


def _send(events):
    arr = (INPUT * len(events))(*[INPUT(1, _U(ki=KEYBDINPUT(vk, scan, flags, 0, 0))) for vk, scan, flags in events])
    if user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) != len(events):
        raise RuntimeError("Windows не дозволила натиснути клавіші (можливо, активне вікно запущене від адміністратора)")


def press(combo, times=1):
    names = parse_keys(combo)
    _need()
    codes = [VK[n] for n in names]
    ev = [(c, 0, 1 if c in EXTENDED else 0) for c in codes] + [(c, 0, (1 if c in EXTENDED else 0) | 2) for c in reversed(codes)]
    for i in range(times):
        _send(ev)
        if times > 1:
            time.sleep(.004)


def type_text(text):
    _need()
    for ch in text:
        if ch == "\n":
            press("enter")
            continue
        raw = ch.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            u = raw[i] | raw[i + 1] << 8
            _send([(0, u, 4), (0, u, 4 | 2)])
        time.sleep(.003)


def shell_open(target, args="", elevated=False):
    """Те саме, що подвійне клацання у Провіднику."""
    _need()
    r = shell32.ShellExecuteW(None, "runas" if elevated else "open", target, args or None, None, 1)
    if r <= 32:
        raise RuntimeError(f"Не вдалося відкрити: {target}")


def hidden(cmd, timeout=20):
    """Запускає службову команду без чорного вікна."""
    _need()
    return subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=0x08000000, stdin=subprocess.DEVNULL)


def powershell(script, timeout=30):
    r = hidden(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script], timeout)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace").strip()[:300] or "PowerShell повернув помилку")
    return r.stdout.decode("utf-8", "replace").lstrip("\ufeff")


# ---------- гучність ----------

class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, s):
        import uuid
        super().__init__()
        ctypes.memmove(ctypes.byref(self), uuid.UUID(s).bytes_le, 16)


def _vcall(ptr, index, *args, types=()):
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(vtbl[index])
    hr = fn(ptr, *args)
    if hr < 0:
        raise OSError(f"COM 0x{hr & 0xffffffff:08x}")


class _Endpoint:
    """IAudioEndpointVolume поточного пристрою відтворення."""
    def __enter__(self):
        ole = ctypes.windll.ole32
        self.ole, self.ptrs = ole, []
        self.inited = ole.CoInitializeEx(None, 0) in (0, 1)
        try:
            en, dev, vol = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
            clsid, iid = _GUID("BCDE0395-E52F-467C-8E3D-C4579291692E"), _GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")
            hr = ole.CoCreateInstance(ctypes.byref(clsid), None, 23, ctypes.byref(iid), ctypes.byref(en))
            if hr < 0 or not en:
                raise OSError(f"COM 0x{hr & 0xffffffff:08x}")
            self.ptrs.append(en)
            _vcall(en, 4, 0, 1, ctypes.byref(dev), types=(ctypes.c_int, ctypes.c_int, ctypes.c_void_p))
            self.ptrs.append(dev)
            iid2 = _GUID("5CDF2C82-841E-4546-9722-0CF74078229A")
            _vcall(dev, 3, ctypes.byref(iid2), 23, None, ctypes.byref(vol),
                   types=(ctypes.c_void_p, w.DWORD, ctypes.c_void_p, ctypes.c_void_p))
            self.ptrs.append(vol)
            self.vol = vol
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *a):
        for p in reversed(self.ptrs):
            vt = ctypes.cast(p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])(p)
        self.ptrs = []
        if self.inited:
            self.ole.CoUninitialize()

    def get(self):
        v = ctypes.c_float()
        _vcall(self.vol, 9, ctypes.byref(v), types=(ctypes.c_void_p,))
        return round(v.value * 100)

    def set(self, pct):
        _vcall(self.vol, 7, ctypes.c_float(max(0, min(100, pct)) / 100), None, types=(ctypes.c_float, ctypes.c_void_p))

    def mute(self, on):
        _vcall(self.vol, 14, int(on), None, types=(w.BOOL, ctypes.c_void_p))


def volume_get():
    _need()
    with _Endpoint() as e:
        return e.get()


def volume_set(pct):
    _need()
    pct = max(0, min(100, int(pct)))
    try:
        with _Endpoint() as e:
            e.set(pct)
            if pct:
                e.mute(False)
    except OSError:                              # запасний шлях: клавіші гучності, крок 2%
        press("volume_down", 50)
        if pct:
            press("volume_up", round(pct / 2))
    return pct


def volume_step(delta):
    _need()
    try:
        with _Endpoint() as e:
            new = max(0, min(100, e.get() + delta))
            e.set(new)
            if delta > 0:
                e.mute(False)
            return new
    except OSError:
        press("volume_up" if delta > 0 else "volume_down", max(1, abs(delta) // 2))


def volume_mute(on):
    _need()
    with _Endpoint() as e:
        e.mute(on)


# ---------- система ----------

def lock(): _need(); user32.LockWorkStation()
def screen_off(): _need(); user32.PostMessageW(w.HWND(0xFFFF), 0x0112, 0xF170, 2)


def sleep():
    _need()
    threading.Timer(1.5, lambda: ctypes.windll.powrprof.SetSuspendState(0, 0, 0)).start()


def shutdown(mode, delay=10):
    _need()
    r = hidden(["shutdown", {"off": "/s", "restart": "/r"}[mode], "/t", str(delay)])
    if r.returncode:
        raise RuntimeError("Windows відмовила у вимкненні")


def shutdown_cancel():
    _need()
    return hidden(["shutdown", "/a"]).returncode == 0


def logoff(): _need(); hidden(["shutdown", "/l"])


def brightness(value=None, delta=0):
    out = powershell(("$b=(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop|Select-Object -First 1).CurrentBrightness;"
                      f"$n={int(value)};" if value is not None else
                      "$b=(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop|Select-Object -First 1).CurrentBrightness;"
                      f"$n=$b+({int(delta)});") +
                     "$n=[Math]::Max(0,[Math]::Min(100,$n));"
                     "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods|Invoke-CimMethod -MethodName WmiSetBrightness "
                     "-Arguments @{Timeout=1;Brightness=[byte]$n}|Out-Null;$n")
    return int(out.strip().splitlines()[-1])


def empty_trash():
    _need()
    shell32.SHEmptyRecycleBinW(None, None, 1 | 2 | 4)


def battery():
    """-> (відсоток або None, чи заряджається)"""
    _need()

    class S(ctypes.Structure):
        _fields_ = [("ac", w.BYTE), ("flag", w.BYTE), ("pct", w.BYTE), ("sys", w.BYTE), ("life", w.DWORD), ("full", w.DWORD)]
    s = S()
    kernel32.GetSystemPowerStatus(ctypes.byref(s))
    pct = s.pct & 0xFF
    return (None if pct == 255 or s.flag & 0x80 else pct), (s.ac & 0xFF) == 1


def memory():
    """-> (зайнято %, усього ГБ)"""
    _need()

    class M(ctypes.Structure):
        _fields_ = [("len", w.DWORD), ("load", w.DWORD)] + [(f"x{i}", ctypes.c_uint64) for i in range(7)]
    m = M()
    m.len = ctypes.sizeof(M)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.load, round(m.x0 / 2 ** 30)


def uptime():
    """-> секунд від увімкнення"""
    _need()
    kernel32.GetTickCount64.restype = ctypes.c_uint64
    return kernel32.GetTickCount64() // 1000


def theme(dark):
    """Темна або світла тема Windows; відкриті програми дізнаються про зміну одразу."""
    _need()
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", 0, winreg.KEY_SET_VALUE) as k:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, 0 if dark else 1)
    text, out = ctypes.create_unicode_buffer("ImmersiveColorSet"), ULONG_PTR()
    user32.SendMessageTimeoutW(w.HWND(0xFFFF), 0x001A, 0, ctypes.cast(text, ctypes.c_void_p).value, 2, 300, ctypes.byref(out))


_cpu_last = [0, 0]


def cpu():
    """-> завантаження процесора, %, від попереднього виклику"""
    _need()
    a = [ctypes.c_uint64() for _ in range(3)]
    kernel32.GetSystemTimes(*[ctypes.byref(x) for x in a])
    idle, total = a[0].value, a[1].value + a[2].value          # час ядра вже містить простій
    di, dt = idle - _cpu_last[0], total - _cpu_last[1]
    _cpu_last[:] = [idle, total]
    return max(0, min(100, round(100 * (1 - di / dt)))) if dt > 0 else 0


def dark_title(hwnd, color=0x0B0804):
    """Темний заголовок вікна: 20 працює з Windows 10 2004, 35 і 36 (колір) лише у Windows 11."""
    if WINDOWS:
        for attr, value in ((20, 1), (35, color), (36, 0xE8E4D5)):
            v = ctypes.c_int(value)
            try:
                ctypes.windll.dwmapi.DwmSetWindowAttribute(w.HWND(hwnd), attr, ctypes.byref(v), 4)
            except OSError:
                pass


def windows():
    """Видимі вікна: [(hwnd, заголовок, ім'я exe)]"""
    _need()
    out = []

    def cb(h, _):
        if user32.IsWindowVisible(h) and not user32.GetWindow(h, 4):
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(h, buf, 512)
            if buf.value:
                pid = w.DWORD()
                user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
                exe = ""
                if pid.value == os.getpid():
                    return True
                p = kernel32.OpenProcess(0x1000, False, pid.value)
                if p:
                    name, n = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
                    if kernel32.QueryFullProcessImageNameW(p, 0, name, ctypes.byref(n)):
                        exe = os.path.basename(name.value)
                    kernel32.CloseHandle(p)
                out.append((h, buf.value, exe))
        return True
    user32.EnumWindows(WNDENUM(cb), 0)
    return out


def close_window(h): _need(); user32.PostMessageW(h, 0x0010, 0, 0)


def focus_window(h):
    _need()
    if user32.IsIconic(h):
        user32.ShowWindow(h, 9)
    _send([(0x12, 0, 0), (0x12, 0, 2)])          # інакше Windows не віддає фокус фоновій програмі
    user32.SetForegroundWindow(h)


# ---------- гаряча клавіша ----------

class Hotkey:
    """Системна гаряча клавіша. Не читає решту клавіатури: Windows повідомляє лише про цю комбінацію."""

    def __init__(self, callback):
        self.callback, self.thread, self.tid = callback, None, None

    def set(self, combo):
        """-> None, якщо все гаразд, інакше текст помилки."""
        self.clear()
        if not combo:
            return None
        try:
            names = parse_keys(combo)
        except ValueError as e:
            return str(e)
        keys = [n for n in names if n not in MODS]
        if len(keys) != 1:
            return "Потрібна одна звичайна клавіша, можна разом із Ctrl, Alt, Shift або Win"
        if not WINDOWS:
            return None
        mods = 0x4000
        for n in names:
            mods |= MODS.get(n, 0)
        ready, err = threading.Event(), []

        def loop():
            self.tid = kernel32.GetCurrentThreadId()
            if not user32.RegisterHotKey(None, 1, mods, VK[keys[0]]):
                err.append("Цю комбінацію вже зайняла інша програма, обери іншу")
                ready.set()
                return
            ready.set()
            msg = w.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == 0x0312:
                    self.callback()
            user32.UnregisterHotKey(None, 1)
        self.thread = threading.Thread(target=loop, daemon=True, name="hotkey")
        self.thread.start()
        ready.wait(3)
        return err[0] if err else None

    def clear(self):
        if WINDOWS and self.thread and self.thread.is_alive():
            user32.PostThreadMessageW(self.tid, 0x0012, 0, 0)
            self.thread.join(2)
        self.thread = None


def bind_child(proc):
    """Дочірній процес завершиться разом із нами, навіть якщо Jarvis закриють примусово. Повернене треба тримати."""
    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", w.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", w.DWORD),
                    ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]
    kernel32.CreateJobObjectW.restype = w.HANDLE
    kernel32.SetInformationJobObject.argtypes = (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
    kernel32.AssignProcessToJobObject.argtypes = (w.HANDLE, w.HANDLE)
    job = kernel32.CreateJobObjectW(None, None)
    info = Extended()
    info.basic.flags = 0x2000                    # KILL_ON_JOB_CLOSE
    kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    kernel32.AssignProcessToJobObject(job, w.HANDLE(int(proc._handle)))
    return job


class _Blob(ctypes.Structure):
    _fields_ = [("n", ctypes.c_uint32), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(name, data):
    _need()
    src, out = _Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char))), _Blob()
    if not getattr(ctypes.windll.crypt32, name)(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError("Windows не змогла обробити ключ")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
        kernel32.LocalFree(ctypes.cast(out.p, ctypes.c_void_p))


def protect(text):
    """Шифрує так, що прочитати зможе лише цей обліковий запис Windows."""
    import base64
    return base64.b64encode(_dpapi("CryptProtectData", text.encode())).decode()


def unprotect(data):
    import base64
    return _dpapi("CryptUnprotectData", base64.b64decode(data)).decode()


def autostart(enable=None):
    """Без аргументу повертає стан."""
    if not WINDOWS:
        return False
    import winreg
    key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_ALL_ACCESS) as k:
        if enable is None:
            try:
                winreg.QueryValueEx(k, "Jarvis")
                return True
            except FileNotFoundError:
                return False
        if enable:
            winreg.SetValueEx(k, "Jarvis", 0, winreg.REG_SZ, f'"{sys.executable}" --tray')
        else:
            try:
                winreg.DeleteValue(k, "Jarvis")
            except FileNotFoundError:
                pass
        return bool(enable)
