"""Controles (T-274): funcoes do jogo, botoes fisicos de cada controle, remapeamento e teclado.

Formato combinado com o claude-int (T-273, cellPad) e o claude-gpu (menu F3), no port_settings.ini:
  [controles] tipo = auto|ds4|ds5|xbox        (auto = DS4/DualSense por HID primeiro, Xbox nas portas que sobrarem)
  [controle]  <funcao do PS3> = <botao fisico> (sem a secao = padrao: cross = sul, circle = leste, ...)
Botoes fisicos com nomes neutros, iguais nos 3 controles: sul leste oeste norte l1 r1 l2 r2 l3 r3 start select
up down left right. O teclado fica no keymap.ini que o cellPad ja le (user\\keymap.ini, via PAD_KEYMAP_FILE).
"""
import configparser
import ctypes
from pathlib import Path

# funcoes do PS3 na ordem da tela, com o nome provado no LBP (so Pular, Agarrar e Menu/pausa, T-182;  "" = sem uso fixo na luta)
FUNCS = [
    ("cross", "Pular"), ("square", ""), ("triangle", ""), ("circle", ""),
    ("r1", "Agarrar"), ("l1", ""), ("r2", ""), ("l2", ""),
    ("l3", ""), ("r3", ""), ("start", "Menu / pausa"), ("select", ""),
    ("up", ""), ("down", ""), ("left", ""), ("right", ""),
]
PHYS = ["sul", "leste", "oeste", "norte", "l1", "r1", "l2", "r2", "l3", "r3", "start", "select",
        "up", "down", "left", "right"]
DEFAULT_MAP = {"cross": "sul", "circle": "leste", "square": "oeste", "triangle": "norte",
               **{p: p for p in PHYS[4:]}}
PS3_NAMES = {"cross": "✕", "circle": "○", "square": "□", "triangle": "△", "l1": "L1", "r1": "R1", "l2": "L2",
             "r2": "R2", "l3": "L3", "r3": "R3", "start": "START", "select": "SELECT", "up": "↑", "down": "↓",
             "left": "←", "right": "→"}
TYPES = {"ds4": "DualShock 4", "ds5": "DualSense (PS5)", "xbox": "Xbox / XInput"}
# nome do botao fisico em cada controle
PHYS_NAMES = {
    "ds4": {"sul": "✕", "leste": "○", "oeste": "□", "norte": "△", "start": "OPTIONS", "select": "SHARE"},
    "ds5": {"sul": "✕", "leste": "○", "oeste": "□", "norte": "△", "start": "OPTIONS", "select": "CREATE"},
    "xbox": {"sul": "A", "leste": "B", "oeste": "X", "norte": "Y", "l1": "LB", "r1": "RB", "l2": "LT", "r2": "RT",
             "l3": "LS", "r3": "RS", "start": "Menu", "select": "Exibir"},
}
ARROWS = {"up": "↑", "down": "↓", "left": "←", "right": "→"}


def phys_label(kind, phys):
    return PHYS_NAMES.get(kind, {}).get(phys) or ARROWS.get(phys) or phys.upper()


def load_map(path):
    """{funcao: fisico} do [controle] do ini (o que faltar = padrao)."""
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(path, encoding="utf-8")
    except configparser.Error:
        return dict(DEFAULT_MAP)
    m = dict(DEFAULT_MAP)
    if cp.has_section("controle"):
        for f, p in cp.items("controle"):
            if f in DEFAULT_MAP and p in PHYS:
                m[f] = p
    return m


def assign(mapping, func, phys):
    """Poe 'phys' na 'func'; quem usava 'phys' fica com o botao antigo da 'func' (troca, nenhum botao some)."""
    m = dict(mapping)
    old = m[func]
    for f, p in m.items():
        if p == phys and f != func:
            m[f] = old
    m[func] = phys
    return m


def map_section(mapping):
    """Secao [controle] a gravar: so o que difere do padrao (vazio = padrao)."""
    return {f: p for f, p in mapping.items() if DEFAULT_MAP.get(f) != p}


# ----------------------------------------------------------------- XInput (aperte o botao novo)
_XI_BITS = {0x1000: "sul", 0x2000: "leste", 0x4000: "oeste", 0x8000: "norte", 0x0100: "l1", 0x0200: "r1",
            0x0040: "l3", 0x0080: "r3", 0x0010: "start", 0x0020: "select", 0x0001: "up", 0x0002: "down",
            0x0004: "left", 0x0008: "right"}


