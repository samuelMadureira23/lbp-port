"""Manda o log do online, ao vivo, para o servidor de pacotes da rede local (modo de desenvolvimento, 30/10).

So liga com [atualizacao] servidor configurado no port_settings.ini: desligado por padrao, a versao publica nunca manda
nada. Enquanto o jogo roda, a cada poucos segundos o que entrou de novo em user\\logs\\online.log vai por POST para
<servidor>/log (o mesmo servidor de pacotes, que so aceita os IPs liberados). No PC do servidor ele recusa (403) e o
envio para sozinho. Falha de rede nao atrapalha o jogo: tenta de novo no proximo ciclo.
"""
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import updater

CHUNK_MAX = 4 << 20          # por envio
TOTAL_MAX = 400 << 20        # por partida (o servidor tambem limita)


def pc_name():
    return re.sub(r"[^A-Za-z0-9_-]", "", socket.gethostname())[:32] or "pc"


def send_new(path, ofs, url, pc, sessao, opener=urllib.request.urlopen, timeout=15):
    """Manda o que ha no arquivo a partir de ofs. Devolve (novo_ofs, estado): 'ok', 'nada', 'erro' ou 'recusado'."""
    try:
        with open(path, "rb") as f:
            f.seek(ofs)
            data = f.read(CHUNK_MAX)
    except OSError:
        return ofs, "erro"
    if not data:
        return ofs, "nada"
    q = urllib.parse.urlencode({"pc": pc, "sessao": sessao, "ofs": ofs})
    req = urllib.request.Request(f"{url}/log?{q}", data=data, method="POST",
                                 headers={"Content-Type": "application/octet-stream"})
    try:
        with opener(req, timeout=timeout) as r:
            r.read()
        return ofs + len(data), "ok"
    except urllib.error.HTTPError as e:
        if e.code == 409:                       # servidor tem outro tamanho: segue o dele
            try:
                return int(e.read().decode().strip()), "erro"
            except (ValueError, OSError):
                return ofs, "erro"
        return ofs, "recusado" if e.code in (403, 404, 405, 501) else "erro"
    except (urllib.error.URLError, OSError, ValueError):
        return ofs, "erro"


def follow(path, proc, url, pc, sessao, interval=3.0, opener=urllib.request.urlopen, sleep=time.sleep):
    """Laco do envio: segue o arquivo ate o jogo fechar (e manda o resto). Devolve quantos bytes foram."""
    ofs = 0
    while True:
        alive = proc is None or proc.poll() is None
        while ofs < TOTAL_MAX:                      # esvazia o que ja esta no arquivo (varios pedacos se precisar)
            ofs, st = send_new(path, ofs, url, pc, sessao, opener)
            if st == "recusado":
                return ofs
            if st != "ok":
                break
        if not alive or ofs >= TOTAL_MAX:
            return ofs
        sleep(interval)


def start(path, proc, url=None, interval=3.0):
    """Liga o envio numa thread (nao-daemon: fechar o launcher nao corta o fim do log). Sem servidor da rede local
    configurado (o padrao), nao faz nada e devolve None."""
    url = url or updater.lan_server()
    if not url:
        return None
    url = url.rstrip("/")
    th = threading.Thread(target=follow, args=(path, proc, url, pc_name(), time.strftime("%Y%m%d_%H%M%S"), interval),
                          name="logsend")
    th.start()
    return th
