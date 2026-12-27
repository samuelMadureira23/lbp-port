# LittleBigPlanet PC port

**[Leia em português](README_PT.md)**

An unofficial native Windows port of **LittleBigPlanet** (PS3), made by static recompilation with
[ps3recomp](https://github.com/sp00nznet/ps3recomp). The game's PS3 code is translated to C/C++ and compiled for your
PC; the PS3 system libraries are reimplemented. It is not an emulator.

> ## Status: in development
> Playable, with regular releases. Expect bugs, missing features and changes between versions. Only part of the game
> has been tested. See the [CHANGELOG](CHANGELOG.md).

<p align="center">
  <img src="docs/img/pod.jpg" width="49%" alt="The Pod">
  <img src="docs/img/first_steps.jpg" width="49%" alt="First Steps">
  <img src="docs/img/planetas.jpg" width="49%" alt="Choosing a planet">
  <img src="docs/img/mapa.jpg" width="49%" alt="Level map">
</p>
<p align="center"><sub>Screenshots of the port running on PC (1280x720).</sub></p>

**This project distributes no game files.** You need your own copy of the game and your own license.

## Requirements

- Windows 10 or 11, 64-bit.
- **Your own US digital copy of LittleBigPlanet (NPUA80472)**: your own PSN `.pkg` and **your own license** (the `.rap`
  file or its code). The launcher installs the PKG by itself. It only uses what you provide; it never downloads, creates
  or bypasses a license, and the license never leaves your PC.
- **Or your own US disc (BCUS98148)**, as a decrypted ISO of your own disc: choose the disc in the setup. The launcher
  downloads the official updates from Sony (about 700 MB). An encrypted ISO with its key file has not been tested.
- Copies from other regions, disc or digital, do not work yet.
- The launcher updates the game to 01.30 by itself, from Sony's official server.
- Nothing else to decrypt the game: the launcher decrypts your EBOOT.BIN by itself and keeps it only if its SHA-256
  matches. **You do not need RPCS3 or the PS3 firmware.** (If the game is already installed in RPCS3, the launcher can
  also find it and its license there.)
- Internet on the first run: the launcher downloads the build tools (a few GB) from their official sites.
- About 2 GB of free RAM for each compiler running during the build. PREPARE shows the disk space needed.
- For online play only: [Radmin VPN](https://www.radmin-vpn.com).

Minimum hardware has **not been established**. The game runs at 30 fps (the PS3's rate; there is no 60 fps mode). That
was measured on a PC with an RTX 5070 at 720p. Higher resolutions cost more, and 4K has not reached 30 fps in our
measurements. Integrated graphics have not been properly tested.

## How to install

Download the zip from the [latest release](https://github.com/samuelMadureira23/lbp-port/releases/latest).

1. Extract the zip to a folder of your own (not inside OneDrive), for example `C:\Games\LBPPort`.
2. Open **`LBP Launcher.exe`**. If Windows SmartScreen warns you, choose *More info* > *Run anyway*. If Python is
   missing, the launcher asks to install the official one for your user only.
3. Click **PREPARE**. It finds the game and the license, downloads the tools and builds the game on your PC. This is done
   once and can take from several minutes to over half an hour. If the Microsoft C++ runtime prompt only blinks on the
   taskbar, click it.
4. Click **PLAY**.

Your game folder is not changed. Saves are kept in `user\` inside the port's folder. **Quit from the game's menu**, not
with the window's X.

## Controls

Xbox, DualShock and DualSense controllers work and can be remapped in the launcher. Default keyboard layout:

| PS3 | Keyboard | PS3 | Keyboard |
|---|---|---|---|
| Move | W A S D | Right stick | Arrow keys |
| ✕ | K or Space | ○ | L or Esc |
| □ | J | △ | I |
| R1 (grab) | O | L1 | U |
| R2 | P | L2 | Y |
| Start | Enter | Select | Backspace |

In game: **F2** rooms (online), **F3** menu, **F9** fps counter, hold **Esc** to quit.

## Online (experimental)

Online play is an early experiment, over Radmin VPN, between two players.

**Hosting needs room servers that are not included in the package**, so for now you cannot host with the download alone.

1. Both players install the **same** package, run PREPARE, and play alone once until they reach the Pod.
2. Both join the same Radmin VPN network.
3. The host clicks PLAY and waits at the Pod.
4. The friend clicks PLAY and, at the Pod, presses **F2** > **Find rooms**, picks the room and clicks **Join**. The game
   closes and reopens, joining the host.
5. Allow the game in Windows Firewall on both PCs (the prompt may open behind the game: Alt+Tab).
6. The host presses ✕ to accept the join request.

Tested so far: joining by IP between a PC and a virtual machine, and finding and requesting a room through F2. Joining
through F2 until both players are in the Pod, two physical PCs and more than two players have **not** been tested.

Full guide: [docs/COMO_JOGAR_ONLINE.txt](docs/COMO_JOGAR_ONLINE.txt) (Portuguese and English). Share your Radmin IP and
network password only with people you know.

## What has been tested

The boot and intro, the Pod, the level map and the first level (*First Steps*). Finishing a level, the scoreboard, the
return to the Pod and the next level opening were checked with a short test level. **The other levels have not been
checked.**

Not available in this version: DLC, mods and the trophy screen.

## Updates

From v0.1.1 on, the launcher checks this repository for a new release each time it opens, and also on demand in
*Advanced* > *Check for updates*. It always asks before updating; it downloads the zip, checks its SHA-256, keeps your
saves and settings, and reopens. The game is then rebuilt once with PREPARE. v0.1.0 cannot update itself: download the
latest release by hand.
Game languages: English, Spanish, French and European Portuguese.

## Known issues

- Closing the window at the Pod can lose the introduction progress.
- Occasional drops in frame rate; one long drop near the second story level is still unexplained.
- Sometimes (about 1 run in 10 in our test) the King's face, the house and a sign in *First Steps* appear unpainted.
- The glow when collecting score bubbles is brighter and bluer than on the PS3.
- Stickers swap for a few frames on the scoreboard.
- Small visual differences, such as darker glass in the Pod.
- The Firewall and Microsoft runtime prompts can be hidden behind other windows and look like a freeze.

## Reporting problems

In the launcher: *Advanced* > *Report a problem*. It creates a `.zip` with logs, without game files or your license.
Attach it to an [Issue](https://github.com/samuelMadureira23/lbp-port/issues). See [CONTRIBUTING.md](CONTRIBUTING.md).

## About this repository

It holds the launcher and the build recipe. The source of the runtime and of the game project is
shipped inside each release package (`src\`), with its own licenses.

## Credits and license

- [ps3recomp](https://github.com/sp00nznet/ps3recomp) by sp00nznet (MIT), the base of the runtime and recompiler.
- [benjidotsh](https://github.com/benjidotsh) for LittleBigPlanet fixes and notes (`ps3recomp` fork and
  `LittleBigRecomp`).

The code in this repository is under the [MIT License](LICENSE). Third-party parts keep their own licenses.

## Legal notice

This is an unofficial fan project, not affiliated with, endorsed or sponsored by Sony Interactive Entertainment or Media
Molecule. *LittleBigPlanet* and *PlayStation* are trademarks of their owners. No game files, firmware or licenses are
distributed here. You need a copy of the game that you own; the build happens on your PC, from your files, for your use.
Do not share the files produced by the build.
