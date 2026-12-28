# Tested TVs

TVs Parlorcade is known to run on. If yours works (or doesn't), please report it: open **This TV → Report this TV** in Parlorcade and scan the code with your phone. It opens a form with the TV's details filled in.

| Model | Year | Chip (CPU cores) | Memory | webOS | Python | Setup and installs | Plays well | Struggles |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| OLED65C2PUA | 2022 | O22 (4× Cortex-A76) | 2 GB | 11.2.0 | 3.12.6 | Yes | NES, Super Nintendo, Nintendo 64, PlayStation, Game Gear and C64, one game each. [Played by a script](#played-by-a-script), 41 of 44 systems ran at 95% of full speed or better with a picture on 25 December | CD-i: a black screen in both games a person tried, Zenith and Myst. Jaguar 91–95% |
| 65NU700BPUA | 2025 | K25LPN (4× Cortex-A73) | 1.2 GB | 11.0.1, 11.2.0 | 3.12.6 | Yes | NES, Super Nintendo and Mega Drive/Genesis, one game each. [Played by a script](#played-by-a-script) on webOS 11.0.1, 35 of 44 systems ran at 95% of full speed or better with a picture on 25 December | CD-i 45%, or a blank screen. Jaguar 56–62%, Nintendo DS 62–68%, 3DO 71–76%, DOS 74–78%, PC-FX 79–80%, Saturn 84–88%, Amiga CD32 90% in one game |

"Plays well" means full speed with sound in sync on RetroArch's default settings for that emulator. The systems named first are from people's reports.

### Played by a script

On 23 and 25 December 2026, `tools/test-systems.sh --play` started one game per system on both TVs and pressed buttons on a pretend gamepad, for 40 seconds to a bit over 3 minutes each. The pictures it took show which games got as far as play. It can't hear the sound or tell how a game feels, and the speeds are averages for that one game, so others may do better or worse. Where the two days differ, both speeds are given.

| | OLED65C2PUA | 65NU700BPUA |
| --- | --- | --- |
| In play, at full speed | NES, Super Nintendo, Game Boy, Game Boy Color, Nintendo 64, Virtual Boy, Mega Drive, Master System, Game Gear, 32X, Saturn, PlayStation, arcade, Neo Geo, Neo Geo Pocket, Neo Geo Pocket Color, TurboGrafx-16, SuperGrafx, PC-FX, 3DO, Atari 2600, 5200, 7800, Lynx, ColecoVision, Amiga, Amiga CD32, VIC-20, Plus/4, Amstrad CPC | Super Nintendo, Game Boy, Game Boy Color, Virtual Boy, Mega Drive, Master System, Game Gear, 32X, PlayStation, arcade, Neo Geo, Neo Geo Pocket, Neo Geo Pocket Color, TurboGrafx-16, SuperGrafx, Atari 2600, 5200, 7800, Lynx, ColecoVision, Amiga, Amiga CD32 (International Karate +), VIC-20, Plus/4, Amstrad CPC |
| In play, too slow | Jaguar 91–95% | Jaguar 56–62%, 3DO 71–76%, PC-FX 79–80% |
| Full speed, but only as far as an intro or a menu | Famicom Disk System, Game Boy Advance, Nintendo DS, Mega-CD, TurboGrafx-CD, WonderSwan, WonderSwan Color, C64, C128, PET, ZX Spectrum, DOS | NES, Famicom Disk System, Game Boy Advance, Nintendo 64, Mega-CD, TurboGrafx-CD, WonderSwan, WonderSwan Color, C64, C128, PET, ZX Spectrum |
| Too slow, only as far as an intro or a menu | CD-i 69%, or a blank screen | CD-i 45%, or a blank screen, Nintendo DS 62–68%, DOS 74–78%, Saturn 84–88%, Amiga CD32 90% (Banshee) |

Getting no further than a menu says nothing against a system: the script gave up at names to type, long intros and games that want a keyboard.

The script counts pictures per second and expects 60, so a Nintendo 64 game that draws 30 looks half as fast as it is. Donkey Kong 64 measured 52–53% on both TVs. Without RetroArch's speed limits, the OLED65C2PUA drew 1.8 times as many, so the TV isn't what holds it back.

One 32X game, WWF Raw, ended on a blank picture on the 65NU700BPUA.

On 25 December, Banshee for the Amiga CD32 ended on a blank picture on the OLED65C2PUA. It had been in play there on 23 December.

CD-i isn't reliable. On 23 December the script got Zenith as far as its menus on both TVs, too slowly. On 25 December it stayed blank on both, and on the OLED65C2PUA neither Zenith nor Myst got past a black screen when a person tried them. The cause isn't known.

Amiga CD32 shows a plain gray screen if its two BIOS files have names the emulator doesn't know. `kick40060.CD32` and `kick40060.CD32.ext` work; the same files named `… r40.60 … .rom` don't.

## What a TV needs

- **webOS 11, to be safe.** That's all it has been tried on. webOS 8 to 10 is experimental: setup, a game, save sync and USB drives work on virtual TVs with LG's own webOS 8, 9 and 10 firmware, but nobody has tried it on a real TV with them yet. LG calls these versions webOS 23 to 25 as well. webOS 7 and older aren't supported yet, because the Python LG ships there is too old or lacks too much, and the installer says so. Reports from webOS 8 to 10 are very welcome.
- **Root and the Homebrew Channel.** Whether a TV can be rooted depends on its model and firmware; see [CanI.RootMy.TV](https://cani.rootmy.tv).
- **An ARM processor that runs 32-bit ARM programs.** RetroArch for webOS and its emulators are only built as 32-bit ARM programs. LG's TVs run them even with a 64-bit kernel; the installer stops with an error on a TV that can't.
- **Python 3.8 or newer that can use the network**, which webOS has from version 8 on. The installer checks for it too.
- **Memory:** 1.2 GB has been enough.

How well games play depends on the chip. In the scripted test, 8- and 16-bit systems, PlayStation, Nintendo 64 and arcade games ran at or close to full speed on both TVs. Saturn, Nintendo DS, Jaguar, 3DO, CD-i, PC-FX and the DOS game were too much for the slower one.

## Systems

Parlorcade has an emulator for 91 of RomM's systems, 64 emulators in all. That is every system with one built for LG TVs, not a list of what has been tested: the scripted test above covers 50 of them (44 tests, as some share one: Famicom with NES, for example), and only a few have been played for longer. Setup downloads only the emulators for the systems on your RomM server. A system added later gets its emulator when you install its first game.

| Maker | Systems |
| --- | --- |
| Nintendo | NES, Famicom, Famicom Disk System, Super Nintendo, Super Famicom, Satellaview, Sufami Turbo, Nintendo 64, Game Boy, Game Boy Color, Game Boy Advance, Nintendo DS, Virtual Boy, Pokémon mini, Game & Watch |
| Sega | SG-1000, Master System, Mega Drive/Genesis, Mega-CD/Sega CD, 32X, Saturn, Dreamcast, Game Gear, Pico |
| Sony | PlayStation, PSP |
| Arcade | Arcade, FinalBurn Neo, FinalBurn Alpha, MAME |
| SNK | Neo Geo AES, Neo Geo MVS, Neo Geo CD, Neo Geo Pocket, Neo Geo Pocket Color |
| NEC | TurboGrafx-16/PC Engine, TurboGrafx-CD, SuperGrafx, PC-FX, PC-8800, PC-9800 |
| Atari | 2600, 5200, 7800, Jaguar, Lynx, Atari 800, Atari 8-bit, XEGS, Atari ST |
| Commodore | C64, C128, C16, Plus/4, VIC-20, PET, Amiga, Amiga CD32, CDTV |
| Other consoles | 3DO, CD-i, ColecoVision, Intellivision, Odyssey², Videopac G7400, Vectrex, Channel F, Arcadia 2001, Uzebox |
| Other handhelds | WonderSwan, WonderSwan Color, Supervision, Mega Duck, Arduboy |
| Other computers | DOS, MSX, MSX2, MSX2+, Amstrad CPC, ZX Spectrum, ZX81, Apple II, Macintosh, Sharp X1, Sharp X68000, Thomson MO5, Thomson TO, BBC Micro, Enterprise |
| Game engines | Doom, TIC-80 |

PSP and Dreamcast are the most demanding and haven't been tried yet. Some need BIOS files in RomM: Neo Geo CD, CD-i, Intellivision, Odyssey², Atari ST, Amiga CD32 and CDTV, and Macintosh, besides the ones RetroArch always needs, like PlayStation's. Arcade games need ROM sets for the emulator that plays them: FBNeo for arcade, Neo Geo and FBA, and MAME 2003-Plus for MAME.

Systems with no emulator (PlayStation 2 and newer, Wii, 3DS and others) are listed at the end of the Library under "No emulator yet", so their games don't seem to be missing. They can't be installed.

## Finding your TV's details

Over SSH as root:

```sh
luna-send -n 1 luna://com.webos.service.tv.systemproperty/getSystemInfo '{"keys":["modelName","sdkVersion","boardType"]}' </dev/null
grep -m1 "CPU part" /proc/cpuinfo   # 0xd03 A53, 0xd05 A55, 0xd08 A72, 0xd09 A73, 0xd0b A76
free -m
python3 -V
```
