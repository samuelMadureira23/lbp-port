/* "Abrir Launcher.exe" (T-283): abre o launcher do port sem .bat e sem janela de console.
 * Acha um Python 3 com tkinter e roda <pythonw> launcher\launcher.py na pasta do proprio exe. Onde procura (T-387; cada passo
 * e cada candidato vai para o log):
 *   1. %LOCALAPPDATA%\Programs\Python\Python3*  (python.org por usuario, a mais nova primeiro, como o "py -3" do .bat);
 *   2. o registro: HKCU e HKLM \Software\Python\PythonCore\3.*\InstallPath, nas visoes de 64 e de 32 bits (WOW6432Node);
 *   3. "Arquivos de Programas" (e x86) e a raiz do disco do sistema (C:\Python3*);
 *   4. o pythonw do PATH (inclusive o da Microsoft Store, que so vale se "python -c import tkinter" rodar);
 *   5. o "py -3" (py.exe), pedindo o sys.executable com o tkinter importado.
 * O Tk dos passos 1-3 e conferido pelos arquivos (DLLs\_tkinter.pyd + tcl\tcl*\init.tcl), sem rodar nada (rapido; o .venv dos
 * agentes, sem Tcl/Tk, fica de fora). Se nada serve: OFERECE instalar o Python oficial pelo winget (Python.Python.3.12,
 * --scope user, que ja traz Tcl/Tk), dizendo o que sera instalado, de onde e o tamanho, e so com o "Sim" do usuario; o progresso
 * e a propria janela do winget; no fim procura de novo (pelo registro, sem depender do PATH velho deste processo) e abre o
 * Launcher. Sem winget: oferece abrir a pagina do python.org. Nada e baixado ou instalado sem a confirmacao.
 * Para teste (so log, sem dialogo e sem instalar): "/buscar" (procura e sai com 0 = achou, 1 = nao achou) e "/simular-instalar"
 * (diz no log o que seria oferecido e sai com 0). Compila com o MSVC local: launcher\stub\build_stub.bat (o icone vem do jogo
 * do usuario, user\lbp.ico, e o exe fica fora do git). Log: user\logs\launcher_exe.log (a pasta e criada se faltar). */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shlwapi.h>
#include <shellapi.h>
#include <stdio.h>
#include <stdarg.h>
#include <stdlib.h>
#include <bcrypt.h>
#include <urlmon.h>
#pragma comment(lib, "bcrypt.lib")
#pragma comment(lib, "urlmon.lib")

/* Versao publica (21/10: o pacote do GitHub leva .exe, nao .bat). O mesmo fonte gera os dois exes:
 *   "Abrir Launcher.exe"  = padrao (pythonw + launcher\launcher.py, sem console);
 *   "Jogar LBP.exe" = /DSTUB_JOGAR (python.exe com console + launcher\jogar_direto.py --pause-on-error, que mostra
 *                           o progresso dos shaders e espera Enter se der erro, como o "pause" do .bat). */
#ifdef STUB_JOGAR
#define STUB_SCRIPT L"jogar_direto.py"
#define STUB_ARGS   L" --pause-on-error"
#else
#define STUB_SCRIPT L"launcher.py"
#define STUB_ARGS   L""
#endif

#define PY_WINGET_ID L"Python.Python.3.12"
/* T-161 (LBP1 27/11: "o usuario nao abre nem instala outro programa"): sem winget. O instalador OFICIAL do
 * python.org, conferido pelo SHA-256 fixado aqui (o mesmo arquivo assinado pela Python Software Foundation, conferido em
 * 27/11), instalado em modo /passive SO PARA O USUARIO em %LOCALAPPDATA%\LBPPort\Python (sem admin, sem PATH, sem
 * associar arquivos), com Tcl/Tk (o Launcher precisa). O winget vira plano B. */
#define PY_VER       L"3.12.10"
#define PY_URL       L"https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
#define PY_SHA256    "67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb"
#define PY_SIZE      26964224
#define PY_SITE_URL  L"https://www.python.org/downloads/windows/"

static wchar_t g_dir[MAX_PATH];
static FILE *g_log;

static void logf_(const wchar_t *fmt, ...)
{
    va_list ap;
    if (!g_log)
        return;
    va_start(ap, fmt);
    vfwprintf(g_log, fmt, ap);
    va_end(ap);
    fputwc(L'\n', g_log);
    fflush(g_log);
}

static void note_log(const wchar_t *what, const wchar_t *path)
{
    logf_(L"%ls: %ls", what, path);
}

static int exists(const wchar_t *p)
{
    return GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES;
}