class _XState(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint32), ("buttons", ctypes.c_uint16), ("lt", ctypes.c_uint8),
                ("rt", ctypes.c_uint8), ("lx", ctypes.c_int16), ("ly", ctypes.c_int16), ("rx", ctypes.c_int16),
                ("ry", ctypes.c_int16)]


class PadReader:
    """Le os controles XInput (Xbox, ou DS4/DualSense pelo Steam/DS4Windows) para o 'aperte o botao novo'.
    pressed() devolve os botoes fisicos que acabaram de ser apertados (borda), em qualquer porta."""

    def __init__(self, hid=True):
        self.fn, self.prev = None, [set(), set(), set(), set()]
        for dll in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
            try:
                self.fn = getattr(ctypes.windll, dll).XInputGetState
                break
            except (OSError, AttributeError):
                continue
        self.hid, self.hid_prev = None, {}
        if hid:
            try:
                self.hid = _HidSony()                # DS4/DualSense direto, como o cellPad (T-273)
            except Exception:                        # sem HID (ou fora do Windows): fica so o XInput
                self.hid = None

    def available(self):
        return self.fn is not None or bool(self.hid and self.hid.devs)

    def pressed(self):
        out = []
        if self.hid:
            for h, now in self.hid.snapshot().items():
                out += sorted(now - self.hid_prev.get(h, set()))
                self.hid_prev[h] = now
        if not self.fn:
            return out
        for port in range(4):
            st = _XState()
            if self.fn(port, ctypes.byref(st)) != 0:
                self.prev[port] = set()
                continue
            now = {name for bit, name in _XI_BITS.items() if st.buttons & bit}
            if st.lt > 128:
                now.add("l2")
            if st.rt > 128:
                now.add("r2")
            out += sorted(now - self.prev[port])
            self.prev[port] = now
        return out


def detect_pads(reader=None):
    """Controles ligados agora (assistente da 1a vez, T-365): lista de tipos 'ds5' | 'ds4' | 'xbox', um por controle.
    DS4/DualSense vem do HID (como o cellPad); o que o XInput ve (Xbox, ou DS4 via Steam/DS4Windows) conta como 'xbox'.
    reader = PadReader (injetavel nos testes); sem controle, lista vazia."""
    reader = reader or PadReader()
    out = [dev[1] for dev in (reader.hid.devs if reader.hid else [])]
    if reader.fn:
        for port in range(4):
            if reader.fn(port, ctypes.byref(_XState())) == 0:
                out.append("xbox")
    return out


def pick_pad_type(kinds):
    """Tipo a gravar em [controles] tipo para o que foi detectado: DualSense > DualShock 4 > Xbox; nada = 'auto'."""
    for k in ("ds5", "ds4", "xbox"):
        if k in kinds:
            return k
    return "auto"


# ----------------------------------------------------------------- DS4 / DualSense por HID (sem Steam/DS4Windows)
SONY_VID = 0x054C
SONY_PIDS = {0x05C4: "ds4", 0x09CC: "ds4", 0x0BA0: "ds4", 0x0CE6: "ds5", 0x0DF2: "ds5"}
_HAT = {0: {"up"}, 1: {"up", "right"}, 2: {"right"}, 3: {"down", "right"}, 4: {"down"}, 5: {"down", "left"},
        6: {"left"}, 7: {"up", "left"}}
_B0 = {0x10: "oeste", 0x20: "sul", 0x40: "leste", 0x80: "norte"}
_B1 = {0x01: "l1", 0x02: "r1", 0x04: "l2", 0x08: "r2", 0x10: "select", 0x20: "start", 0x40: "l3", 0x80: "r3"}


def parse_sony_report(kind, r):
    """Botoes fisicos de um relatorio HID do DS4/DualSense; mesmos layouts do cellPad do claude-int (T-273):
    DS4 USB 0x01 / BT 0x11 (+2); DS5 USB 0x01 de 64 B / BT 0x31 (+1); DS5 BT simples 0x01 (10 B) = DS4."""
    n, p, ext = len(r), None, False
    if kind == "ds4":
        if r[0] == 0x01 and n >= 10:
            p = 1
        elif r[0] == 0x11 and n >= 12:
            p = 3
    else:
        if r[0] == 0x01 and n >= 64:
            p, ext = 1, True
        elif r[0] == 0x31 and n >= 12:
            p, ext = 2, True
        elif r[0] == 0x01 and n >= 10:
            p = 1
    if p is None:
        return None
    if ext:
        l2, r2, b0, b1 = r[p + 4], r[p + 5], r[p + 7], r[p + 8]
    else:
        b0, b1, l2, r2 = r[p + 4], r[p + 5], r[p + 7], r[p + 8]
    out = set(_HAT.get(b0 & 0x0F, ()))
    out |= {v for bit, v in _B0.items() if b0 & bit}
    out |= {v for bit, v in _B1.items() if b1 & bit}
    if l2 > 128:
        out.add("l2")
    if r2 > 128:
        out.add("r2")
    return out


