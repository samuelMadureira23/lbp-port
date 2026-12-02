"""Online pelo Launcher (T-411; 30/10: "tem 2000 .bat, tinha que ser tudo pelo launcher normal").

Todos os PCs usam o mesmo botao 'Jogar online', sem papel de host/joiner: no jogo, F3 -> Criar sala ou Procurar salas.
Abre o 1.12 + DLC (o que o launcher ja escolhe em core.play_command) com as mesmas variaveis do
'ONLINE 1/2 *.bat' do TESTE3/3b (T-392). O log vai para user\\logs\\online.log (stdout + stderr).
Sem o botao de firewall (branch claude-cpu60/t392-fw, espera aprovacao).
"""
import ipaddress
import socket

import core

LOG_NAME = "online.log"
TAG = "launcher-online"                    # pasta do cache: user\cache\launcher-online (limpa a cada partida)
# as do 'ONLINE 1/2 *.bat' do TESTE3/3b que nao saem das opcoes do launcher (video/audio/controle/idioma saem do ini)
ENV = {"PS3_NET_ONLINE": "1", "PS3_NET_TRACE": "1", "PS3_NET_DUMP": "96", "PORT_LAN_LOG": "1",
       "RSX_TEX_SLOTS": "512"}          # 512: o HUD inteiro na 2a fase do KZ4P (o runtime usa 256 sem a chave)
# chaves no port_settings.ini (o F3 do jogo so grava [online] nick). Os IPs ficam no 'Avancado (so se a sala nao
# aparecer)', vazios por padrao: vazio = o jogo procura a sala sozinho em todos os adaptadores (coordenador 30/10)
KEYS = (("online", "nick"), ("online", "amigo_ip"), ("online", "meu_ip"))
SALAS_KEY = ("online", "servidor_salas")    # T-621: host:porta do servidor de salas (vazio = salas da rede)
ADV_KEYS = KEYS[1:] + (SALAS_KEY,)
# T-702 (coordenador #10635): com apelido e Taxa 120 na pagina Online e nas notas da v0.4.6. Prova: pares 60x120 no
# loopback (work/runs/claude-online120/desenho.md): mesmo relogio e lutadores, mas camera/poses/chefe do cenario diferem.
TAXA_AVISO = ("No online, os dois jogadores devem usar a mesma Taxa: misturado funciona, mas câmera, poses e o chefe "
              "do cenário podem diferir.")


def local_ipv4s():
    """IPv4 dos adaptadores deste PC (o da VPN de jogos aparece aqui quando ela esta ligada)."""
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    return sorted({i[4][0] for i in infos})


def default_route_ip():
    """IPv4 de saida padrao (UDP connect: nao manda nenhum pacote). '' sem rede."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))     # TEST-NET-1: so escolhe a rota
            return s.getsockname()[0]
    except OSError:
        return ""


def pick_my_ip(addrs, route=""):
    """O IP para o online: o da VPN de jogos (faixa 26.x) primeiro; sem ele, o IPv4 da LAN (o da rota padrao, se for de LAN;
    senao um 192.168.x que nao termine em .1, que costuma ser adaptador virtual do VMware/Hyper-V). '' se nada servir."""
    ok = [a for a in addrs if core.valid_lan_ip(a)]
    vpn = [a for a in ok if a.startswith("26.")]
    if vpn:
        return vpn[0]
    lan = [a for a in ok if ipaddress.ip_address(a).is_private and not a.startswith(("127.", "169.254."))]
    if route in lan:
        return route
    real = [a for a in lan if a.startswith("192.168.") and not a.endswith(".1")]
    return (real or lan or [""])[0]


def radmin_linha(addrs=None, t=lambda s: s):
    """T-264 (CRITICA_T41): (tem_radmin, frase) com o IP do Radmin deste PC (26.x), para mostrar antes do Jogar online."""
    addrs = local_ipv4s() if addrs is None else addrs
    vpn = [a for a in addrs if a.startswith("26.") and core.valid_lan_ip(a)]
    if vpn:
        return True, t("Seu IP no Radmin: {ip}").format(ip=vpn[0])
    return False, t("Este PC não tem IP do Radmin (26.x): abra o Radmin VPN e entre no mesmo grupo do host antes de jogar.")


def detect_my_ip():
    return pick_my_ip(local_ipv4s(), default_route_ip())


def problems(nick, meu_ip="", amigo_ip=""):
    """Textos (em pt, passam pelo i18n.t) do que impede o 'Jogar online'; [] = pode abrir. Os IPs sao opcionais."""
    meu_ip, amigo_ip = (meu_ip or "").strip(), (amigo_ip or "").strip()
    out = []
    if not core.valid_nick((nick or "").strip()):
        out.append("Apelido inválido: 3 a 16 letras, números, - ou _, começando por letra.")
    if meu_ip and not core.valid_lan_ip(meu_ip):
        out.append("Meu IP inválido (o seu na rede local ou na VPN de jogos).")
    if amigo_ip and not core.valid_lan_ip(amigo_ip):
        out.append("IP do amigo inválido (o dele na rede local ou na VPN de jogos).")
    elif amigo_ip and amigo_ip == meu_ip:
        out.append("O IP do amigo é igual ao seu: use o IP do OUTRO PC.")
    return out


def default_nick():
    """T-530: o nome de usuario do Windows como apelido, se servir (3 a 16 letras/numeros/-/_, comecando por letra). '."""
    import os
    u = (os.environ.get("USERNAME") or "").strip().replace(" ", "")
    return u[:16] if core.valid_nick(u[:16]) else ""


