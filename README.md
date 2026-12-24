# DubStudio

**Tell your story once. Let the whole world hear it.**

DubStudio is a desktop app that translates, dubs, captions and voices videos on your own computer. Nothing is uploaded.

[![DubStudio turning one video into Arabic](docs/media/preview.gif)](https://github.com/omarm3118/dubstudio/raw/main/docs/media/dubstudio-film.mp4)

**[▶ Download the film with sound (75 seconds, 8 MB)](https://github.com/omarm3118/dubstudio/raw/main/docs/media/dubstudio-film.mp4)** The voices in it are AI-generated.

## Why it exists

A video only travels as far as the people who understand it. Dubbing usually means a studio, a budget, or sending your videos to someone else's server. DubStudio does the work on your computer, so anyone can share a story in another language and keep it private.

## What it does

- **Dub** a video or a video link: it listens, translates and speaks, and keeps the background sound.
- **Correct** any line. Only that line is spoken again.
- **Caption** videos, turn a script into speech, and cut long videos into short clips.
- **Clone a voice**, with permission, or use one of ten ready-made narrators.
- Work in **English or Arabic**, with a full right-to-left layout.

AI makes mistakes, especially with names, dialects and religious or legal words. Check the translation before you publish.

## Install

There is no ready-made download yet. Make an installer with the steps in [Build it](#build-it), then:

- **Windows 10 or 11 (64-bit):** open `DubStudio-Setup-1.0.0.exe`. It installs for your account and starts the app.
- **macOS 13 or later (Apple silicon):** open the `.dmg` and drag DubStudio to Applications.

On first start, press **Download** once to get the AI models chosen for your computer. After that the app works without internet, except for video links.

If something stops working, open **Settings › Storage and repair › Run the check**.

## Good to know

- The installers are not signed, so Windows and macOS warn you the first time.
- Clone a voice or animate a face only with that person's permission. The app asks for each one separately.
- The narrators' licence requires you to say that the speech is AI-generated.
- Projects are kept when you uninstall. They are in `%LOCALAPPDATA%\DubStudio` on Windows and `~/Library/Application Support/DubStudio` on a Mac.

## Build it

```
npm ci
python scripts/runtime.py .dev/runtime
npm run dist:win      # on Windows
npm run dist:mac      # on a Mac
```

`npm run build:ui` followed by `npm start` runs the app from source. The workflow in `.github/workflows/build.yml` builds both installers.

| Folder | What it holds |
| --- | --- |
| `app` | Desktop window and engine launcher (Electron) |
| `ui` | Interface (React) |
| `engine` | Speech, translation, voices, video and projects (Python) |
| `scripts` | Bundled runtime, installers, icons and text checks |

## Licence

DubStudio's own code is under the [MIT licence](LICENSE). The programs, fonts and AI models it uses keep their own licences, listed in [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). Some of them have extra conditions.
