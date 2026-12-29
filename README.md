# Azərbaycan Speech-to-Text

A website that runs on your own Windows computer and turns Azerbaijani recordings into editable text.
The speech model runs locally. There is no paid API, no account, and no recording ever leaves the computer.

**Qısa təlimat (AZ):** ZIP faylını adi bir qovluğa çıxarın → `install.bat` faylını bir dəfə işə salın →
`start.bat` faylını açın → brauzerdə <http://127.0.0.1:8000> açılacaq. Dayandırmaq üçün `stop.bat`.

## Install

You need 64-bit Windows 10 or 11, about 5 GB of free disk space, and internet for the installation only.

1. Extract the whole ZIP to a normal folder with a short path, for example `C:\SpeechToText`.
   Do not start the files from inside the ZIP window.
2. Double-click **`install.bat`**. It
   - finds Python 3.12, 3.13 or 3.14 (64-bit), or offers to install Python 3.13,
   - installs the packages into the `.venv` folder of the project, FFmpeg included,
   - offers the NVIDIA libraries when it finds an NVIDIA graphics card,
   - shows the speech models and downloads the one you choose (Enter takes the recommended one).
3. Double-click **`start.bat`**. The browser opens <http://127.0.0.1:8000>.

If Windows SmartScreen warns about a file from the internet, choose *More info → Run anyway*.
If the installation stops half-way, run `install.bat` again: it continues, and downloads resume.

| File | What it does |
| --- | --- |
| `install.bat` | Installs everything. Safe to repeat; your data is kept. |
| `start.bat` | Starts the server and the website in the background, then opens the browser. |
| `stop.bat` | Stops all processes of the application. A running transcription continues at the next start. |

You can close the `start.bat` window and the browser; the server keeps working until you run `stop.bat`
or press **Parametrlər → Proqramı dayandır**.

## Use

1. **Yeni transkripsiya**: drop MP3, WAV, M4A, AAC, FLAC, OGG or MP4 files, choose the language, press **Transkripsiyanı başlat**.
2. The text appears while the recording is processed. Every line is editable and saved automatically.
3. Click a line or its time to hear that moment. Yellow words are the ones the model was unsure about.
4. Download the text as TXT, DOCX, PDF, SRT, VTT or JSON, with or without time codes.

| Language option | Use it for |
| --- | --- |
| Azərbaycan dili | Azerbaijani recordings. The default and the most reliable choice. |
| Avtomatik təyin et | Recordings whose language you do not know. |
| Qarışıq: Azərbaycan və rus | Speakers who alternate between Azerbaijani and Russian. |

Speech is always written in the language that was spoken. Nothing is translated.

Keyboard: `Ctrl+Space` play/pause, `Ctrl+,` and `Ctrl+.` five seconds back/forward, `Ctrl+S` save.

## Accuracy

No speech recognition is 100% accurate, and this one is not either. Check important texts against the recording.