class _HidSony:
    """Abre os DS4/DualSense ligados (USB ou Bluetooth) e le os relatorios numa thread por controle."""

    def __init__(self):
        import threading
        self.state, self.lock, self.devs = {}, threading.Lock(), []
        try:
            self._open_all(threading)
        except (OSError, AttributeError):
            pass

    def _open_all(self, threading):
        from ctypes import wintypes as W
        hid, sa, k32 = ctypes.windll.hid, ctypes.windll.setupapi, ctypes.windll.kernel32

        class GUID(ctypes.Structure):
            _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]

        class IFDATA(ctypes.Structure):
            _fields_ = [("cbSize", W.DWORD), ("guid", GUID), ("flags", W.DWORD), ("res", ctypes.c_void_p)]

        class ATTR(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("vid", ctypes.c_ushort), ("pid", ctypes.c_ushort), ("ver", ctypes.c_ushort)]

        class CAPS(ctypes.Structure):
            _fields_ = [("usage", ctypes.c_ushort), ("page", ctypes.c_ushort), ("inlen", ctypes.c_ushort),
                        ("outlen", ctypes.c_ushort), ("featlen", ctypes.c_ushort), ("res", ctypes.c_ushort * 17),
                        ("more", ctypes.c_ushort * 10)]

        sa.SetupDiGetClassDevsW.restype = ctypes.c_void_p
        k32.CreateFileW.restype = ctypes.c_void_p
        guid = GUID()
        hid.HidD_GetHidGuid(ctypes.byref(guid))
        info = sa.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x12)      # PRESENT | DEVICEINTERFACE
        if not info or info == ctypes.c_void_p(-1).value:
            return
        i = 0
        while True:
            ifd = IFDATA(); ifd.cbSize = ctypes.sizeof(IFDATA)
            if not sa.SetupDiEnumDeviceInterfaces(ctypes.c_void_p(info), None, ctypes.byref(guid), i, ctypes.byref(ifd)):
                break
            i += 1
            need = W.DWORD()
            sa.SetupDiGetDeviceInterfaceDetailW(ctypes.c_void_p(info), ctypes.byref(ifd), None, 0, ctypes.byref(need), None)
            buf = ctypes.create_string_buffer(need.value)
            ctypes.c_uint32.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if not sa.SetupDiGetDeviceInterfaceDetailW(ctypes.c_void_p(info), ctypes.byref(ifd), buf, need, None, None):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            h = k32.CreateFileW(path, 0x80000000, 3, None, 3, 0, None)        # GENERIC_READ, share r/w, OPEN_EXISTING
            if not h or h == ctypes.c_void_p(-1).value:
                continue
            at = ATTR(); at.size = ctypes.sizeof(ATTR)
            kind = None
            if hid.HidD_GetAttributes(ctypes.c_void_p(h), ctypes.byref(at)) and at.vid == SONY_VID:
                kind = SONY_PIDS.get(at.pid)
            pre, caps = ctypes.c_void_p(), CAPS()
            if kind and hid.HidD_GetPreparsedData(ctypes.c_void_p(h), ctypes.byref(pre)):
                hid.HidP_GetCaps(pre, ctypes.byref(caps)); hid.HidD_FreePreparsedData(pre)
            if not kind or caps.inlen < 10:
                k32.CloseHandle(ctypes.c_void_p(h))
                continue
            dev = (h, kind, caps.inlen)
            self.devs.append(dev)
            threading.Thread(target=self._reader, args=(dev,), daemon=True).start()
        sa.SetupDiDestroyDeviceInfoList(ctypes.c_void_p(info))

    def _reader(self, dev):
        h, kind, n = dev
        k32, got = ctypes.windll.kernel32, ctypes.c_ulong()
        buf = ctypes.create_string_buffer(n)
        while True:
            if not k32.ReadFile(ctypes.c_void_p(h), buf, n, ctypes.byref(got), None):
                return
            now = parse_sony_report(kind, buf.raw[:got.value])
            if now is not None:
                with self.lock:
                    self.state[h] = now

    def snapshot(self):
        with self.lock:
            return {h: set(v) for h, v in self.state.items()}


