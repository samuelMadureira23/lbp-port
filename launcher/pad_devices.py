"""T-913 (25/11): os controles LIGADOS agora, pelo nome que o Windows da a cada um ("Wireless Controller" no DS4,
"Controller (XBOX 360 For Windows)"; entre parenteses so o que separa dois iguais: "(luz 2)", "(USB)", "(USB #2)"),
para a linha Jogadores 1-4 da aba Controles, e o Detectar (aperte um botao no controle e ele vira aquele jogador).

A escolha fica gravada pelo CONTROLE, nao pela posicao ([controles] jogadorN = ID estavel). Mesmas regras do cellPad
(ps3recomp libs/input/cellPad.c, pad_hid_make_id / pad_meta_refresh / pad_dev_of_id), para o F3 e o launcher
mostrarem e gravarem o mesmo:
  HID     hid:vvvv:pppp:s:<serial, so letras e numeros, minusculo>   (serial com 4+ caracteres)
          hid:vvvv:pppp:p:<FNV-1a 32 do caminho HID em minusculo, %08x>   (sem serial)
  XInput  xinput:vvvv:pppp:<luz 1-4>   (VID/PID pelo XInputGetCapabilitiesEx; um Xbox que voltou noutra luz ainda
          casa, se for o unico com aquele VID/PID que nenhum outro jogador escolheu)
Dois com o mesmo nome (twin) ganham a luz do Xbox, senao a conexao, e "#1/#2" se ate a conexao for igual (ordem HID
1-4 e depois XInput 1-4); um ID repetido ganha ":2".
PAD_DEMO_DEVICES=1 lista os mesmos 4 controles inventados do cellPad (prints e testes; nada e lido deles).
"""
import ctypes
import os
import threading
from dataclasses import dataclass, field

CONN_USB, CONN_BT, CONN_WIRELESS, CONN_WIRED = 1, 2, 3, 4
_BT_GUIDS = ("00001124-0000-1000-8000-00805f9b34fb", "00001812-0000-1000-8000-00805f9b34fb")
# nomes que esses controles dao ao Windows: so quando falta a string do aparelho (ou ele esta desligado)
_SONY = {0x0CE6: "DualSense Wireless Controller", 0x0DF2: "DualSense Edge Wireless Controller",
         0x05C4: "Wireless Controller", 0x09CC: "Wireless Controller", 0x0BA0: "Wireless Controller",
         0x0268: "PLAYSTATION(R)3 Controller"}


@dataclass
class PadDev:
    id: str
    product: str
    conn: int = 0
    light: int = 0                      # luz do Xbox (porta XInput + 1); 0 = HID
    dup: int = 0                        # "#n" entre controles com o mesmo nome E conexao; 0 = unico
    twin: bool = False                  # outro ligado tem o mesmo nome: mostrar o que os separa
    connected: bool = True
    path: str = field(default="", repr=False)      # HID: caminho do aparelho (para o Detectar)
    slot: int = -1                                 # XInput: 0-3


# ----------------------------------------------------------------- regras do ID e do nome (iguais ao cellPad)
def fnv1a_lower(s):
    h = 2166136261
    for ch in s.lower().encode("latin-1", "replace"):
        h = ((h ^ ch) * 16777619) & 0xFFFFFFFF
    return h


def hid_id(vid, pid, serial, path):
    s = "".join(c for c in (serial or "").lower() if c.isascii() and c.isalnum())[:32]
    if len(s) >= 4:
        return f"hid:{vid & 0xFFFF:04x}:{pid & 0xFFFF:04x}:s:{s}"
    return f"hid:{vid & 0xFFFF:04x}:{pid & 0xFFFF:04x}:p:{fnv1a_lower(path or ''):08x}"


def xinput_id(vid, pid, slot):
    return f"xinput:{vid & 0xFFFF:04x}:{pid & 0xFFFF:04x}:{slot + 1}"