def env(nick, meu_ip="", amigo_ip="", auto=""):
    """Variaveis do online (as do .bat do TESTE3/3b). IP vazio = a variavel nao vai (o jogo procura sozinho).
    auto (T-530, sem F3): "host" = o jogo cria a sala sozinho; "join:<ip>" = entra na sala desse IP; "" = F3 no jogo.
    ValueError se algum campo estiver errado."""
    bad = problems(nick, meu_ip, amigo_ip)
    if bad:
        raise ValueError(bad[0])
    out = dict(ENV)
    out["PS3_NP_ONLINE_ID"] = nick.strip()
    # vazio = "" = core.launch_game TIRA a variavel (nao herda um PS3_NET_LAN_* do processo pai; codex #7951)
    out["PS3_NET_LAN_IP"] = (meu_ip or "").strip()
    out["PS3_NET_LAN_PEERS"] = (amigo_ip or "").strip()
    if auto:
        out["PORT_ONLINE_AUTO"] = auto
    return out


# ------------------------------------------------------------------ LBP1 (T-161): online pelo Radmin (servidor no PC do host, T-160)
# O PC do HOST roda os dois servidores (Refresh na 10061 e psnr na 36100; scripts\online_host.ps1, so no PC do host). O zip do
# amigo e so o CLIENTE: o JOGAR ONLINE pede o IP do host (o do Radmin, 26.x.x.x, tambem no PC do proprio host; 127.0.0.1 so no laboratorio), cria a conta do
# apelido no Refresh do host (POST /api/v3/register) e abre o jogo com as variaveis do lbp-fable (hub #1544, 27/11).
# Guia: docs/COMO_JOGAR_ONLINE_RADMIN.md.
LBP_ONLINE_PRONTO = True
LBP_PORTA_PADRAO = 10061          # Refresh (HTTP do jogo)
LBP_PORTA_SALAS = 36100           # psnr (salas NP Matching2)
LBP_PORTA_PRESENCA = 3700         # presenca entre os dois jogos (UDP; amigo -> host), T-160
LBP_HOST_KEY = ("online", "host_ip")


def lbp_host_ok(ip):
    """So destino local (o runtime tambem so aceita esses): 127.x, 10.x, 172.16-31.x, 192.168.x e o 26.x do Radmin."""
    if not core.valid_lan_ip(ip):
        return False
    a = ipaddress.ip_address(ip.strip())
    return a.is_loopback or a.is_private or a in ipaddress.ip_network("26.0.0.0/8")


