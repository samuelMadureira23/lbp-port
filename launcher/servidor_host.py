"""T-246: o servidor do online (Refresh TCP 10061 + psnr TCP/UDP 36100) aberto e fechado pelo launcher, so no IP 26.x do
Radmin. Faz o que o scripts\\online_host.ps1 faz (online_lab.ps1 subir -Rede radmin), sem janela de comandos para a pessoa.

Decisao do usuario (01/12): servidor = A, so o anfitriao hospeda. O kit do amigo nao traz work\\ext: sem os dois .exe o
botao nem aparece (existe()). A conta do anfitriao no Refresh e criada pelo proprio JOGAR ONLINE (online.lbp_register).
Firewall: nenhuma regra (T-237 e decisao do usuario); so o texto do que fazer quando o Windows perguntar.
Nunca 0.0.0.0: depois de abrir, o netstat confere que as portas so escutam no 26.x (ou 127.x, o painel do psnr)."""
import ipaddress
import json
import os
import re
import subprocess
import time
from pathlib import Path

import core
import online

CREATE_NO_WINDOW = 0x08000000
REFRESH = ("work", "ext", "refresh-v2.22.0", "srv", "Refresh.GameServer.exe")
PSNR = ("work", "ext", "psnr", "psnr.exe")
P_REFRESH, P_SALAS, P_PAINEL = online.LBP_PORTA_PADRAO, online.LBP_PORTA_SALAS, 36101
PRECISA = (("TCP", P_REFRESH), ("TCP", P_SALAS), ("UDP", P_SALAS))
NOSSAS = {P_REFRESH, P_SALAS, P_PAINEL}
RADMIN = ipaddress.ip_network("26.0.0.0/8")

M_SEM_RADMIN = "Não achei o Radmin VPN neste PC (nenhum IP 26.x.x.x): abra o Radmin VPN e entre na rede."
M_OCUPADA = "A porta {porta} já está em uso por outro programa ({onde}). Feche-o e tente de novo."
M_FORA = "O servidor está escutando fora do Radmin ({onde}, porta {porta}). Fechei o servidor por segurança."
M_TEMPO = "O servidor não abriu a tempo. Os registros ficam em work\\ext\\psnr e work\\ext\\refresh-v2.22.0\\srv."
M_FALHOU = "Não consegui abrir o servidor: {erro}"
# Bug do anfitriao (02/12 11:24): o online_host.ps1 sobe o Refresh 2 s antes do psnr; o dialogo lia o estado UMA vez e
# congelava "erro" com as portas escutando. Porta faltando = "abrindo" (a tela confere de novo sozinha), nunca "erro".
M_METADE = "O servidor ainda está abrindo (falta: {falta}). Confiro de novo sozinho."
M_AINDA_ABRINDO = "O servidor ainda está abrindo. Espere alguns segundos e clique em jogar de novo."
M_FECHADO_ANFITRIAO = ("O servidor está fechado. Como anfitrião, clique em Abrir servidor antes de jogar: o amigo só "
                       "entra com ele no ar.")
M_ANFITRIAO_127 = ("Como anfitrião, use o seu IP do Radmin (26.x.x.x) e não 127.0.0.1: com 127.0.0.1 o amigo não "
                   "consegue entrar.")
M_FIREWALL = ("Se o Windows perguntar sobre o firewall, não clique em Permitir ainda: isso liberaria o programa para "
              "qualquer origem, não só para o Radmin. Como liberar só o Radmin ainda está sendo decidido.")
E_FECHADO, E_ABERTO, E_ERRO = "Servidor: fechado", "Servidor: aberto em {ip}", "Servidor: erro — {motivo}"
B_ABRIR, B_FECHAR, B_ABRINDO = "Abrir servidor", "Fechar servidor", "Abrindo o servidor..."
TEXTOS = (M_ANFITRIAO_127, M_SEM_RADMIN, M_OCUPADA, M_FORA, M_TEMPO, M_FALHOU, M_METADE, M_AINDA_ABRINDO, M_FECHADO_ANFITRIAO, M_FIREWALL, E_FECHADO, E_ABERTO,
          E_ERRO, B_ABRIR, B_FECHAR, B_ABRINDO)


class ServidorErro(Exception):
    """Frase da tela (em portugues; a tela passa por t())."""

    def __init__(self, modelo, **kw):
        super().__init__(modelo.format(**kw))
        self.modelo, self.kw = modelo, kw

    def texto(self, t=lambda s: s):
        return t(self.modelo).format(**self.kw)