def conn_of_path(path, vid=0, pid=0):
    if vid == 0x054C and pid == 0x0BA0:          # adaptador sem fio da Sony
        return CONN_WIRELESS
    low = (path or "").lower()
    return CONN_BT if any(g in low for g in _BT_GUIDS) else CONN_USB


def known_product(vid, pid):
    """Nome por VID/PID, so quando falta o nome do Windows (o mesmo que o controle da a ele)."""
    if vid == 0x054C and pid in _SONY:
        return _SONY[pid]
    return "Controller (XBOX 360 For Windows)" if vid == 0x045E else None


def id_vid_pid(dev_id):
    try:
        _k, v, p = dev_id.split(":")[:3]
        return int(v, 16), int(p, 16)
    except (ValueError, AttributeError):
        return None


def finish(devs):
    """'#n' para os iguais e ':n' para ID repetido, na ordem da lista (HID antes de XInput, como o cellPad)."""
    seen_ids = []
    for i, d in enumerate(devs):
        same = [j for j, e in enumerate(devs) if e.product == d.product and e.conn == d.conn]
        d.dup = same.index(i) + 1 if len(same) > 1 else 0
        d.twin = sum(1 for e in devs if e.product == d.product) > 1
        n = seen_ids.count(d.id)
        seen_ids.append(d.id)
        if n:
            d.id = f"{d.id}:{n + 1}"
    return devs


# ----------------------------------------------------------------- texto na tela (igual ao menu_pad_devname do F3)
def device_label(dev, t=lambda s: s):
    p = dev.product
    if p == "XInput":
        name = t("Controle XInput")
    elif not p or p == "generic gamepad":
        name = t("Controle genérico")
    elif len(p) == 9 and p[4] == ":":
        name = f"{t('Controle')} {p}"
    else:
        name = p
    tell = ""
    if dev.twin and dev.light:
        tell = f"{t('luz')} {dev.light}"
    elif dev.twin:
        tell = {CONN_USB: "USB", CONN_BT: "Bluetooth", CONN_WIRELESS: t("sem fio"), CONN_WIRED: t("com fio")}.get(dev.conn, "")
        if dev.dup:
            tell = f"{tell} #{dev.dup}" if tell else f"#{dev.dup}"
    out = f"{name} ({tell})" if tell else name
    if not dev.connected:
        out += f" ({t('desconectado')})"
    return out


# ----------------------------------------------------------------- o que esta ligado agora
DEMO = (("hid:054c:09cc:s:demo0001", "Wireless Controller", CONN_USB, 0, -1),
        ("hid:2dc8:6012:p:953eeaac", "8BitDo Pro 2", CONN_USB, 0, -1),
        ("xinput:045e:028e:1", "Controller (XBOX 360 For Windows)", CONN_WIRED, 1, 0),
        ("xinput:045e:028e:2", "Controller (XBOX 360 For Windows)", CONN_WIRED, 2, 1))


def demo_devices():
    return finish([PadDev(i, p, c, light, slot=s) for i, p, c, light, s in DEMO])


def connected_devices():
    """Controles ligados agora: HID (gamepad/joystick, menos os 'IG_' do XInput) e depois XInput 1-4."""
    if os.environ.get("PAD_DEMO_DEVICES") == "1":
        return demo_devices()
    try:
        hid, ig = _hid_devices()
    except (OSError, AttributeError):
        hid, ig = [], {}
    try:
        xi = _xinput_devices(ig)
    except (OSError, AttributeError):
        xi = []
    return finish(hid[:4] + xi)


def product_of_id(dev_id, seen=None):
    """Nome de um controle gravado que nao esta ligado: o ultimo nome visto, o nome conhecido ou 'VVVV:PPPP'."""
    if seen and dev_id in seen:
        return seen[dev_id]
    vp = id_vid_pid(dev_id)
    if not vp:
        return ""
    return known_product(*vp) or f"{vp[0]:04X}:{vp[1]:04X}"


