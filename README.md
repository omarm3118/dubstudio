# DubStudio

Translate, dub, caption and voice videos on your own computer. Nothing is uploaded.

## Install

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

Licences are listed in [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).
