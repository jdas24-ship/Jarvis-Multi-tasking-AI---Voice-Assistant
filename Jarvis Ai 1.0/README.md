# J.A.R.V.I.S. - Multi-tasking AI Web App

Jarvis ye sab kar sakta hai (voice se ya type karke):

| Aap bolo | Jarvis kya karega |
|---|---|
| "open youtube" / "youtube kholo" | YouTube kholega |
| "Arijit Singh ke gaane chalao" / "play arijit singh" | Singer ke gaane website ke andar player me bajenge (playlist ki tarah) |
| "songs of Atif Aslam", "play kesariya" | Gaana ya singer search karke chalayega |
| "stop music" / "gaana band karo" | Music band |
| Koi bhi sawal: "explain black holes", "Python me list kya hoti hai" | Gemini AI jawab dega (follow-up sawal bhi samjhega) |
| "weather in Delhi", "news", "tell me a joke" | Weather, news, joke |
| "set timer for 5 minutes", "note buy milk", "add task ..." | Timer, notes, tasks |
| "open youtube and play arijit singh" | Ek saath kai kaam |

## Local chalane ke steps

1. Python 3.10+ install karo.
2. Folder me terminal kholo:
   ```
   python -m venv venv
   venv\Scripts\activate        (Windows)   |   source venv/bin/activate   (Mac/Linux)
   pip install -r requirements.txt
   ```
3. `.env.example` ko copy karke `.env` naam do, aur andar keys daalo:
   - `GEMINI_API_KEY` (zaroori): https://aistudio.google.com/apikey
   - `YOUTUBE_API_KEY` (recommended): Google Cloud Console me "YouTube Data API v3" enable karke key banao.
4. `python app.py` chalao, phir browser me `http://127.0.0.1:5000` kholo (Chrome ya Edge, voice ke liye).

Check karne ke liye `http://127.0.0.1:5000/health` kholo. Wahan `"ai": true` aana chahiye.

## Render par deploy

1. Code GitHub par daalo (`.env` upload mat karna, `.gitignore` use kar raha hai).
2. Render me New > Web Service > repo select karo.
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn app:app --timeout 60`
3. Environment me `GEMINI_API_KEY` aur `YOUTUBE_API_KEY` daalo.

## Zaroori baatein

- Microphone sirf `localhost` ya `https` par chalta hai. Render https deta hai, isliye wahan theek hai.
- Music chalte waqt "Keep listening" band rakho ya headphones lagao, warna mic gaana sun lega.
- Kuch official gaane embed hone se roke hote hain. Aisa ho to "Open on YouTube" button dabao.
- API keys kabhi HTML/JavaScript me mat daalo. Ye sirf `.env` me rehti hain.
