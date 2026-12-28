# Screenshots

Taken at 1920x1080 on a virtual LG TV: webOS 10 (LG's firmware for the C2) running in [Beanjar](https://beanjar.webosbrew.org/) on a small Linux computer, with Parlorcade installed and paired with the demo server in [tools/demo](../../tools/demo/compose.yml). That is a RomM with freely licensed homebrew games only. The covers were made for these pictures from each game's own screenshots, which are cropped or enlarged; the online rooms and play times are made up.

The games shown belong to their authors, under these licenses:

| Game | By | License |
|---|---|---|
| [Annalog](https://github.com/mdsteele/annalog) | Matthew Steele, Jon Moran, The Retro Room | GPL-3.0-or-later |
| [Attack on Voxelburg](https://github.com/MutantStargoat/voxelburg) | nuclear | GPL-3.0-or-later |
| [Big2Small](https://github.com/mdsteele/big2small) | mdsteele | GPL-3.0-or-later |
| [Concentration Room](https://github.com/pinobatch/croom-nes) | Damian Yerrick | GPL-3.0-or-later |
| [CrossConnect](https://github.com/QuinnPainter/CrossConnect) | quinnp | MIT |
| [Dawn Will Come](https://github.com/eishiya/DawnWillCome) | eishiya; artwork by H0lyhandgrenade and eishiya, music by Kezia Salmon | MIT, art and music CC-BY-4.0 |
| [Geometrix](https://github.com/AntonioND/geometrix) | AntonioND | GPL-3.0-or-later |
| [Libbet and the Magic Floor](https://github.com/pinobatch/libbet) | Damian Yerrick | Zlib |
| [RHDE: Furniture Fight](https://github.com/pinobatch/rhde-nes) | Damian Yerrick | FSFAP |
| [Shock Lobster](https://github.com/tbsp/shock-lobster) | tbsp | Zlib, music CC-BY-4.0 |
| [Thwaite](https://github.com/pinobatch/thwaite-nes) | Damian Yerrick | GPL-3.0-or-later |
| [Tobu Tobu Girl Deluxe](https://github.com/SimonLarsen/tobutobugirl-dx) | Tangram Games | MIT, art and music CC-BY-4.0 |
| [Tobu Tobu Girl](https://github.com/SimonLarsen/tobutobugirl) | Tangram Games | MIT, art and music CC-BY-4.0 |
| [uCity](https://github.com/AntonioND/ucity) | AntonioND | GPL-3.0-or-later, art and music CC-BY-SA-4.0 |
| [Waternet](https://github.com/joyrider3774/waternet) | Willems Davy | MIT |

To take them again on such a TV, run the service through `tools/demo/madeup.py`, which adds the made-up parts, and use `beanjar screenshot VM FILE --frame 1920x1080`. For much the same pictures without one: `tools/demo/tv.py serve`, then `node tools/demo/shoot.mjs OUT_FOLDER`.

The achievements, play times and online rooms shown are made up for the demo:
these games don't necessarily have achievements on RetroAchievements.

## The tour

[tour.mp4](tour.mp4) was recorded on the same virtual TV, not filmed on a real one:

- **Parlorcade and RetroArch** are the real apps, and pairing, the install, the game and the save really happened. The wait for the pairing to be approved is cut out.
- **The game** is Tobu Tobu Girl Deluxe. It was started from a saved position, and a script pressed the buttons.
- **The save in RomM** is the one made at the end of that game. RetroArch's setting for save state pictures was turned on for it.
- **The achievements, play times and online rooms** are made up, as above.

`tools/demo/record.py` records the TV while `tools/demo/keys.py` presses its buttons; `tools/demo/tour.py` joins the recordings and adds the captions.

The website uses smaller copies: `cwebp -q 84 -resize 1440 0 shelf-home.png -o ../../site/img/shelf-home.webp`, for each picture in `site/img`.