/* Roda cmd (buffer editavel) sem janela e devolve o codigo de saida (-1 = nao rodou ou estourou o tempo). A saida (UTF-8:
 * o Python e chamado com PYTHONUTF8=1) vai para out (cap bytes, terminada em 0). Nao fica preso: espera ate timeout ms. */
static int run_capture(wchar_t *cmd, char *out, int cap, DWORD timeout)
{
    SECURITY_ATTRIBUTES sa = {sizeof(sa), NULL, TRUE};
    HANDLE rd = NULL, wr = NULL, nul;
    STARTUPINFOW si = {sizeof(si)};
    PROCESS_INFORMATION pi;
    DWORD code = (DWORD)-1, t0 = GetTickCount(), n, total = 0;
    int ran = 0, had_utf8;
    wchar_t old[8];
    if (cap > 0)
        out[0] = 0;
    if (!CreatePipe(&rd, &wr, &sa, 0))
        return -1;
    SetHandleInformation(rd, HANDLE_FLAG_INHERIT, 0);
    nul = CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &sa, OPEN_EXISTING, 0, NULL);
    si.dwFlags = STARTF_USESTDHANDLES | STARTF_USESHOWWINDOW;
    si.wShowWindow = SW_HIDE;
    si.hStdInput = nul;
    si.hStdOutput = wr;
    si.hStdError = wr;
    had_utf8 = GetEnvironmentVariableW(L"PYTHONUTF8", old, 8) > 0;
    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
    ran = CreateProcessW(NULL, cmd, NULL, NULL, TRUE, CREATE_NO_WINDOW, NULL, NULL, &si, &pi);
    if (!had_utf8)
        SetEnvironmentVariableW(L"PYTHONUTF8", NULL);
    CloseHandle(wr);
    if (nul != INVALID_HANDLE_VALUE)
        CloseHandle(nul);
    if (!ran) {
        logf_(L"  nao consegui rodar (erro %lu): %ls", GetLastError(), cmd);
        CloseHandle(rd);
        return -1;
    }
    for (;;) {
        DWORD avail = 0;
        while (PeekNamedPipe(rd, NULL, 0, NULL, &avail, NULL) && avail > 0) {
            char buf[256];
            if (!ReadFile(rd, buf, sizeof(buf), &n, NULL) || n == 0)
                break;
            if (total + n < (DWORD)cap - 1) {
                memcpy(out + total, buf, n);
                total += n;
                out[total] = 0;
            }
        }
        if (WaitForSingleObject(pi.hProcess, 0) == WAIT_OBJECT_0) {
            GetExitCodeProcess(pi.hProcess, &code);
            break;
        }
        if (GetTickCount() - t0 > timeout) {
            logf_(L"  estourou o tempo (%lu ms): %ls", timeout, cmd);
            TerminateProcess(pi.hProcess, 1);
            code = (DWORD)-1;
            break;
        }
        Sleep(25);
    }
    {   /* o que sobrou no pipe */
        DWORD avail = 0;
        while (PeekNamedPipe(rd, NULL, 0, NULL, &avail, NULL) && avail > 0) {
            char buf[256];
            if (!ReadFile(rd, buf, sizeof(buf), &n, NULL) || n == 0)
                break;
            if (total + n < (DWORD)cap - 1) {
                memcpy(out + total, buf, n);
                total += n;
                out[total] = 0;
            }
        }
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    CloseHandle(rd);
    return (int)code;
}

/* tira espacos e quebras de linha do fim e devolve a primeira linha, em wide */
static void first_line_w(const char *s, wchar_t *w, int cap)
{
    char tmp[1024];
    int i = 0;
    while (s[i] && s[i] != '\r' && s[i] != '\n' && i < (int)sizeof(tmp) - 1) { tmp[i] = s[i]; i++; }
    tmp[i] = 0;
    while (i > 0 && (tmp[i - 1] == ' ' || tmp[i - 1] == '\t')) tmp[--i] = 0;
    if (!MultiByteToWideChar(CP_UTF8, 0, tmp, -1, w, cap))
        w[0] = 0;
}

/* <dir>\pythonw.exe com Tk: DLLs\_tkinter.pyd e algum tcl\tcl*\init.tcl */
static int python_ok(const wchar_t *dir, wchar_t *exe)
{
    wchar_t p[MAX_PATH], pat[MAX_PATH];
    WIN32_FIND_DATAW fd;
    HANDLE h;
    int tcl = 0;
    swprintf(p, MAX_PATH, L"%s\\pythonw.exe", dir);
    if (!exists(p)) {
        note_log(L"  sem pythonw.exe", p);
        return 0;
    }
    swprintf(pat, MAX_PATH, L"%s\\DLLs\\_tkinter.pyd", dir);
    if (!exists(pat)) {
        note_log(L"  sem tkinter", p);
        return 0;
    }
    swprintf(pat, MAX_PATH, L"%s\\tcl\\tcl*", dir);
    h = FindFirstFileW(pat, &fd);
    if (h != INVALID_HANDLE_VALUE) {
        do {
            wchar_t init[MAX_PATH];
            swprintf(init, MAX_PATH, L"%s\\tcl\\%s\\init.tcl", dir, fd.cFileName);
            tcl |= exists(init);
        } while (!tcl && FindNextFileW(h, &fd));
        FindClose(h);
    }
    if (!tcl) {
        note_log(L"  sem Tcl", p);
        return 0;
    }
    lstrcpynW(exe, p, MAX_PATH);
    note_log(L"  usando", p);
    return 1;
}

