"""Salas pelo servidor de salas (T-621, frente C): o launcher lista as salas do servidor (online/salas/servidor.py).

Com '[online] servidor_salas' preenchido (ex.: 127.0.0.1:8795) a pagina Online mostra as salas do SERVIDOR em vez de
procurar na rede (lan_rooms.py); Criar sala e Entrar abrem o jogo com PORT_SALAS + PORT_SALA, e o proprio jogo
(salas.cpp) cria/entra e troca os enderecos. Vazio = tudo como antes (LAN/Radmin).
O servidor so lista e troca enderecos: nenhum pacote do jogo passa por ele. Prototipo: so servidor local por enquanto.
A mao: python launcher/salas_cliente.py 127.0.0.1:8795
"""
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

VERSAO = "1.12"                    # o jogo anuncia PORT_SALA_VERSAO (padrao 1.12): so salas da mesma versao aparecem
TIMEOUT_S = 3.0
USER_AGENT = "LBPPort-salas/1"   # a Cloudflare da 403 (erro 1010) ao User-Agent padrao do Python-urllib; o jogo usa este


def valid_server(txt):
    """'host:porta' (host = IPv4 ou nome simples, porta 1-65535). True/False, nunca levanta excecao."""
    txt = (txt or "").strip()
    if is_worker(txt):
        return True
    m = re.fullmatch(r"([A-Za-z0-9.-]{1,63}):([0-9]{1,5})", txt)
    return bool(m) and 1 <= int(m.group(2)) <= 65535


def is_worker(server):
    """Servidor do Worker da Cloudflare (*.workers.dev, com ou sem :porta): vai por https. O resto (host:porta local/LAN) e http."""
    host = re.sub(r":[0-9]{1,5}$", "", (server or "").strip()).lower()
    return bool(re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.workers\.dev", host))


def room_name(nick):
    """Nome da sala criada pelo launcher: o apelido (o jogo entra pelo nome; 1 a 32 letras, sem TAB)."""
    return (nick or "").strip()[:32]


def env(server, modo, nome):
    """Variaveis do jogo para criar ('criar') ou entrar ('entrar') na sala 'nome' pelo servidor. ValueError se errado."""
    server, nome = (server or "").strip(), (nome or "").strip()
    if not valid_server(server):
        raise ValueError("Servidor de salas inválido (use host:porta, ex.: 127.0.0.1:8795).")
    if modo not in ("criar", "entrar") or not nome or "\t" in nome or len(nome) > 32:
        raise ValueError("Nome de sala inválido.")
    return {"PORT_SALAS": server, "PORT_SALA": f"{modo}:{nome}", "PORT_SALA_VERSAO": VERSAO}


def online_env(nick, meu_ip="", amigo_ip="", auto="", server="", sala=None):
    """Variaveis do botao online do launcher (Launcher.play_online): as do online.env e, com sala=('criar'|'entrar', nome),
    as do servidor de salas. ValueError se algo estiver errado. O teste da T-621 abre os 2 jogos com esta mesma funcao."""
    import online
    out = online.env(nick, meu_ip, amigo_ip, auto=auto)
    if sala:
        out.update(env(server, *sala))
    return out


def list_rooms(server, versao=VERSAO, timeout=TIMEOUT_S):
    """Salas abertas no servidor: [{'id', 'name', 'ip', 'players', 'max', 'versao'}]. OSError/ValueError se falhar."""
    server = server.strip()
    url = "%s://%s/salas?v=%s" % ("https" if is_worker(server) else "http", server, urllib.parse.quote(versao))
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise ValueError("servidor respondeu %d" % r.status)
        body = r.read().decode("utf-8", "replace")
    out = []
    for line in body.splitlines():
        f = line.split("\t")
        if len(f) < 6:
            continue
        try:
            out.append({"id": f[0], "name": f[1], "ip": f[2], "players": int(f[3]), "max": int(f[4]), "versao": f[5]})
        except ValueError:
            continue
    return out


def close_room(server, room_id, owner_key, timeout=TIMEOUT_S):
    """T-849: fecha somente com a chave devolvida por /criar. False = já não existe (404).
    Erro de autenticação/conexão é propagado; não registrar a chave nem tentar apagar por nome."""
    server = server.strip()
    if not valid_server(server) or not room_id or not str(room_id).strip() or not owner_key:
        raise ValueError("servidor, id e chave da sala são obrigatórios")
    query = urllib.parse.urlencode({"id": room_id, "chave": owner_key})
    req = urllib.request.Request("%s://%s/fechar?%s" % ("https" if is_worker(server) else "http", server, query),
                                 headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if response.status != 200:
                raise ValueError("servidor respondeu %d" % response.status)
            return True
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise


class ServerRoomFinder:
    """Mesma cara do lan_rooms.RoomFinder (start/stop/rooms/error) para a pagina Online: pergunta ao servidor a cada 2 s.
    error = texto do ultimo erro (servidor fora do ar) ou None; a lista some quando o servidor nao responde."""

    def __init__(self, server, period_s=2.0, versao=VERSAO):
        self.server, self.period_s, self.versao = server, period_s, versao
        self.error = None
        self._rooms = []
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        return self

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.is_set():
            try:
                rooms, err = list_rooms(self.server, self.versao), None
            except (OSError, ValueError) as e:
                rooms, err = [], str(getattr(e, "reason", None) or e)
            with self._lock:
                self._rooms, self.server_error = rooms, err
            self._stop.wait(self.period_s)

    def rooms(self):
        with self._lock:
            return list(self._rooms)

    @property
    def offline(self):
        """Texto do erro de conexao com o servidor (a lista fica vazia) ou None."""
        return getattr(self, "server_error", None)


if __name__ == "__main__":
    import sys
    for s in list_rooms(sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1:8795"):
        print("%(id)s\t%(name)s\t%(players)d/%(max)d\t%(ip)s\t%(versao)s" % s)