def match(dev_id, devs, taken=()):
    """O controle ligado com esse ID; um Xbox que voltou noutra luz casa se for o unico com o VID/PID que ninguem
    mais escolheu (taken = IDs escolhidos pelos outros jogadores)."""
    for d in devs:
        if d.id == dev_id:
            return d
    if not dev_id.startswith("xinput:") or len(dev_id) < 17:
        return None
    cand = [d for d in devs if d.id.startswith(dev_id[:17]) and d.id not in taken]
    return cand[0] if len(cand) == 1 else None


LEGACY = {"controle1": 1, "controle2": 2, "controle3": 3, "controle4": 4}


def choices(value, devs, t=lambda s: s, taken=(), seen=None):
    """[(texto, valor a gravar)] para um jogador: Automatico, Teclado, os controles ligados e, se o gravado nao
    estiver ligado, ele com '(desconectado)'. O valor atual sempre esta na lista."""
    out = [(t("Automático"), "auto"), (t("Teclado"), "teclado")]
    hit = None
    for d in devs:
        out.append((device_label(d, t), d.id))
    if value and value not in ("auto", "teclado"):
        hit = match(value, devs, taken)
        if hit and hit.id != value:          # Xbox noutra luz: o texto e o do ligado, o valor gravado nao muda
            out = [(lbl, value if v == hit.id else v) for lbl, v in out]
        elif not hit:
            if value in LEGACY:
                lbl = f"{t('Controle')} {LEGACY[value]}"
            else:
                lbl = device_label(PadDev(value, product_of_id(value, seen), connected=False), t)
            out.append((lbl, value))
    return out


# ----------------------------------------------------------------- Windows: HID e XInput
class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]


class _IFDATA(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("guid", _GUID), ("flags", ctypes.c_ulong), ("res", ctypes.c_void_p)]


class _ATTR(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("vid", ctypes.c_ushort), ("pid", ctypes.c_ushort), ("ver", ctypes.c_ushort)]


class _CAPS(ctypes.Structure):
    _fields_ = [("usage", ctypes.c_ushort), ("page", ctypes.c_ushort), ("inlen", ctypes.c_ushort),
                ("outlen", ctypes.c_ushort), ("featlen", ctypes.c_ushort), ("res", ctypes.c_ushort * 17),
                ("more", ctypes.c_ushort * 10)]


_INVALID = ctypes.c_void_p(-1).value


def _hid_paths():
    hid, sa = ctypes.windll.hid, ctypes.windll.setupapi
    sa.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    guid = _GUID()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    info = sa.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x12)      # PRESENT | DEVICEINTERFACE
    if not info or info == _INVALID:
        return []
    out, i = [], 0
    try:
        while True:
            ifd = _IFDATA(); ifd.cbSize = ctypes.sizeof(_IFDATA)
            if not sa.SetupDiEnumDeviceInterfaces(ctypes.c_void_p(info), None, ctypes.byref(guid), i, ctypes.byref(ifd)):
                break
            i += 1
            need = ctypes.c_ulong()
            sa.SetupDiGetDeviceInterfaceDetailW(ctypes.c_void_p(info), ctypes.byref(ifd), None, 0, ctypes.byref(need), None)
            buf = ctypes.create_string_buffer(need.value)
            ctypes.c_uint32.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if sa.SetupDiGetDeviceInterfaceDetailW(ctypes.c_void_p(info), ctypes.byref(ifd), buf, need, None, None):
                out.append(ctypes.wstring_at(ctypes.addressof(buf) + 4))
    finally:
        sa.SetupDiDestroyDeviceInfoList(ctypes.c_void_p(info))
    return out


def _open(path, access=0):
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = ctypes.c_void_p
    h = k32.CreateFileW(path, access, 3, None, 3, 0, None)          # share r/w, OPEN_EXISTING
    return None if not h or h == _INVALID else h


def _hid_string(fn, h):
    buf = ctypes.create_unicode_buffer(64)
    if not fn(ctypes.c_void_p(h), buf, ctypes.sizeof(buf) - 2):
        return ""
    return buf.value.rstrip(" ?\x00")