Measured with this application and the recommended model, on real recordings of Azerbaijani speakers from the public
[FLEURS](https://huggingface.co/datasets/google/fleurs) test set (Google, CC BY 4.0). “Wrong words” is the word error rate;
often only an ending or one letter of the word is wrong.

| Test | Wrong words |
| --- | --- |
| 36 separate sentences, clean sound | 12.8% |
| 7.6-minute recording, stopped half-way and resumed | 9.7% |
| 12 speakers one after another, with pauses | 11.9% |
| Azerbaijani and Russian speakers alternating | 7.2% |
| Every second speaker 25 dB quieter | 9.3% |
| Fan noise and hum, 10 dB below the voice | 9.8% |
| Fan noise and hum, 3 dB below the voice | 12.7% |
| Several people talking in the background, 10 dB below | 13.7% |
| Several people talking in the background, 3 dB below | 22.5% |

These are short tests of 100 to 640 words, so differences of a few percent mean little. The publisher of the model reports 10.9% on all 921
sentences of the set. The speakers read prepared sentences; expect more errors in spontaneous conversation, dialects and phone calls.

Speed on a 4-core processor without a GPU: about 21 minutes for one hour of sound.

How the application treats speech it is not sure about:

- Words with low confidence are marked yellow, and **Növbəti şübhəli yer** takes you from one to the next.
  In our test the marks covered 8.5% of the words and caught 43% of the errors, so **unmarked words can be wrong too**.
- Speech that is too unclear is shown as `[anlaşılmır]`, with the model's guess next to it, not as normal text.
- Speech that the model skipped is recognised a second time, and shown as `[anlaşılmır]` if that fails too.
- Silence and noise are filtered out first, because Whisper models otherwise invent words for them.

Known limits:

- The text does not say *who* is speaking.
- In mixed recordings the language is detected per passage. Single Russian words inside an Azerbaijani
  sentence are written the way the Azerbaijani model hears them.
- Rare names are often misspelled. Listing them under **Adlar və terminlər** can help.
- Several people talking at once is the hardest case.

## Models

| Model | For | Download | Memory |
| --- | --- | --- | --- |
| **Azərbaycan Turbo** | Recommended. Whisper large-v3-turbo trained further on Azerbaijani | 1.5 GB | 2.2 GB |
| **Azərbaycan Yüngül** | Computers with little memory | 0.9 GB | 1.2 GB |
| Whisper large-v3 | Other languages; slow without a GPU | 2.9 GB | 3.8 GB |
| Whisper large-v3-turbo | Other languages | 1.5 GB | 2.2 GB |

**Avtomatik** uses Azərbaycan Turbo when the computer has a usable NVIDIA GPU or at least 6 GB of memory,
and Azərbaycan Yüngül otherwise. You can add, switch and delete models under **Parametrlər → Modellər**.
Your own CTranslate2 Whisper model also works: copy its folder into `data\models`.

Downloads come from huggingface.co and are checked against known checksums. After the first download
the application works without internet.

**NVIDIA GPU:** needs a current NVIDIA driver and at least 3 GB of video memory. If the GPU fails, the job continues on the processor.
Version 1.0.0 was tested on the processor only, not on a real graphics card.

## Your data

Everything is in the `data` folder: `recordings` (untouched originals), `media` (playback copies), `app.db`
(texts, history, settings), `models` and `logs`. To back up, run `stop.bat` and copy the folder.
To remove the application, delete the project folder.

The server only listens on `127.0.0.1`, so other computers cannot reach it, and it refuses requests coming from other websites.

## PostgreSQL (optional)

SQLite is built in and is enough for one computer. To use PostgreSQL (tested with 17.12), create a database, for example in `psql`:

```sql
CREATE USER stt WITH PASSWORD 'PASSWORD';
CREATE DATABASE speech_to_text OWNER stt ENCODING 'UTF8' TEMPLATE template0;
```

Then copy `.env.example` to `.env`, set the line below, and restart the application. The tables are created automatically.

```
DATABASE_URL=postgresql://stt:PASSWORD@127.0.0.1:5432/speech_to_text
```

Existing SQLite texts are not copied over.

## Troubleshooting

| Problem | Solution |
| --- | --- |
| The port is used by another program | Put `STT_PORT=8010` into `.env` and start again. |
| The application does not start | See `data\logs\server.log` and `data\logs\startup.log`. |
| “Paketlər açılmır … DLL” during installation | Install the [Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe), then run `install.bat` again. |
| Not enough memory | Close other programs or choose Azərbaycan Yüngül. |
| The GPU is not used | Update the NVIDIA driver and run `install.bat` again. |

## For developers

`backend/app` is a FastAPI application; speech recognition (faster-whisper) runs in a separate worker process.
`frontend` is React with TypeScript. The built site in `frontend/dist` is committed on purpose, so that users do not need Node.js.

```bash
cd frontend && npm ci && npm run build     # after changing the interface
pip install -r requirements-dev.txt
python -m pytest tests                     # TEST_DATABASE_URL=... runs them on PostgreSQL
cd backend && python -m app                # start the server directly
```

Model licences: Azərbaycan Turbo Apache 2.0 ([hasan0v/whisper-turbo-az-ct2](https://huggingface.co/hasan0v/whisper-turbo-az-ct2)), the OpenAI Whisper models MIT.
The PDF font is DejaVu Sans, the website font is Inter (SIL Open Font License).