/* Para um Python fora do padrao (Conda, Store, pasta mudada): <dir>\python.exe -c "import tkinter" tem que rodar */
static int python_probe(const wchar_t *dir, wchar_t *exe)
{
    wchar_t pw[MAX_PATH], cmd[2 * MAX_PATH];
    char out[256];
    int rc;
    swprintf(pw, MAX_PATH, L"%s\\pythonw.exe", dir);
    swprintf(cmd, 2 * MAX_PATH, L"\"%s\\python.exe\" -c \"import tkinter; print('tk-ok')\"", dir);
    if (!exists(pw)) {
        note_log(L"  sem pythonw.exe", pw);
        return 0;
    }
    rc = run_capture(cmd, out, sizeof(out), 20000);
    logf_(L"  teste import tkinter em %ls: codigo %d", dir, rc);
    if (rc == 0 && strstr(out, "tk-ok")) {
        lstrcpynW(exe, pw, MAX_PATH);
        note_log(L"  usando", pw);
        return 1;
    }
    return 0;
}

/* a pasta Python3* mais nova dentro de base (Python314 > Python312 > Python311) */
static int newest_in(const wchar_t *base, wchar_t *exe)
{
    wchar_t pat[MAX_PATH], seen[16][MAX_PATH];
    WIN32_FIND_DATAW fd;
    HANDLE h;
    int n = 0, i, j;
    swprintf(pat, MAX_PATH, L"%s\\Python3*", base);
    h = FindFirstFileW(pat, &fd);
    if (h == INVALID_HANDLE_VALUE) {
        note_log(L"  nada em", pat);
        return 0;
    }
    do {
        if ((fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && n < 16)
            lstrcpynW(seen[n++], fd.cFileName, MAX_PATH);
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    for (i = 0; i < n; i++)                            /* da mais nova para a mais velha */
        for (j = i + 1; j < n; j++)
            if (StrCmpLogicalW(seen[j], seen[i]) > 0) {
                wchar_t tmp[MAX_PATH];
                lstrcpynW(tmp, seen[i], MAX_PATH); lstrcpynW(seen[i], seen[j], MAX_PATH); lstrcpynW(seen[j], tmp, MAX_PATH);
            }
    for (i = 0; i < n; i++) {
        wchar_t d[MAX_PATH];
        swprintf(d, MAX_PATH, L"%s\\%s", base, seen[i]);
        note_log(L"  candidato", d);
        if (python_ok(d, exe))
            return 1;
    }
    return 0;
}

static int cmp_desc(const void *a, const void *b)
{
    return StrCmpLogicalW((const wchar_t *)b, (const wchar_t *)a);
}

/* um valor de texto do registro; tira a barra final */
static int reg_text(HKEY k, const wchar_t *name, wchar_t *out, int cap)
{
    DWORD type = 0, bytes = (DWORD)(MAX_PATH * sizeof(wchar_t));
    wchar_t raw[MAX_PATH];
    int len;
    if (cap > MAX_PATH) cap = MAX_PATH;
    if (RegQueryValueExW(k, name, NULL, &type, (BYTE *)raw, &bytes) != ERROR_SUCCESS || (type != REG_SZ && type != REG_EXPAND_SZ))
        return 0;
    raw[MAX_PATH - 1] = 0;
    if (type == REG_EXPAND_SZ) {
        if (!ExpandEnvironmentStringsW(raw, out, cap))
            return 0;
    } else {
        lstrcpynW(out, raw, cap);
    }
    len = lstrlenW(out);
    while (len > 0 && (out[len - 1] == L'\\' || out[len - 1] == L'/'))
        out[--len] = 0;
    return len > 0;
}

/* HKCU/HKLM \Software\Python\PythonCore\<3.x>\InstallPath, na visao de 64 ou de 32 bits; versoes da mais nova para a mais velha */
static int reg_find(HKEY root, REGSAM view, const wchar_t *label, wchar_t *exe)
{
    HKEY k;
    wchar_t names[16][64];
    int n = 0, i;
    DWORD idx;
    if (RegOpenKeyExW(root, L"Software\\Python\\PythonCore", 0, KEY_READ | view, &k) != ERROR_SUCCESS) {
        logf_(L"  registro %ls: sem PythonCore", label);
        return 0;
    }
    for (idx = 0; n < 16; idx++) {
        wchar_t nm[64];
        DWORD len = 64;
        if (RegEnumKeyExW(k, idx, nm, &len, NULL, NULL, NULL, NULL) != ERROR_SUCCESS)
            break;
        if (nm[0] == L'3')
            lstrcpynW(names[n++], nm, 64);
    }
    qsort(names, n, sizeof(names[0]), cmp_desc);
    logf_(L"  registro %ls: %d versao(oes) 3.x", label, n);
    for (i = 0; i < n; i++) {
        wchar_t sub[96], dir[MAX_PATH], ex[MAX_PATH];
        HKEY ik;
        int ok = 0;
        swprintf(sub, 96, L"%s\\InstallPath", names[i]);
        if (RegOpenKeyExW(k, sub, 0, KEY_READ | view, &ik) != ERROR_SUCCESS)
            continue;
        if (reg_text(ik, NULL, dir, MAX_PATH)) {
            logf_(L"  registro %ls %ls: %ls", label, names[i], dir);
            ok = python_ok(dir, exe);
        }
        if (!ok && reg_text(ik, L"WindowedExecutablePath", ex, MAX_PATH)) {
            logf_(L"  registro %ls %ls WindowedExecutablePath: %ls", label, names[i], ex);
            PathRemoveFileSpecW(ex);
            ok = python_ok(ex, exe);
        }
        RegCloseKey(ik);
        if (ok) {
            RegCloseKey(k);
            return 1;
        }
    }
    RegCloseKey(k);
    return 0;
}

static int find_python(wchar_t *exe)
{
    wchar_t p[MAX_PATH], base[MAX_PATH];
    /* 0) T-161: o Python que este programa instalou (%LOCALAPPDATA%\LBPPort\Python) */
    if (GetEnvironmentVariableW(L"LOCALAPPDATA", p, MAX_PATH)) {
        swprintf(base, MAX_PATH, L"%s\\LBPPort\\Python", p);
        note_log(L"procurando em", base);
        if (python_ok(base, exe))
            return 1;
    }
    /* 1) python.org por usuario (o padrao do instalador) */
    if (GetEnvironmentVariableW(L"LOCALAPPDATA", p, MAX_PATH)) {
        swprintf(base, MAX_PATH, L"%s\\Programs\\Python", p);
        note_log(L"procurando em", base);
        if (newest_in(base, exe))
            return 1;
    } else {
        note_log(L"procurando", L"LOCALAPPDATA nao definido");
    }
    /* 2) o registro (instalacoes feitas em outra pasta; as duas visoes de cada raiz) */
    note_log(L"procurando", L"no registro");
    if (reg_find(HKEY_CURRENT_USER, KEY_WOW64_64KEY, L"HKCU/64", exe)) return 1;
    if (reg_find(HKEY_CURRENT_USER, KEY_WOW64_32KEY, L"HKCU/32", exe)) return 1;
    if (reg_find(HKEY_LOCAL_MACHINE, KEY_WOW64_64KEY, L"HKLM/64", exe)) return 1;
    if (reg_find(HKEY_LOCAL_MACHINE, KEY_WOW64_32KEY, L"HKLM/32", exe)) return 1;
    /* 3) python.org para todos os usuarios, e a raiz do disco (C:\Python312) */
    if (GetEnvironmentVariableW(L"ProgramFiles", base, MAX_PATH)) {
        note_log(L"procurando em", base);
        if (newest_in(base, exe))
            return 1;
    }
    if (GetEnvironmentVariableW(L"ProgramFiles(x86)", base, MAX_PATH)) {
        note_log(L"procurando em", base);
        if (newest_in(base, exe))
            return 1;
    }
    if (GetEnvironmentVariableW(L"SystemDrive", base, MAX_PATH)) {
        note_log(L"procurando em", base);
        if (newest_in(base, exe))
            return 1;
    }
    /* 4) pythonw do PATH: arquivos primeiro; se faltar algo (Conda, Store), so vale se "import tkinter" rodar */
    if (SearchPathW(NULL, L"pythonw.exe", NULL, MAX_PATH, p, NULL)) {
        note_log(L"procurando no PATH", p);
        PathRemoveFileSpecW(p);
        if (python_ok(p, exe) || python_probe(p, exe))
            return 1;
    } else {
        note_log(L"procurando no PATH", L"pythonw.exe nao esta no PATH");
    }
    /* 5) o "py -3": o py.exe diz qual Python 3 ele usaria, ja com o tkinter importado */
    if (SearchPathW(NULL, L"py.exe", NULL, MAX_PATH, p, NULL)) {
        wchar_t cmd[2 * MAX_PATH], line[MAX_PATH], pw[MAX_PATH];
        char out[1024];
        int rc;
        note_log(L"procurando com o py -3", p);
        swprintf(cmd, 2 * MAX_PATH, L"\"%s\" -3 -c \"import sys, tkinter; print(sys.executable)\"", p);
        rc = run_capture(cmd, out, sizeof(out), 20000);
        first_line_w(out, line, MAX_PATH);
        logf_(L"  py -3: codigo %d, sys.executable = %ls", rc, line);
        if (rc == 0 && line[0]) {
            lstrcpynW(pw, line, MAX_PATH);
            PathRemoveFileSpecW(pw);
            lstrcatW(pw, L"\\pythonw.exe");
            if (exists(pw)) {
                lstrcpynW(exe, pw, MAX_PATH);
                note_log(L"  usando", pw);
                return 1;
            }
            note_log(L"  sem pythonw.exe", pw);
        }
    } else {
        note_log(L"procurando com o py -3", L"py.exe nao encontrado");
    }
    note_log(L"resultado", L"nenhum Python 3 com tkinter");
    return 0;
}

/* o winget existe e responde? (a Store e o Windows 10 sem o App Installer nao tem) */
static int winget_ok(wchar_t *path)
{
    wchar_t cmd[2 * MAX_PATH];
    char out[256];
    int rc, try_;
    if (!SearchPathW(NULL, L"winget.exe", NULL, MAX_PATH, path, NULL)) {
        wchar_t la[MAX_PATH];
        if (GetEnvironmentVariableW(L"LOCALAPPDATA", la, MAX_PATH))
            swprintf(path, MAX_PATH, L"%s\\Microsoft\\WindowsApps\\winget.exe", la);
        else
            path[0] = 0;
        if (!path[0] || !exists(path)) {
            note_log(L"winget", L"nao encontrado");
            return 0;
        }
    }
    swprintf(cmd, 2 * MAX_PATH, L"\"%s\" --version", path);
    for (try_ = 0; try_ < 3; try_++) {   /* o App Installer as vezes esta se atualizando e responde com erro por alguns segundos */
        rc = run_capture(cmd, out, sizeof(out), 30000);
        logf_(L"winget --version (tentativa %d): codigo %d (0x%08X), saida %hs", try_ + 1, rc, (unsigned)rc, out);
        if (rc == 0 && out[0])
            return 1;
        Sleep(3000);
    }
    return 0;
}

static void open_python_site(void)
{
    note_log(L"abrindo a pagina", PY_SITE_URL);
    ShellExecuteW(NULL, L"open", PY_SITE_URL, NULL, NULL, SW_SHOWNORMAL);
}

/* T-236: o stub roda antes de existir qualquer configuracao: fala a lingua da tela do Windows (portugues ou ingles). */
static int em_pt(void)
{
    return PRIMARYLANGID(GetUserDefaultUILanguage()) == LANG_PORTUGUESE;
}
#define TX(pt, en) (em_pt() ? (pt) : (en))
#define MSG_MANUAL_PT \
    L"Instale o Python 3 pelo python.org (marque \"Add python.exe to PATH\" e deixe \"tcl/tk and IDLE\" marcado) e abra este programa de novo.\n" \
    L"Se o Python já está instalado sem Tcl/Tk: Configurações > Aplicativos > Python > Modificar > Modify, e marque \"tcl/tk and IDLE\"."
#define MSG_MANUAL \
    L"Install Python 3 from python.org (check \"Add python.exe to PATH\" and keep \"tcl/tk and IDLE\" checked), then open this program again.\n" \
    L"If Python is already installed without Tcl/Tk: Settings > Apps > Python > Modify > Modify, and check \"tcl/tk and IDLE\"."

/* SHA-256 de um arquivo (BCrypt do Windows) em hexa minusculo; 0 se nao deu para ler. */
static int sha256_hex(const wchar_t *path, char *hex, LONGLONG *size)
{
    BCRYPT_ALG_HANDLE alg = NULL;
    BCRYPT_HASH_HANDLE h = NULL;
    unsigned char buf[1 << 16], dig[32];
    DWORD got;
    int ok = 0, i;
    HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, 0, NULL);
    *size = 0;
    if (f == INVALID_HANDLE_VALUE)
        return 0;
    if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, NULL, 0) == 0 &&
        BCryptCreateHash(alg, &h, NULL, 0, NULL, 0, 0) == 0) {
        ok = 1;
        while (ReadFile(f, buf, sizeof(buf), &got, NULL) && got) {
            *size += got;
            if (BCryptHashData(h, buf, got, 0) != 0) { ok = 0; break; }
        }
        if (ok && BCryptFinishHash(h, dig, 32, 0) == 0) {
            for (i = 0; i < 32; i++)
                sprintf_s(hex + 2 * i, 3, "%02x", dig[i]);
        } else {
            ok = 0;
        }
    }
    if (h) BCryptDestroyHash(h);
    if (alg) BCryptCloseAlgorithmProvider(alg, 0);
    CloseHandle(f);
    return ok;
}