def _hid_devices():
    """(controles HID, {(vid, pid): nome} dos 'IG_' = gemeos HID dos controles XInput)."""
    hid, k32 = ctypes.windll.hid, ctypes.windll.kernel32
    pads, ig = [], {}
    for path in _hid_paths():
        h = _open(path)
        if not h:
            continue
        try:
            at = _ATTR(); at.size = ctypes.sizeof(_ATTR)
            if not hid.HidD_GetAttributes(ctypes.c_void_p(h), ctypes.byref(at)):
                continue
            if "ig_" in path.lower():
                ig.setdefault((at.vid, at.pid), _hid_string(hid.HidD_GetProductString, h))
                continue
            pre, caps = ctypes.c_void_p(), _CAPS()
            if not hid.HidD_GetPreparsedData(ctypes.c_void_p(h), ctypes.byref(pre)):
                continue
            hid.HidP_GetCaps(pre, ctypes.byref(caps)); hid.HidD_FreePreparsedData(pre)
            if caps.page != 0x01 or caps.usage not in (0x04, 0x05) or not caps.inlen:
                continue
            product = _hid_string(hid.HidD_GetProductString, h) or known_product(at.vid, at.pid) or "generic gamepad"
            serial = _hid_string(hid.HidD_GetSerialNumberString, h)
            pads.append(PadDev(hid_id(at.vid, at.pid, serial, path), product, conn_of_path(path, at.vid, at.pid),
                               path=path))
        finally:
            k32.CloseHandle(ctypes.c_void_p(h))
    return pads, ig


class _XCaps(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ubyte), ("sub", ctypes.c_ubyte), ("flags", ctypes.c_ushort),
                ("gamepad", ctypes.c_ubyte * 12), ("vib", ctypes.c_ushort * 2)]


class _XCapsEx(ctypes.Structure):
    _fields_ = [("caps", _XCaps), ("vid", ctypes.c_ushort), ("pid", ctypes.c_ushort), ("ver", ctypes.c_ushort),
                ("unk1", ctypes.c_ushort), ("unk2", ctypes.c_ulong)]


class _XState(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint32), ("buttons", ctypes.c_uint16), ("lt", ctypes.c_uint8),
                ("rt", ctypes.c_uint8), ("lx", ctypes.c_int16), ("ly", ctypes.c_int16), ("rx", ctypes.c_int16),
                ("ry", ctypes.c_int16)]


def _xinput():
    """(XInputGetState, XInputGetCapabilities, XInputGetCapabilitiesEx ou None)."""
    for dll in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
        try:
            lib = getattr(ctypes.windll, dll)
            st, caps = lib.XInputGetState, lib.XInputGetCapabilities
        except (OSError, AttributeError):
            continue
        try:
            ex = lib[108]                                   # XInputGetCapabilitiesEx (so no xinput1_4, por ordinal)
        except (AttributeError, OSError):
            ex = None
        return st, caps, ex
    return None, None, None


def _xinput_devices(ig):
    st_fn, caps_fn, ex_fn = _xinput()
    if not st_fn:
        return []
    out = []
    for slot in range(4):
        if st_fn(slot, ctypes.byref(_XState())) != 0:
            continue
        c = _XCaps()
        wireless = caps_fn(slot, 0, ctypes.byref(c)) == 0 and bool(c.flags & 0x0002)
        vid, pid = 0x045E, 0x028E
        if ex_fn:
            e = _XCapsEx()
            if ex_fn(1, slot, 0, ctypes.byref(e)) == 0 and e.vid:
                vid, pid = e.vid, e.pid
                wireless = bool(e.caps.flags & 0x0002)
        product = ig.get((vid, pid)) or known_product(vid, pid) or "XInput"      # o nome do gemeo HID = o do Windows
        out.append(PadDev(xinput_id(vid, pid, slot), product, CONN_WIRELESS if wireless else CONN_WIRED,
                          light=slot + 1, slot=slot))
    return out