def existe(root=core.ROOT):
    root = Path(root)
    return root.joinpath(*REFRESH).is_file() and root.joinpath(*PSNR).is_file()


def ip_radmin(ips):
    for ip in sorted(ips):
        try:
            if ipaddress.ip_address(ip) in RADMIN:
                return ip
        except ValueError:
            pass
    raise ServidorErro(M_SEM_RADMIN)


def netstat():
    return subprocess.run(["netstat", "-ano"], capture_output=True, text=True, errors="replace",
                          creationflags=CREATE_NO_WINDOW).stdout


_LINHA = re.compile(r"^\s*(TCP|UDP)\s+(\S+):(\d+)\s+\S+\s+(?:(\S+)\s+)?(\d+)\s*$")


def escutas(texto):
    """[(proto, ip, porta, pid)] do que ESCUTA (TCP LISTENING; UDP todas). IPv6 sem colchetes."""
    out = []
    for linha in texto.splitlines():
        m = _LINHA.match(linha)
        if not m or (m.group(1) == "TCP" and m.group(4) != "LISTENING"):
            continue
        out.append((m.group(1), m.group(2).strip("[]"), int(m.group(3)), int(m.group(5))))
    return out


def _onde(ip):
    return f"[{ip}]" if ":" in ip else ip


def _fora(esc, ip):
    """Escutas nossas que nao estao no 26.x escolhido nem no loopback."""
    ruins = []
    for proto, a, porta, _ in esc:
        if porta not in NOSSAS or a == ip:
            continue
        try:
            if ipaddress.ip_address(a).is_loopback:
                continue
        except ValueError:
            pass
        ruins.append((a, porta))
    return ruins


def _falta(esc, ip):
    tem = {(p, porta) for p, a, porta, _ in esc if a == ip}
    return [f"{p} {porta}" for p, porta in PRECISA if (p, porta) not in tem]


def aviso_anfitriao(ip_host, entrar_no_jogo_de, estado, ips):
    """Frase para quem vai jogar como anfitriao (IP do host = este PC, sem 'entrar no jogo de'): servidor fechado, ou
    servidor aberto no 26.x com o IP do host em 127.x (o amigo nao entraria: revisao do lbp-online). Servidor em 'erro'
    com 127.x = o laboratorio local de outro agente: segue como antes."""
    if entrar_no_jogo_de.strip():
        return None
    try:
        a = ipaddress.ip_address(ip_host.strip())
    except ValueError:
        return None
    if estado == "aberto":
        return M_ANFITRIAO_127 if a.is_loopback else None
    if estado == "erro" and a.is_loopback:
        return None
    if estado == "abrindo":
        return M_AINDA_ABRINDO
    return M_FECHADO_ANFITRIAO if a.is_loopback or ip_host.strip() in ips else None


def dono_exe(pid):
    """Caminho do .exe do processo (QueryFullProcessImageNameW); '' se nao der para ler."""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        h = k32.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        try:
            buf, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            return buf.value if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
        finally:
            k32.CloseHandle(h)
    except (OSError, AttributeError, ValueError):
        return ""


def _beacon():
    """T-276: o beacon da sala do F2 (launcher/sala_beacon.py, do lbp-online): responde ao 'Procurar salas' do amigo com o
    apelido do anfitriao. Sem o arquivo, o servidor abre igual, sem beacon."""
    try:
        import sala_beacon
        return sala_beacon
    except ImportError:
        return None


