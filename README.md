<p align="center"><img src="assets/icon.png" width="96" alt="Talk2Text icon"></p>

<h1 align="center">Talk2Text</h1>

<p align="center">Hold a key, talk, let go. Clean, punctuated text appears wherever your cursor is.<br>
Runs entirely on your own PC. No account, no subscription, nothing you say leaves your computer.</p>

<p align="center"><a href="https://github.com/spyder1g/talk2text/releases/latest/download/Talk2Text.zip"><b>Download for Windows</b></a></p>

---

## Install

1. Download `Talk2Text.zip` from the [latest release](https://github.com/spyder1g/talk2text/releases/latest).
2. Right-click the zip, choose **Extract All**, and put the folder somewhere it can stay (Documents is fine). Don't run it from inside the zip.
3. Open the folder and double-click **Talk2Text.exe**.
   Windows will warn that the publisher is unknown, because the app isn't code-signed. Click **More info**, then **Run anyway** (or **Run**).
4. The menu opens the first time. You can dictate straight away.

After the first run, Talk2Text is in your Start menu. Turn on **Start with Windows** in Settings to keep it running.

Needs Windows 10 or 11 (64-bit) and a microphone.

## Use it

| Do this | Get this |
|---|---|
| Hold `` ` `` (under Esc), talk, let go | Your words, cleaned up, typed into whatever app you're in |
| Tap `` ` `` once | Hands-free: keeps listening until you tap again |
| Select text, hold **Ctrl** + `` ` ``, say what to do | The selection gets rewritten ("make this shorter", "make it friendlier") |
| **Esc** while listening | Cancel, nothing is typed |

The small bar at the bottom of the screen is Talk2Text. Click it to open the menu, drag it to move it.

The menu has:

- **Home**: words today, speed, and every past dictation with a copy button, so nothing is lost if it lands in the wrong window.
- **Dictionary**: names and words that must always be spelled your way.
- **Snippets**: say a trigger like "my address" and get the full text.
- **Settings**: talk key, microphone, writing style for messages, email and everything else, start with Windows, dark mode.

Everything is saved in `%LOCALAPPDATA%\Talk2Text` on your PC.

## Optional one-time downloads

The zip includes a small speech model that works on any PC. The menu offers two upgrades, each one click:

- **Faster, more accurate speech** (about 2.7 GB, only offered on NVIDIA graphics cards with 3.5 GB or more of video memory). Downloads NVIDIA's CUDA libraries and the Whisper large-v3-turbo model, then switches to them automatically.
- **AI cleanup** (about 1.9 GB, plus 2 GB if you don't have Ollama yet). Installs the free [Ollama](https://ollama.com) app silently for your user (no admin needed) and downloads the Qwen 2.5 3B model. It fixes grammar, removes filler words and keeps only the correction when you say "actually, I meant...". Without it, a simpler built-in cleanup is used.

Every download is checked against a fixed size and checksum before it's used. You can keep dictating while they run.

## How it works

1. **Record** the whole clip while the key is held.
2. **Transcribe** with [faster-whisper](https://github.com/SYSTRAN/faster-whisper): large-v3-turbo on an NVIDIA GPU if the fast engine is installed, otherwise base.en on the processor.
3. **Clean up** with a small local model through Ollama, styled for the app you're in (casual in chat apps, proper sentences in email). Guard rails throw out any reply that answers the question instead of typing it, writes code, or adds a sign-off, and fall back to rule-based cleanup.
4. **Paste** at the cursor through the clipboard. Your clipboard is put back afterwards.
5. **Save** to a local history (SQLite).

On an RTX 3060, release-to-text for a 5 second clip is about 1.3 to 1.7 seconds including AI cleanup.

## Build from source

Needs Windows and Python 3.14 (the version it is built and tested with).

```powershell
py -3.14 -m pip install -r requirements.txt
py -3.14 run_gui.py
```

To build the exe and the zip:

```powershell
build_exe.bat
```

It builds with PyInstaller, installs to `%LOCALAPPDATA%\Programs\Talk2Text` and writes `Talk2Text.zip`. The zip step refuses to run if any file contains your own user folder path or looks like personal data.

Tests:

```powershell
python -m unittest tests.test_formatter        # rule-based cleanup and snippets
python -m tests.test_cleanup                   # AI cleanup cases (needs Ollama)
powershell -File tests\make_wavs.ps1 -Out C:\temp\wavs
python -m tests.test_e2e C:\temp\wavs          # audio to pasted text, hold / tap / cancel
```

## Project layout

```
app/          the app: hotkeys, recording, speech, cleanup, paste, menu, floating bar
assets/ui/    the menu (one HTML page rendered with WebView2)
assets/       icon and sounds (the speech model is fetched at build time)
tools/        build helpers: icon, sounds, model fetch, zip
tests/        formatter, AI cleanup and end-to-end tests
```

## Limits

- English only.
- Windows only.
- With the fast engine and AI cleanup both running, about 4 GB of video memory is in use. Switch speech to "Processor only" or turn off AI cleanup if a game needs it.
- Rewriting selected text needs AI cleanup.

## Credits

[faster-whisper](https://github.com/SYSTRAN/faster-whisper) and OpenAI Whisper for speech, [Ollama](https://ollama.com) and Qwen 2.5 for cleanup, [pywebview](https://pywebview.flowrl.com) for the menu, [Geist](https://github.com/vercel/geist-font) fonts (SIL Open Font License, see `assets/ui/fonts/OFL.txt`).

## License

MIT, see [LICENSE](LICENSE).
