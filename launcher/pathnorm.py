"""T-538: nomes de arquivo como o Windows os enxerga. Usado pelo atualizador (apply_zip) e serve ao instalador de DLC.

O Windows trata 'A.PY', 'a.py', 'a.py.' e 'a.py ' como o MESMO arquivo, nao aceita ':' (fluxo alternativo NTFS,
'a.py::$DATA') e reserva nomes de dispositivo (CON, NUL, COM1...). Um zip pode ter duas entradas que parecem diferentes
para o Python e caem no mesmo destino: a segunda sobrepoe a primeira no meio da troca."""
import re
from pathlib import PurePosixPath

_RESERVED = re.compile(r"^(con|prn|aux|nul|conin\$|conout\$|com[0-9\u00b9\u00b2\u00b3]|lpt[0-9\u00b9\u00b2\u00b3])(\..*)?$", re.I)
_BAD_CHARS = set('<>:"|?*') | {chr(c) for c in range(32)}


def bad_part(part):
    """Motivo (texto) se 'part' nao pode ser um nome de arquivo no Windows; None se esta bem."""
    if any(c in _BAD_CHARS for c in part):
        return "caractere proibido no Windows (':' e outros)"
    stem = part.rstrip(". ")
    if not stem and part not in (".", ""):
        return "nome so de pontos/espacos"
    if _RESERVED.match(stem):
        return "nome reservado do Windows"
    return None


def norm_key(rel):
    """Chave de comparacao de um caminho relativo: separadores '/', sem ponto/espaco no fim de cada parte, minusculas."""
    parts = [p.rstrip(". ").casefold() for p in PurePosixPath(str(rel).replace("\\", "/")).parts]
    return "/".join(parts)


def find_conflicts(rels_files, rels_dirs=()):
    """Primeiro conflito entre os destinos: dois iguais depois de normalizar, ou um arquivo que tambem e pasta de outro.
    Devolve (a, b) com os nomes originais, ou None."""
    seen = {}
    for rel in rels_files:
        k = norm_key(rel)
        if k in seen:
            return seen[k], rel
        seen[k] = rel
    prefixes = {}
    for rel in list(rels_files) + list(rels_dirs):
        parts = norm_key(rel).split("/")
        for i in range(1, len(parts)):
            prefixes.setdefault("/".join(parts[:i]), rel)
    dirs = {norm_key(d): d for d in rels_dirs}
    for rel in rels_files:
        k = norm_key(rel)
        if k in prefixes:
            return rel, prefixes[k]
        if k in dirs:
            return rel, dirs[k]
    return None