class Servidor:
    def __init__(self, root=core.ROOT, popen=subprocess.Popen, netstat=netstat, ips=online.local_ipv4s, espera=15,
                 dorme=time.sleep, dono=dono_exe, beacon=_beacon, nick=None):
        self.root, self.popen, self.netstat, self.ips, self.espera, self.dorme = Path(root), popen, netstat, ips, espera, dorme
        self.dono = dono
        self.beacon, self.nick = beacon, nick       # nick: apelido do anfitriao na sala (None = core.auto_nick do ini)
        self.procs = []

    def estado(self, t=lambda s: s):
        """('fechado', ''), ('aberto', ip) ou ('erro', motivo)."""
        esc = [e for e in escutas(self.netstat()) if e[2] in NOSSAS]
        if not esc:
            return "fechado", ""
        try:
            ip = ip_radmin(self.ips())
        except ServidorErro as e:
            return "erro", e.texto(t)
        if not any(e[1] == ip for e in esc):           # so outro programa nas portas (o laboratorio em 127.0.0.1...)
            return "erro", t(M_OCUPADA).format(porta=esc[0][2], onde=_onde(esc[0][1]))
        ruins = _fora(esc, ip)
        if ruins:
            return "erro", t(M_FORA).format(onde=_onde(ruins[0][0]), porta=ruins[0][1])
        falta = _falta(esc, ip)
        return ("abrindo", t(M_METADE).format(falta=", ".join(falta))) if falta else ("aberto", ip)

    def abrir(self):
        """Abre e confere; devolve o IP 26.x. ServidorErro com a frase da tela (nada fica aberto pela metade)."""
        ip = ip_radmin(self.ips())
        esc = [e for e in escutas(self.netstat()) if e[2] in NOSSAS]
        if esc:                                        # ja tem alguem nas portas: nao derruba nem reescreve nada
            if not _fora(esc, ip) and not _falta(esc, ip):
                return ip
            a, porta = next(((a, p) for _, a, p, _ in esc if a != ip), (esc[0][1], esc[0][2]))
            raise ServidorErro(M_OCUPADA, porta=porta, onde=_onde(a))
        ref, psnr = self.root.joinpath(*REFRESH), self.root.joinpath(*PSNR)
        bk = ref.parent / "bunkum.json"
        j = json.loads(bk.read_text(encoding="utf-8-sig")) if bk.is_file() else {}
        if j.get("ListenHost") != ip or j.get("ExternalUrl") != f"http://{ip}:{P_REFRESH}":
            j["ListenHost"], j["ExternalUrl"] = ip, f"http://{ip}:{P_REFRESH}"
            bk.write_text(json.dumps(j, indent=2) + "\n", encoding="utf-8")
        try:
            for args, cwd, log in (([str(ref)], ref.parent, "refresh_lab.log"),
                                   ([str(psnr), "-addr", f"{ip}:{P_SALAS}", "-http", f"127.0.0.1:{P_PAINEL}", "-v"],
                                    psnr.parent, "psnr_lab.log")):
                with open(cwd / log, "ab") as f:
                    self.procs.append(self.popen(args, cwd=str(cwd), stdout=f, stderr=subprocess.STDOUT,
                                                 stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW))
        except OSError as e:
            self.fechar()
            raise ServidorErro(M_FALHOU, erro=e)
        fim = time.monotonic() + self.espera
        n = 0
        while True:
            esc = [e for e in escutas(self.netstat()) if e[2] in NOSSAS]
            ruins = _fora(esc, ip)
            if ruins:
                self.fechar()
                raise ServidorErro(M_FORA, onde=_onde(ruins[0][0]), porta=ruins[0][1])
            if not _falta(esc, ip):
                self.liga_beacon(ip)
                return ip
            n += 1
            if time.monotonic() > fim or n > self.espera * 4:
                self.fechar()
                raise ServidorErro(M_TEMPO)
            self.dorme(0.25)

    def liga_beacon(self, ip):
        """Liga (ou troca) o beacon da sala do F2 neste IP. Idempotente: o sala_beacon.start troca o anterior."""
        b = self.beacon() if self.beacon else None
        if b is None:
            return
        try:
            b.start(ip, self.nick or core.auto_nick(core.load_settings()))
        except Exception as e:                       # sem beacon o amigo ainda entra pelo IP; o servidor fica no ar
            print(f"beacon da sala nao ligou: {type(e).__name__}: {e}")

    def fechar(self):
        """Fecha o que este launcher abriu e tambem o servidor DESTA instalacao que ficou no ar de uma vez anterior (o launcher
        travou ou foi fechado a forca): so o dono das portas cujo .exe e exatamente o Refresh/psnr desta pasta. De outra
        pasta (o laboratorio de outro agente, outro programa) nao toca."""
        b = self.beacon() if self.beacon else None
        if b is not None:
            try:
                b.stop()
            except Exception:
                pass
        while self.procs:
            core.kill_tree(self.procs.pop().pid)
        nossos = {os.path.normcase(str(self.root.joinpath(*x))) for x in (REFRESH, PSNR)}
        try:
            esc = escutas(self.netstat())
        except OSError:
            return
        for pid in sorted({e[3] for e in esc if e[2] in NOSSAS}):
            if os.path.normcase(self.dono(pid) or "") in nossos:
                core.kill_tree(pid)
