# Maral - Desktop AI Assistant

Maral is a small robot that lives on your Windows screen and helps with coding, projects, emails and messages.

## Features
- Floating robot that walks, turns, blinks and looks around, and can be dragged
- Five modes: General, Coding, Project, Email, Message
- Uses Groq first, and switches to Gemini if Groq fails
- Attach code or text files (the first 12,000 characters of each are read)
- Saved chats, copy reply, and open a reply in WhatsApp

## Requirements
- Windows 10 or 11
- Internet connection
- A free API key from at least one of:
  - Groq: https://console.groq.com/keys
  - Gemini: https://aistudio.google.com/apikey

## Installation
The installer `install.ps1` sets up everything on a new Windows laptop or PC. No API key is included: after installation, each user enters their own.

1. Download `install.ps1` and `robot.py` into the same folder (extract the ZIP first if you downloaded one).
2. Open that folder, click the address bar, type `powershell` and press Enter.
3. Run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```
4. Wait for **SUCCESS**. It can take several minutes.

The script installs Python if it is missing, then the `openai`, `pyinstaller` and `pillow` packages, builds `Maral.exe` and creates Desktop and Start menu shortcuts. `-ExecutionPolicy Bypass` lets this one script run without changing your PC's settings, so only run a copy you trust.

## Add your own API key
1. Get a free key from [Groq](https://console.groq.com/keys) or [Gemini](https://aistudio.google.com/apikey).
2. Open **Maral** and click the robot.
3. Click **Settings**, paste your key and click **Save**.

Your key is stored only on your own computer. It is sent to the provider you chose when you chat.

## Use
| Action | How |
|---|---|
| Open or hide chat | Click the robot |
| Move the robot | Drag it |
| Stop it walking | Right-click > untick **Walk around** |
| Close the app | Right-click > **Quit** |
| Send / new line | Enter / Shift+Enter |
| Send on WhatsApp | Message mode > ask > **WhatsApp** > pick contact > send |

## Update
Quit Maral, replace `robot.py`, then run `install.ps1` again. Keys and chats are kept.

## Where things are stored
| Item | Location |
|---|---|
| App | `%LOCALAPPDATA%\RobotAssistant\Maral.exe` |
| Keys and settings | `%APPDATA%\RobotAssistant\config.json` |
| Chats | `%APPDATA%\RobotAssistant\chats.json` |

Keys and chats are saved as plain text. Never share them, and do not send passwords or confidential data to the free AI services.

## Troubleshooting
| Problem | Fix |
|---|---|
| 401 Invalid API Key | Create a new key and save it in Settings |
| 429 | Free limit reached; wait, or add the other key |
| 503 | The service is busy; try again shortly |
| Model not found | Update the model name in `PROVIDERS` in `robot.py`, then reinstall |
| Windows or antivirus warning | The app is self-built and unsigned; continue only if the files are your own unchanged copies |
| Old icon still shown | Restart the PC |

## Uninstall
Quit Maral, then delete the two folders `%LOCALAPPDATA%\RobotAssistant` and `%APPDATA%\RobotAssistant`, and the Maral shortcuts.