/* T-161: baixa o instalador oficial, confere e instala em /passive so para o usuario. 1 = rodou ate o fim. */
static int install_official(int so_conferir)
{
    wchar_t tmp[MAX_PATH], exe[MAX_PATH], la[MAX_PATH], target[MAX_PATH], cmd[4 * MAX_PATH];
    char hex[65] = {0};
    LONGLONG size = 0;
    HRESULT hr;
    DWORD code = (DWORD)-1;
    STARTUPINFOW si = {sizeof(si)};
    PROCESS_INFORMATION pi;
    if (!GetEnvironmentVariableW(L"LOCALAPPDATA", la, MAX_PATH) || !GetTempPathW(MAX_PATH, tmp))
        return 0;
    swprintf(exe, MAX_PATH, L"%spython-%s-amd64.exe", tmp, PY_VER);
    swprintf(target, MAX_PATH, L"%s\\LBPPort\\Python", la);
    note_log(L"baixando", PY_URL);
    hr = URLDownloadToFileW(NULL, PY_URL, exe, 0, NULL);
    if (FAILED(hr)) {
        logf_(L"download falhou (0x%08lX)", (unsigned long)hr);
        return 0;
    }
    if (!sha256_hex(exe, hex, &size) || size != PY_SIZE || strcmp(hex, PY_SHA256) != 0) {
        logf_(L"instalador nao confere: %lld bytes, sha256 %hs (esperado %d bytes, %hs)", size, hex, PY_SIZE, PY_SHA256);
        DeleteFileW(exe);
        return 0;
    }
    note_log(L"instalador conferido (SHA-256)", exe);
    if (so_conferir) {                 /* teste: baixa e confere, sem instalar nada */
        DeleteFileW(exe);
        return 1;
    }
    swprintf(cmd, 4 * MAX_PATH, L"\"%s\" /passive InstallAllUsers=0 TargetDir=\"%s\" Include_launcher=0 Include_test=0 "
             L"Include_doc=0 Include_dev=0 Include_tcltk=1 Include_pip=1 PrependPath=0 AssociateFiles=0 Shortcuts=0", exe, target);
    note_log(L"rodando", cmd);
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) {
        logf_(L"nao consegui rodar o instalador (erro %lu)", GetLastError());
        DeleteFileW(exe);
        return 0;
    }
    WaitForSingleObject(pi.hProcess, 20 * 60 * 1000);
    GetExitCodeProcess(pi.hProcess, &code);
    logf_(L"instalador do Python terminou: codigo %lu", code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    DeleteFileW(exe);
    return code == 0 || code == 3010;
}

