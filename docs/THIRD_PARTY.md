# Open source and AI models in DubStudio

DubStudio is built on the work below. Each item keeps its own licence. Full licence texts are inside the installed app, next to each component (`resources/runtime`, `resources/engine/fonts`, `resources/ui/type`), or at the linked page.

## Programs

| Component | Licence | Source |
| --- | --- | --- |
| FFmpeg 9.1 (separate program, includes x264 and x265) | GPL 3.0 | https://ffmpeg.org/releases/ and https://www.gyan.dev/ffmpeg/builds/ |
| llama.cpp build 13628 | MIT | https://github.com/ggml-org/llama.cpp |
| LLVM OpenMP | Apache 2.0 with LLVM exception | https://github.com/llvm/llvm-project |
| Python 3.12 | PSF | https://github.com/astral-sh/python-build-standalone |
| Electron, Chromium, Node.js | MIT, BSD and others (`LICENSES.chromium.html`) | https://github.com/electron/electron |
| React, Vite | MIT | https://github.com/facebook/react |

FFmpeg runs as its own program. Anyone who passes on a DubStudio installer must also make the matching FFmpeg source available, as the GPL requires.

## Python packages

| Licence | Packages |
| --- | --- |
| MIT | anyio, brotli, cffi (MIT-0), charset-normalizer, ctranslate2, docopt, faster-whisper, filelock, h11, onnxruntime, pillow (MIT-CMU), PyYAML, truststore, urllib3 |
| BSD | av, click, colorama, fsspec, httpcore2, httpx2, idna, numpy, protobuf, psutil, pycparser, pycryptodomex, soundfile, starlette, uvicorn, websockets |
| Apache 2.0 | flatbuffers, hf-xet, huggingface_hub, packaging, python-multipart, requests, sherpa-onnx, tokenizers |
| LGPL | num2words, soxr (unmodified, and replaceable in `resources/runtime/python/Lib/site-packages`) |
| MPL 2.0 | certifi, tqdm |
| Other | yt-dlp and yt-dlp-ejs (Unlicense), typing_extensions (PSF) |

## Type and icons

| Item | Licence |
| --- | --- |
| Inter, IBM Plex Sans Arabic, Almarai, Anton, Lalezar, Poppins, Rubik, Tajawal | SIL Open Font License 1.1 |
| Phosphor Icons | MIT |

On a Mac the interface uses the system font. Apple's fonts and symbols are not included.

## AI models

The app downloads these when you choose them. They are not part of the installer.

| Model | Used for | Licence |
| --- | --- | --- |
| Whisper (OpenAI, converted by Systran and MLX) | Listening | MIT |
| Qwen 3.5 | Translation | Apache 2.0 |
| Gemma 4 | Translation | Apache 2.0 |
| Chatterbox Multilingual (Resemble AI) | Voice cloning | MIT |
| Supertonic 3 | Narrators | OpenRAIL-M: tell listeners that the speech is AI-generated, and follow its use limits |
| OmniVoice (optional) | Voice cloning | CC BY-NC 4.0: not for commercial work |
| pyannote segmentation, WeSpeaker | Telling speakers apart | MIT, CC BY 4.0 |
| Spleeter (Deezer), MDX-Net (UVR) | Separating voices from music | MIT |
| GTCRN | Noise reduction | MIT |
| YuNet | Finding faces | MIT |
| MuseTalk (optional) | Lip sync | MIT |