def ip_local_para(ip):
    """IPv4 deste PC na rede do host (UDP connect: so escolhe a rota, nao manda pacote). '' sem rota."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((ip, 9))
            return s.getsockname()[0]
    except OSError:
        return ""


def lbp_ip_local(ip_host):
    """O IP em que o jogo pode abrir as portas (PS3_NET_LAN_IP). Sem ele o jogo escuta em TODAS as interfaces (0.0.0.0).
    So serve um IP da mesma rede do host (Radmin 26.x com host 26.x; loopback com loopback). ValueError com a frase da tela."""
    loc = ip_local_para(ip_host)
    radmin, aloc = ipaddress.ip_network("26.0.0.0/8"), None
    try:
        aloc = ipaddress.ip_address(loc)
    except ValueError:
        pass
    host = ipaddress.ip_address(ip_host)
    ok = aloc is not None and not aloc.is_unspecified and (aloc.is_loopback == host.is_loopback) and         ((aloc in radmin) == (host in radmin))
    if not ok:
        raise ValueError("Este PC não está na rede do host: abra o Radmin VPN, entre na mesma rede e tente de novo.")
    return loc


def lbp_env(ip_host, apelido, porta=LBP_PORTA_PADRAO, salas=LBP_PORTA_SALAS, entrar_no_jogo_de=""):
    """Variaveis do jogo para o online do LBP (cliente). Levanta ValueError com a frase para a tela.

    entrar_no_jogo_de (T-160): apelido do HOST em cujo jogo a pessoa quer entrar. A presenca vai ao host (UDP 3700 no IP
    do host) e, quando o host aparece na lista de amigos do jogo, o runtime faz o JoinFriend do menu Friends
    (LBP_JOIN_FRIEND); o host ve 'wishes to join you' e aperta Allow join. Sem amigo, o jogo escuta a presenca na 3700.
    (O PS3_ONLINE_JOIN antigo mandava o evento 5, que o LBP1 ignora.)
    """
    ip = (ip_host or "").strip()
    if not core.valid_nick(apelido):
        raise ValueError("Apelido inválido: use de 3 a 16 letras, números, - ou _, começando por letra.")
    if not lbp_host_ok(ip):
        raise ValueError("IP do host inválido: use o IP do host no Radmin (26.x.x.x), também no PC do próprio host.")
    amigo = (entrar_no_jogo_de or "").strip()
    if amigo and not core.valid_nick(amigo):
        raise ValueError("Apelido do amigo inválido: use de 3 a 16 letras, números, - ou _, começando por letra.")
    if amigo and amigo.lower() == apelido.lower():
        raise ValueError("O apelido do amigo tem de ser diferente do seu.")
    env = {"PS3_NET_ONLINE": "1", "PS3_NP_LOCAL": "1", "PS3_NP_TICKET": "xi5", "PS3_NP_ONLINE_ID": apelido,
           "PS3_HTTP_MAP": f"*={ip}:{int(porta)}", "PSNR_SERVER": f"{ip}:{int(salas)}"}
    env["PS3_NET_LAN_IP"] = lbp_ip_local(ip)         # as portas do jogo (P2P 3658, presenca) so nesse IP, nunca 0.0.0.0
    env["PS3_ONLINE_FRIENDS"] = "1"                  # presenca inicial: o jogo passa a ler a lista de amigos
    if amigo:
        env["PS3_NP_PRESENCE_TO"] = f"{ip}:{LBP_PORTA_PRESENCA}"
        env["LBP_JOIN_FRIEND"] = amigo
    else:
        env["PS3_NP_PRESENCE_PORT"] = str(LBP_PORTA_PRESENCA)
    return env


def _conta_lembrada(arq, linha):
    """True se esta conta ja foi criada (ou vista) neste host por este PC. arq = None: sem memoria."""
    try:
        return linha in arq.read_text(encoding="utf-8").splitlines() if arq else False
    except (OSError, UnicodeError):
        return False


def _lembra_conta(arq, linha):
    if not arq or _conta_lembrada(arq, linha):
        return
    try:
        core.guard_real_user_write(arq)
        arq.parent.mkdir(parents=True, exist_ok=True)
        with open(arq, "a", encoding="utf-8") as f:
            f.write(linha + "\n")
    except OSError:
        pass                                             # sem a memoria, so o 429 volta a travar


class OnlineErro(ValueError):
    """Frase com valor dentro: a tela traduz o molde e so depois poe o valor (T-236)."""
    def __init__(self, molde, **campos):
        super().__init__(molde.format(**campos))
        self.molde, self.campos = molde, campos


def texto_erro(e, t=lambda s: s):
    return t(e.molde).format(**e.campos) if isinstance(e, OnlineErro) else t(str(e))


# T-266 (codigos reais do Refresh, lbp-online 02/12): 200 nova; 403 "already taken" = ja existe; 400 ApiValidationError =
# nome invalido (3 a 16 alfanumericos, - e _) ou e-mail invalido (nao-ASCII); 429 sem corpo = limite por tempo (> 1 min).
APELIDO_REGRA = "Apelido inválido: use de 3 a 16 letras, números, - ou _, começando por letra."


def lbp_register(ip_host, apelido, porta=LBP_PORTA_PADRAO, opener=None, timeout=8, lembrar=None):
    """Cria a conta do apelido no Refresh do host. Devolve 'criada' ou 'existe'; levanta ValueError com a frase para a tela
    (host fora do ar, recusa). A senha e aleatoria e nao fica guardada: o jogo entra pelo nome (o host roda o Refresh
    com PermitAllLogins e sem verificar ticket), a senha so serviria para o site do Refresh."""
    import hashlib
    import json
    import secrets
    import urllib.error
    import urllib.request
    # lembrar = arquivo (Path) com as contas que este PC ja criou (ip|apelido; sem senha). O Refresh limita os cadastros por
    # tempo (429): quem ja entrou neste host com este apelido segue; quem nao entrou ve a frase de esperar.
    if not core.valid_nick(apelido):                    # T-266: o Refresh recusa (400) e o e-mail so aceita ASCII
        raise ValueError(APELIDO_REGRA)
    linha = f"{ip_host.strip()}:{int(porta)}|{apelido.lower()}"
    opener = opener or urllib.request.urlopen
    senha = secrets.token_urlsafe(18)
    corpo = json.dumps({"username": apelido, "emailAddress": apelido.lower() + "@lan.invalid",
                        "passwordSha512": hashlib.sha512(senha.encode()).hexdigest()}).encode()
    req = urllib.request.Request(f"http://{ip_host.strip()}:{int(porta)}/api/v3/register", data=corpo, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "LBPPort-Launcher"})
    try:
        with opener(req, timeout=timeout) as r:
            r.read(4096)
        _lembra_conta(lembrar, linha)
        return "criada"
    except urllib.error.HTTPError as e:
        try:
            txt = e.read(4096).decode("utf-8", "replace").lower()
        except Exception:
            txt = ""
        if any(w in txt for w in ("taken", "exist", "already", "in use")):
            _lembra_conta(lembrar, linha)
            return "existe"
        if e.code == 400 and "username" in txt:        # T-266: ApiValidationError do nome (codigo real do Refresh)
            raise ValueError(APELIDO_REGRA)
        if e.code == 429:
            if _conta_lembrada(lembrar, linha):
                return "existe"
            raise ValueError("O servidor do host está limitando os pedidos de conta. Espere alguns minutos e tente de novo.")
        raise OnlineErro("O servidor do host recusou a conta '{apelido}' (código {codigo}). Tente outro apelido.",
                         apelido=apelido, codigo=e.code)
    except (OSError, urllib.error.URLError):
        raise OnlineErro("Não consegui falar com o servidor do host em {host}. Confira se o host "
                         "está com o servidor ligado e se os dois estão no mesmo grupo do Radmin VPN.",
                         host=f"{ip_host.strip()}:{int(porta)}")


# T-275 (teste VM x PC, 02/12 11:43): o Refresh guarda o apelido com a grafia de quem criou a conta ("Ps3Player") e o
# JoinFriend do jogo compara com strncmp: o amigo que digita "PS3Player" espera para sempre. GET /api/v3/rooms lista quem
# esta no jogo com a grafia exata; o launcher do amigo procura ali sem diferenciar maiusculas e passa ao jogo a grafia real.
M_HOST_FORA_DO_JOGO = ("O host '{apelido}' ainda não entrou no jogo (o servidor dele não o vê). Peça para ele abrir o "
                       "jogo e chegar ao Pod, e tente de novo.")


def lbp_jogadores(ip_host, porta=LBP_PORTA_PADRAO, opener=None, timeout=5):
    """Apelidos de quem esta no jogo agora, com a grafia do servidor (salas do Refresh do host)."""
    import json
    import urllib.error
    import urllib.request
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(f"http://{ip_host.strip()}:{int(porta)}/api/v3/rooms",
                                 headers={"User-Agent": "LBPPort-Launcher"})
    try:
        with opener(req, timeout=timeout) as r:
            d = json.loads(r.read(1 << 20).decode("utf-8", "replace"))
    except (OSError, urllib.error.URLError, ValueError):
        raise OnlineErro("Não consegui falar com o servidor do host em {host}. Confira se o host "
                         "está com o servidor ligado e se os dois estão no mesmo grupo do Radmin VPN.",
                         host=f"{ip_host.strip()}:{int(porta)}")
    nomes = []
    for sala in (d.get("data") or []) if isinstance(d, dict) else []:
        for p in (sala.get("playerIds") or []) if isinstance(sala, dict) else []:
            n = p.get("username") if isinstance(p, dict) else None
            if isinstance(n, str) and n and n not in nomes:
                nomes.append(n)
    return nomes


def lbp_apelido_real(ip_host, apelido, porta=LBP_PORTA_PADRAO, opener=None, timeout=5):
    """A grafia do apelido do host como o servidor o ve (sem diferenciar maiusculas). OnlineErro se ele nao esta no jogo."""
    nomes = lbp_jogadores(ip_host, porta, opener, timeout)
    iguais = [n for n in nomes if n.lower() == apelido.strip().lower()]
    if apelido.strip() in iguais:
        return apelido.strip()
    if iguais:
        return iguais[0]
    raise OnlineErro(M_HOST_FORA_DO_JOGO, apelido=apelido.strip())


def status_text(t=lambda s: s):
    return t("Os dois PCs no mesmo grupo do Radmin VPN. O host liga o servidor no PC dele; aqui, digite o IP do host no "
             "Radmin (26.x.x.x) e o seu apelido. Os dois precisam do mesmo jogo (01.30) e da mesma versão deste launcher.")