/* Sem Python: oferece instalar. Devolve 1 se instalou (e o chamador procura de novo). Com sim=0 nao mostra nada nem instala. */
static int offer_install(int simular)
{
    {   /* T-161: 1o o instalador oficial direto (sem winget), com UMA confirmacao */
        int a;
        note_log(L"oferta", L"instalar o Python oficial " PY_VER L" (python.org, SHA-256 fixado) so para este usuario");
        if (simular)
            return 0;
        a = MessageBoxW(NULL, TX(L"Para abrir o Launcher falta o Python 3 (com Tcl/Tk).\n\n"
                        L"  • O que: Python " PY_VER L" oficial (python.org), conferido pelo SHA-256\n"
                        L"  • Onde: só para o seu usuário, em %LOCALAPPDATA%\\LBPPort\\Python (sem administrador)\n"
                        L"  • Tamanho: ~26 MB para baixar, ~100 MB no disco\n"
                        L"  • Ao continuar você aceita a licença do Python (PSF)\n\n"
                        L"Uma barra de progresso aparece; no fim o Launcher abre sozinho.\n\nInstalar agora?",
                        L"The Launcher needs Python 3 (with Tcl/Tk).\n\n"
                        L"  • What: official Python " PY_VER L" (python.org), checked by its SHA-256\n"
                        L"  • Where: for your user only, in %LOCALAPPDATA%\\LBPPort\\Python (no administrator)\n"
                        L"  • Size: ~26 MB to download, ~100 MB on disk\n"
                        L"  • By continuing you accept the Python license (PSF)\n\n"
                        L"A progress bar appears; at the end the Launcher opens by itself.\n\nInstall now?"),
                        L"LBP Launcher", MB_YESNO | MB_ICONQUESTION);
        logf_(L"resposta: %ls", a == IDYES ? L"sim" : L"nao");
        if (a != IDYES)
            return 0;
        if (install_official(0))
            return 1;
        logf_(L"instalador oficial falhou; plano B: winget");
    }
    wchar_t wg[MAX_PATH], cmd[3 * MAX_PATH];
    DWORD code = (DWORD)-1;
    int has = winget_ok(wg), ans;
    STARTUPINFOW si = {sizeof(si)};
    PROCESS_INFORMATION pi;
    if (!has) {
        note_log(L"oferta", L"sem winget: so a pagina do python.org");
        if (simular)
            return 0;
        ans = MessageBoxW(NULL, TX(L"Não achei o Python 3 com Tcl/Tk, e este PC não tem o winget (o instalador de pacotes do Windows).\n\n"
                          L"Abrir a página do python.org agora? Baixe o instalador do Python 3, marque \"Add python.exe to PATH\" "
                          L"e deixe \"tcl/tk and IDLE\" marcado; depois abra este programa de novo.",
                          L"Python 3 with tkinter was not found, and this PC does not have winget (the Windows package installer).\n\n"
                          L"Open the python.org page now? Download the Python 3 installer, check \"Add python.exe to PATH\" "
                          L"and keep \"tcl/tk and IDLE\" checked; then open this program again."),
                          L"LBP Launcher", MB_YESNO | MB_ICONQUESTION);
        logf_(L"resposta: %ls", ans == IDYES ? L"sim, abrir o site" : L"nao");
        if (ans == IDYES)
            open_python_site();
        return 0;
    }
    note_log(L"oferta", L"instalar " PY_WINGET_ID L" pelo winget (--scope user)");
    if (simular)
        return 0;
    ans = MessageBoxW(NULL, TX(L"Não achei o Python 3 com Tcl/Tk (o Launcher precisa dele).\n\n"
                      L"Dá para instalar agora:\n"
                      L"  • O que: Python 3.12, com Tcl/Tk (pacote " PY_WINGET_ID L")\n"
                      L"  • De onde: a fonte oficial do winget (o instalador de pacotes do Windows)\n"
                      L"  • Tamanho: cerca de 30 MB para baixar e 100 MB no disco (aproximado)\n"
                      L"  • Só para o seu usuário: sem administrador\n"
                      L"  • Ao continuar você aceita as licenças do Python e do winget\n\n"
                      L"Uma janela mostra o progresso. No fim, o Launcher abre sozinho.\n\nInstalar agora?",
                      L"Python 3 with tkinter was not found (the Launcher needs it).\n\n"
                      L"It can be installed now:\n"
                      L"  • What: Python 3.12, with Tcl/Tk (package " PY_WINGET_ID L")\n"
                      L"  • From: the official winget source (the Windows package installer)\n"
                      L"  • Size: about 30 MB to download and 100 MB on disk (approximate)\n"
                      L"  • For your user only: no administrator needed\n"
                      L"  • By continuing you accept the Python and winget license terms\n\n"
                      L"A window shows the progress. When it finishes, the Launcher opens by itself.\n\nInstall now?"),
                      L"LBP Launcher", MB_YESNO | MB_ICONQUESTION);
    logf_(L"resposta: %ls", ans == IDYES ? L"sim, instalar" : L"nao");
    if (ans != IDYES) {
        MessageBoxW(NULL, TX(L"Certo, nada foi instalado.\n\n" MSG_MANUAL_PT, L"OK, nothing was installed.\n\n" MSG_MANUAL), L"LBP Launcher", MB_ICONINFORMATION);
        return 0;
    }
    /* o winget e um programa de console: sem console no pai ele abre a propria janela, que e o progresso */
    swprintf(cmd, 3 * MAX_PATH, L"\"%s\" install --id " PY_WINGET_ID L" --exact --source winget --scope user --silent "
             L"--accept-package-agreements --accept-source-agreements", wg);
    note_log(L"rodando", cmd);
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, CREATE_NEW_CONSOLE, NULL, NULL, &si, &pi)) {
        logf_(L"nao consegui rodar o winget (erro %lu)", GetLastError());
        MessageBoxW(NULL, TX(L"Não consegui abrir o winget.\n\n" MSG_MANUAL_PT, L"Could not start winget.\n\n" MSG_MANUAL), L"LBP Launcher", MB_ICONERROR);
        return 0;
    }
    WaitForSingleObject(pi.hProcess, 30 * 60 * 1000);
    GetExitCodeProcess(pi.hProcess, &code);
    logf_(L"winget terminou: codigo %lu (0x%08lX)", code, code);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 1;
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, LPWSTR cmdline, int show)
{
    wchar_t py[MAX_PATH], script[MAX_PATH], line[3 * MAX_PATH];
    STARTUPINFOW si = {sizeof(si)};
    PROCESS_INFORMATION pi;
    int so_buscar, so_simular, achou;
    (void)inst; (void)prev; (void)show;
    so_buscar = cmdline && wcsstr(cmdline, L"/buscar") != NULL;
    so_simular = cmdline && wcsstr(cmdline, L"/simular-instalar") != NULL;
    if (cmdline && wcsstr(cmdline, L"/testar-download") != NULL) {   /* T-161: baixa e confere o instalador, sem instalar */
        GetModuleFileNameW(NULL, g_dir, MAX_PATH);
        PathRemoveFileSpecW(g_dir);
        return install_official(1) ? 0 : 1;
    }
    GetModuleFileNameW(NULL, g_dir, MAX_PATH);
    PathRemoveFileSpecW(g_dir);
    {
        wchar_t lp[MAX_PATH];
        SYSTEMTIME t;
        swprintf(lp, MAX_PATH, L"%s\\user", g_dir);
        CreateDirectoryW(lp, NULL);
        swprintf(lp, MAX_PATH, L"%s\\user\\logs", g_dir);
        CreateDirectoryW(lp, NULL);
        if (exists(lp)) {
            lstrcatW(lp, L"\\launcher_exe.log");
            _wfopen_s(&g_log, lp, L"w, ccs=UTF-8");
        }
        GetLocalTime(&t);
        logf_(L"%04d-%02d-%02d %02d:%02d:%02d  %ls  (pasta %ls)", t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute, t.wSecond,
              STUB_SCRIPT, g_dir);
    }
    swprintf(script, MAX_PATH, L"%s\\launcher\\%s", g_dir, STUB_SCRIPT);
    if (!exists(script)) {
        logf_(L"faltou o script %ls", script);
        if (!so_buscar && !so_simular)
            MessageBoxW(NULL, TX(L"Não achei a pasta launcher ao lado deste programa.\n"
                        L"Deixe este programa na pasta do port.",
                        L"The launcher folder was not found next to this program.\n"
                        L"Keep this program in the port folder."), L"LBP Launcher", MB_ICONERROR);
        return 1;
    }
    achou = find_python(py);
    if (so_buscar) {
        logf_(L"/buscar: %ls", achou ? L"achou" : L"nao achou");
        return achou ? 0 : 1;
    }
    if (so_simular) {
        offer_install(1);
        return 0;
    }
    if (!achou) {
        if (offer_install(0)) {
            note_log(L"procurando de novo", L"depois da instalacao");
            achou = find_python(py);
        }
        if (!achou) {
            if (g_log)
                MessageBoxW(NULL, TX(L"Não achei o Python 3 com Tcl/Tk.\n\n" MSG_MANUAL_PT L"\n\nO que este programa procurou está em "
                            L"user\\logs\\launcher_exe.log, na pasta do port.",
                            L"Python 3 with tkinter was not found.\n\n" MSG_MANUAL L"\n\nWhat this program searched is in "
                            L"user\\logs\\launcher_exe.log, in the port folder."), L"LBP Launcher", MB_ICONERROR);
            else
                MessageBoxW(NULL, TX(L"Não achei o Python 3 com Tcl/Tk.\n\n" MSG_MANUAL_PT, L"Python 3 with tkinter was not found.\n\n" MSG_MANUAL), L"LBP Launcher", MB_ICONERROR);
            return 1;
        }
    }
#ifdef STUB_JOGAR
    {   /* python.exe (com console) ao lado do pythonw.exe achado: o progresso dos shaders aparece na janela */
        wchar_t *w = wcsrchr(py, L'\\');
        if (w && lstrcmpiW(w + 1, L"pythonw.exe") == 0) lstrcpyW(w + 1, L"python.exe");
    }
#endif
    swprintf(line, sizeof(line) / sizeof(line[0]), L"\"%s\" \"%s\"%s", py, script, STUB_ARGS);
    if (!CreateProcessW(py, line, NULL, NULL, FALSE, 0, NULL, g_dir, &si, &pi)) {
        logf_(L"nao consegui abrir o Python (erro %lu): %ls", GetLastError(), line);
        MessageBoxW(NULL, TX(L"Não consegui abrir o Python.", L"Could not start Python."), L"LBP Launcher", MB_ICONERROR);
        return 1;
    }
    note_log(L"aberto", line);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