# ----------------------------------------------------------------- teclado (keymap.ini do cellPad)
KB_BUTTONS = ["cross", "circle", "square", "triangle", "l1", "r1", "l2", "r2", "l3", "r3", "start", "select",
              "up", "down", "left", "right", "ls_up", "ls_down", "ls_left", "ls_right",
              "rs_up", "rs_down", "rs_left", "rs_right"]
KB_LABELS = {"ls_up": "Analógico esq. ↑", "ls_down": "Analógico esq. ↓", "ls_left": "Analógico esq. ←",
             "ls_right": "Analógico esq. →", "rs_up": "Analógico dir. ↑", "rs_down": "Analógico dir. ↓", "rs_left": "Analógico dir. ←",
             "rs_right": "Analógico dir. →"}
# Tk keysym -> nome do cellPad (o que o keymap.ini aceita)
_TK_KEYS = {"Return": "enter", "space": "space", "Tab": "tab", "Escape": "esc", "BackSpace": "backspace",
            "Shift_L": "lshift", "Shift_R": "rshift", "Control_L": "lctrl", "Control_R": "rctrl", "Alt_L": "lalt",
            "Alt_R": "ralt", "Insert": "insert", "Delete": "delete", "Home": "home", "End": "end", "Prior": "pageup",
            "Next": "pagedown", "Caps_Lock": "capslock", "Up": "up", "Down": "down", "Left": "left", "Right": "right",
            "semicolon": ";", "slash": "/", "grave": "`", "bracketleft": "[", "backslash": "\\", "bracketright": "]",
            "apostrophe": "'", "comma": ",", "period": ".", "minus": "-", "equal": "="}


def tk_key_name(keysym):
    """Nome do cellPad para uma tecla do Tk, ou None se nao for uma tecla aceita."""
    if keysym in _TK_KEYS:
        return _TK_KEYS[keysym]
    k = keysym.lower()
    if len(k) == 1 and (k.isalpha() or k.isdigit()):
        return k
    if k.startswith("f") and k[1:].isdigit() and 1 <= int(k[1:]) <= 12:
        return k
    if k.startswith("kp_") and k[3:].isdigit():
        return "num" + k[3:]
    return None


def load_keyboard(path):
    """{botao: [teclas]} de um keymap.ini (secao [keyboard])."""
    out = {b: [] for b in KB_BUTTONS}
    p = Path(path)
    if not p.is_file():
        return out
    sec = None
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.split("#", 1)[0].strip()
        if not s:
            continue
        if s.startswith("["):
            sec = s.strip("[]").strip().lower()
            continue
        if sec == "keyboard" and "=" in s:
            b, keys = (x.strip() for x in s.split("=", 1))
            if b in out:
                out[b] = [k.strip() for k in keys.split(",") if k.strip()][:4]
    return out


def _other_sections(path):
    """As linhas das secoes que nao sao [keyboard] (T-924: o [menu] do mapa de menu, escrito a mao), como estao."""
    p = Path(path)
    if not p.is_file():
        return []
    out, keep = [], False
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("["):
            keep = s.strip("[]").strip().lower() != "keyboard"
        if keep:
            out.append(line)
    return out


def save_keyboard(path, kb):
    lines = ["# Teclado -> controle do PS3 (gravado pelo launcher, pagina Controles; formato do cellPad).",
             "# botao = tecla[, tecla...]  (ate 4; vazio desliga)", "", "[keyboard]"]
    lines += [f"{b} = {', '.join(kb.get(b, []))}" for b in KB_BUTTONS]
    other = _other_sections(path)                       # T-924: o [menu] (e outra secao qualquer) fica
    if other:
        lines += [""] + other
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def set_key(kb, button, key):
    """Tecla nova como a PRINCIPAL do botao; sai de outros botoes de acao (nao do d-pad x analogico, que dividem)."""
    out = {b: list(ks) for b, ks in kb.items()}
    shared = {"up": "ls_up", "down": "ls_down", "left": "ls_left", "right": "ls_right"}
    twins = set(shared.items()) | {(v, k) for k, v in shared.items()}
    for b, ks in out.items():
        if b != button and key in ks and (b, button) not in twins:
            ks.remove(key)
    ks = [key] + [k for k in out.get(button, []) if k != key]
    out[button] = ks[:4]
    return out
