# J.A.R.V.I.S. — Multi-Tasking AI Web App

J.A.R.V.I.S. is a Python-based AI web application that accepts **voice commands and text input**. It can answer questions with Gemini AI, open websites, search for and play music, and handle simple everyday tasks such as timers, notes, and task entries.

## Features

- **Voice and text commands** — interact with J.A.R.V.I.S. by speaking or typing.
- **Website navigation** — open websites such as YouTube with a command.
- **Music search and playback** — search for songs or singers and play available tracks in the app's music player.
- **Gemini AI assistant** — ask general-knowledge, science, or programming questions and continue with follow-up questions.
- **Everyday utilities** — request weather information and news, ask for a joke, set a timer, create a note, or add a task.
- **Multi-action commands** — combine supported actions in a single request, such as opening YouTube and playing a singer's music.

## Example Commands

| Command | Expected action |
| --- | --- |
| `Open YouTube` | Opens YouTube. |
| `Play Arijit Singh` | Searches for and plays available songs by the singer. |
| `Songs of Atif Aslam` | Searches for songs by the singer. |
| `Play Kesariya` | Searches for and plays the requested song. |
| `Stop music` | Stops music playback. |
| `Explain black holes` | Uses Gemini AI to answer the question. |
| `What is a list in Python?` | Answers a programming question using Gemini AI. |
| `Weather in Delhi` | Requests weather information. |
| `Tell me a joke` | Requests a joke. |
| `Set timer for 5 minutes` | Sets a timer. |
| `Note: Buy milk` | Creates a note. |
| `Add task: Complete the project` | Adds a task. |
| `Open YouTube and play Arijit Singh` | Requests more than one action in a single command. |

> The exact result of a command depends on the relevant API, browser permissions, and availability of the requested content.

## Tech and Services

The current project setup described in this README uses:

- **Python 3.10+** — application runtime.
- **Gemini API** — AI-powered question answering.
- **YouTube Data API v3** — recommended for YouTube-related search functionality.
- **Flask application entry point** — started with `python app.py`.
- **Gunicorn** — used as the production start command on Render.

This list reflects the integrations and commands documented for the project. Add other frameworks or libraries here only if they are actually used in the source code.

## Requirements

Before running the project, install:

- Python 3.10 or later
- pip (Python package installer)
- Google Chrome or Microsoft Edge (recommended for voice interaction)
- A Gemini API key
- A YouTube Data API v3 key (recommended)

## Getting Started

### 1. Clone the repository

Replace the placeholders with your actual GitHub repository URL and folder name.

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd <YOUR_PROJECT_FOLDER>
```

### 2. Create a virtual environment

**Windows:**

```bash
python -m venv venv
venv\Scripts\activate
```

**macOS / Linux:**

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure API keys

Create a `.env` file in the project root by copying `.env.example`. Add your own API keys:

```env
GEMINI_API_KEY=your_gemini_api_key
YOUTUBE_API_KEY=your_youtube_api_key
```

**Get a Gemini API key:**
- Open [Google AI Studio](https://aistudio.google.com/apikey).
- Create an API key and add it to your local `.env` file as `GEMINI_API_KEY`.

**Get a YouTube API key:**
- Open the [Google Cloud Console](https://console.cloud.google.com/).
- Select or create a Google Cloud project.
- Enable **YouTube Data API v3**.
- Create an API key and add it to `.env` as `YOUTUBE_API_KEY`.

`GEMINI_API_KEY` is required for the Gemini AI integration. `YOUTUBE_API_KEY` is recommended for YouTube-related functionality.

### 5. Run the application

```bash
python app.py
```

Then open this address in your browser:

```text
http://127.0.0.1:5000
```

## Health Check

With the application running, visit:

```text
http://127.0.0.1:5000/health
```

The health response should include:

```json
{
  "ai": true
}
```

This indicates that the application's health endpoint reports the AI integration as available.

## Deploy on Render

The project can be deployed as a Render Web Service.

### 1. Push the project to GitHub

Commit and push your project files to a GitHub repository. Do **not** upload your local `.env` file or API keys.

### 2. Create a Render Web Service

- Sign in to [Render](https://render.com/).
- Choose **New** → **Web Service**.
- Connect your GitHub account and select the J.A.R.V.I.S. repository.

### 3. Set the build and start commands

Use the following commands:

**Build Command**

```bash
pip install -r requirements.txt
```

**Start Command**

```bash
gunicorn app:app --timeout 60
```

### 4. Add environment variables

In the Render service's **Environment** settings, add:

| Key | Value |
| --- | --- |
| `GEMINI_API_KEY` | Your Gemini API key |
| `YOUTUBE_API_KEY` | Your YouTube Data API key |

Enter the real values in Render's environment settings. Do not add secret values to this README or commit them to GitHub.

### 5. Deploy and verify

Start the deployment. When it is live, open the Render service URL and test the application. You can also check the `/health` endpoint if it is available on the deployed service.

## Browser and Playback Notes

- Browser microphone access is available on `localhost` and secure HTTPS origins. Render provides HTTPS for deployed services.
- While music is playing, turn off **Keep listening** or use headphones to reduce the chance that the microphone will pick up the music.
- Some official music tracks may block embedded playback. If this happens, use the **Open on YouTube** button.

## Troubleshooting

| Issue | What to check |
| --- | --- |
| Gemini AI is not responding | Confirm that `GEMINI_API_KEY` is set correctly and that the key is active. |
| YouTube search is not working as expected | Check that `YOUTUBE_API_KEY` is configured and YouTube Data API v3 is enabled in Google Cloud. |
| Dependencies fail to install | Confirm that Python 3.10+ is installed and run `pip install -r requirements.txt` inside the activated virtual environment. |
| Microphone is unavailable | Use Chrome or Edge and open the app on `localhost` or an HTTPS URL. Check the browser's microphone permission. |
| A song does not play inside the app | The track may not allow embedded playback; try **Open on YouTube**. |
| Render deployment fails | Review the Render build and deployment logs, and verify the build command, start command, dependencies, and environment variables. |

## Security

- Never commit `.env` to GitHub.
- Keep `.env` listed in `.gitignore`.
- Never place private API keys in frontend HTML, CSS, or JavaScript.
- Configure production API keys through Render's environment-variable settings.
- If an API key is accidentally published, revoke or rotate it in the provider console.

## Before Publishing

Check that the repository contains the files required by the setup instructions:

- `app.py`
- `requirements.txt`
- `.env.example`
- `.gitignore`

The setup instructions assume these files are present. Confirm their names and contents against your actual project before publishing.

---

**J.A.R.V.I.S. — Multi-Tasking AI Web App**