# ----------------------------------------------------------------- Detectar: o primeiro controle que apertar um botao
class Detector:
    """Le os controles ligados e devolve o primeiro que apertar um botao (borda: segurar desde antes nao conta).
    sources = [(PadDev, funcao que devolve o conjunto de botoes apertados agora)], injetavel nos testes."""

    def __init__(self, devs, sources=None):
        self._readers = []
        self.sources = sources if sources is not None else self._real_sources(devs)
        self.prev = {id(src): set(fn()) for src, fn in self.sources}

    def poll(self):
        for src, fn in self.sources:
            now = set(fn())
            new = now - self.prev[id(src)]
            self.prev[id(src)] = now
            if new:
                return src
        return None

    def stop(self):
        for r in self._readers:
            r.stop()
        self._readers = []

    def _real_sources(self, devs):
        out = []
        st_fn = None
        if any(d.slot >= 0 for d in devs):
            st_fn = _xinput()[0]
        for d in devs:
            if d.slot >= 0 and st_fn:
                out.append((d, lambda s=d.slot: _xinput_buttons(st_fn, s)))
            elif d.path:
                r = _HidReader(d.path)
                if r.ok:
                    self._readers.append(r)
                    out.append((d, r.buttons))
        return out


def _xinput_buttons(st_fn, slot):
    st = _XState()
    if st_fn(slot, ctypes.byref(st)) != 0:
        return set()
    now = {b for b in range(16) if st.buttons & (1 << b)}
    if st.lt > 128:
        now.add("lt")
    if st.rt > 128:
        now.add("rt")
    return now


class _HidReader:
    """Relatorios de um controle HID numa thread; botoes = usos da pagina 'Button' (0x09) do relatorio, mais o
    layout da Sony (o DualSense por Bluetooth manda os botoes num relatorio que o descritor nao descreve)."""

    def __init__(self, path):
        self.ok, self.now, self.lock, self.h = False, set(), threading.Lock(), None
        hid = ctypes.windll.hid
        h = _open(path, 0x80000000)                          # GENERIC_READ
        if not h:
            return
        at, pre, caps = _ATTR(), ctypes.c_void_p(), _CAPS()
        at.size = ctypes.sizeof(_ATTR)
        hid.HidD_GetAttributes(ctypes.c_void_p(h), ctypes.byref(at))
        if not hid.HidD_GetPreparsedData(ctypes.c_void_p(h), ctypes.byref(pre)):
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h))
            return
        hid.HidP_GetCaps(pre, ctypes.byref(caps))
        self.h, self.pre, self.inlen = h, pre, max(caps.inlen, 1)
        self.sony = {0x0CE6: "ds5", 0x0DF2: "ds5"}.get(at.pid, "ds4" if at.pid in _SONY else None) \
            if at.vid == 0x054C else None
        self.ok = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        hid, k32 = ctypes.windll.hid, ctypes.windll.kernel32
        buf, got = ctypes.create_string_buffer(self.inlen), ctypes.c_ulong()
        usages, n = (ctypes.c_ushort * 64)(), ctypes.c_ulong()
        while self.h:
            if not k32.ReadFile(ctypes.c_void_p(self.h), buf, self.inlen, ctypes.byref(got), None):
                return
            raw = buf.raw[:got.value]
            now = None
            n.value = 64
            if hid.HidP_GetUsages(0, 0x09, 0, usages, ctypes.byref(n), self.pre, buf, got.value) == 0x00110000:
                now = {f"b{usages[i]}" for i in range(n.value)}
            if self.sony and raw:
                import controls
                sony = controls.parse_sony_report(self.sony, raw)
                if sony is not None:
                    now = (now or set()) | sony
            if now is not None:
                with self.lock:
                    self.now = now

    def buttons(self):
        with self.lock:
            return set(self.now)

    def stop(self):
        h, self.h = self.h, None
        if h:
            k32 = ctypes.windll.kernel32
            k32.CancelIoEx(ctypes.c_void_p(h), None)
            k32.CloseHandle(ctypes.c_void_p(h))
