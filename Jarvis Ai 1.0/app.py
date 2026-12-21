"""Jarvis AI: Flask backend.

Browser voice (Web Speech API) handles listening and speaking.
This file is the brain: fast rules for simple commands (open site, play music,
timer, notes, calculator...) and Gemini for everything else (any question, chat,
complex multi-step commands).
"""
import ast
import datetime
import difflib
import json
import operator
import os
import re
import urllib.parse
import xml.etree.ElementTree as ET

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None

load_dotenv()

app = Flask(__name__)

# Behind Render/Railway etc. the real visitor IP comes in X-Forwarded-For.
if os.getenv("TRUST_PROXY") == "1" or os.getenv("RENDER"):
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1)

# ---------- rate limit (optional) ----------
try:
    from flask_limiter import Limiter
    from flask_limiter.util import get_remote_address

    limiter = Limiter(get_remote_address, app=app, default_limits=["300 per hour"],
                      storage_uri="memory://")
    chat_limit = limiter.limit("20 per minute")
except Exception:  # pragma: no cover
    def chat_limit(f):
        return f

# ---------- Gemini ----------
# gemini-2.5-flash is deprecated, so the default is a newer model.
# If the first model fails, the next one in the list is tried automatically.
MODELS = [m for m in dict.fromkeys([
    os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
    "gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite",
]) if m]
gclient = None
LAST_AI_ERROR = ""
_good_model = {"name": None}
try:
    from google import genai

    _key = os.getenv("GEMINI_API_KEY")
    if _key:
        gclient = genai.Client(api_key=_key, http_options=genai.types.HttpOptions(timeout=25000))
except Exception as e:  # pragma: no cover
    print("Gemini setup error:", e)

SYSTEM_PROMPT = (
    "You are Jarvis, a friendly multi-tasking voice assistant inside a web app. "
    "Reply in the same language the user uses (Hindi, English or Hinglish in Roman letters). "
    "You must return ONLY a JSON object: {\"actions\": [ ... ]} with at most 4 actions. "
    "Allowed actions:\n"
    '{"a":"say","text":"<answer to show and speak>"}\n'
    '{"a":"open","site":"<site name or domain>"}\n'
    '{"a":"youtube_play","q":"<song / singer / video to play>"}\n'
    '{"a":"youtube_search","q":"<query>"}\n'
    '{"a":"spotify","q":"<query>"}\n'
    '{"a":"web_search","q":"<query>"}\n'
    '{"a":"maps","q":"<place>"}\n'
    '{"a":"stop_music"}\n'
    "Rules: For any question, chat, explanation, writing, translation, coding help, advice or general "
    "knowledge, use ONE \"say\" action with a clear, correct answer. Keep spoken answers short "
    "(under about 120 words) unless the user asks for something long. Plain text only, no markdown, "
    "no asterisks. Use the conversation history for follow-up questions. "
    "Use web_search ONLY for time-sensitive facts: today's news, live scores, current prices, "
    "very recent events. For people, history, science, definitions, how-to, advice, translations "
    "and general knowledge use say (do NOT use web_search for those). "
    "If the user wants to open or play something, use the matching action and add a short \"say\". "
    "Never invent URLs. Never claim you did something you have no action for."
)


def _note_error(name, msg):
    """Keep the FIRST error of a call (that is the real one; later ones come from backup models)."""
    global LAST_AI_ERROR
    if not LAST_AI_ERROR:
        LAST_AI_ERROR = name + ": " + msg
    print("GEMINI ERROR (" + name + "):", msg)


def _gemini_raw(contents, system, json_mode=False, max_tokens=4000, search=False):
    """Try the configured models in order. Returns the response object or None."""
    global LAST_AI_ERROR
    LAST_AI_ERROR = ""
    if not gclient:
        LAST_AI_ERROR = "no_key"
        return None
    order = ([_good_model["name"]] if _good_model["name"] else []) + \
            [m for m in MODELS if m != _good_model["name"]]
    for name in order:
        for use_json in ([True, False] if json_mode else [False]):
            try:
                cfg = {"system_instruction": system, "max_output_tokens": max_tokens}
                if use_json:
                    cfg["response_mime_type"] = "application/json"
                if search:
                    cfg["tools"] = [{"google_search": {}}]  # live web results (grounding)
                r = gclient.models.generate_content(model=name, contents=contents, config=cfg)
                if (r.text or "").strip():
                    _good_model["name"] = name
                    LAST_AI_ERROR = ""
                    return r
                _note_error(name, "empty answer")
            except Exception as e:
                _note_error(name, str(e)[:300])
                if "API key" in str(e) or "API_KEY" in str(e):
                    return None
                if not (use_json and "400" in str(e)):
                    break  # only retry without JSON mode when the server rejected the request (400)
    return None


def _gemini_call(contents, system, json_mode=False, max_tokens=4000):
    r = _gemini_raw(contents, system, json_mode, max_tokens)
    return (r.text or "").strip() if r else None


def ai_error_hint():
    """Plain-language reason why Gemini did not answer (shown in the chat)."""
    e = LAST_AI_ERROR
    if not gclient:
        return "Gemini key set nahi hai. .env file me GEMINI_API_KEY check karo."
    if any(x in e for x in ("API key", "API_KEY", "UNAUTHENTICATED", "401")):
        return "Gemini API key galat ya invalid lag rahi hai. Nayi key banakar .env me daalo."
    if any(x in e for x in ("429", "RESOURCE_EXHAUSTED", "quota")):
        return "Gemini ki free limit abhi khatam hai. Thodi der baad try karo."
    if any(x in e for x in ("404", "NOT_FOUND", "not found")):
        return "Gemini model ka naam galat hai. .env me GEMINI_MODEL badlo."
    if any(x in e for x in ("403", "PERMISSION")):
        return "Is Gemini key ko permission nahi hai."
    if "empty answer" in e:
        return "Gemini ne khali jawab diya. Dobara try karo."
    if e:
        return "Gemini abhi jawab nahi de pa raha (" + e[:160] + ")."
    return ""


WEB_SYSTEM = (
    "You are Jarvis, a voice assistant. Use web search for fresh, accurate facts. "
    "Answer in 3 to 6 short plain sentences, no markdown, no asterisks, no URLs. "
    "Reply in the user's language (Hindi, English or Hinglish in Roman letters).")


def grounded_sources(r):
    try:
        chunks = r.candidates[0].grounding_metadata.grounding_chunks or []
        return [{"name": (c.web.title or "source")[:40], "url": c.web.uri}
                for c in chunks if c.web and c.web.uri][:3]
    except Exception:
        return []


def wiki_answer(q, out):
    """Free fallback that needs no key: top Wikipedia result shown inside the chat."""
    lang = "hi" if re.search(r"[\u0900-\u097F]", q) else "en"
    try:
        r = requests.get("https://" + lang + ".wikipedia.org/w/api.php", params={
            "action": "query", "list": "search", "srsearch": q, "srlimit": 3,
            "format": "json", "utf8": 1}, headers={"User-Agent": "JarvisAI/1.0"}, timeout=8).json()
        hits = r.get("query", {}).get("search", [])
        if not hits:
            return False
        top = hits[0]["title"]
        stop = {"what", "tell", "about", "kaun", "hain", "baare", "bare", "batao", "bataiye", "samjhao", "jaanna"}
        words = [w for w in re.findall(r"[a-z\u0900-\u097f]{4,}", q.lower()) if w not in stop]
        if words and not any(w in top.lower() for w in words):
            return False  # result is about something else: better to say "not found" than show wrong info
        s = requests.get("https://" + lang + ".wikipedia.org/api/rest_v1/page/summary/" +
                         urllib.parse.quote(top.replace(" ", "_")),
                         headers={"User-Agent": "JarvisAI/1.0"}, timeout=8).json()
        text = " ".join(s.get("extract", "").split(". ")[:3]).strip()
        if not text:
            return False
        out["replies"].append(text)
        for h in hits[:3]:
            link(out, "Wikipedia: " + h["title"],
                 "https://" + lang + ".wikipedia.org/wiki/" + urllib.parse.quote(h["title"].replace(" ", "_")),
                 auto=False)
        return True
    except Exception as e:
        print("WIKI ERROR:", e)
        return False


def web_answer(q, out):
    """Search the web and show the answer INSIDE the chat (no new tab)."""
    r = _gemini_raw(q[:400], WEB_SYSTEM, search=True)
    if r:
        out["replies"].append((r.text or "").strip()[:1500])
        for src in grounded_sources(r):
            link(out, src["name"], src["url"], auto=False)
        return True
    # The live-search tool has a smaller free limit. Answer without it instead of giving up.
    r = _gemini_raw(q[:400], WEB_SYSTEM)
    if r:
        out["replies"].append((r.text or "").strip()[:1500])
        return True
    hint = ai_error_hint()
    if hint:
        out["replies"].append(hint)
    if wiki_answer(q, out):
        return True
    if not hint:
        out["replies"].append("Mujhe iska jawab nahi mil paya.")
    return False


def show_map(out, place):
    out["map"] = {"q": place}
    link(out, "Google Maps: " + place, "https://www.google.com/maps/search/" + urllib.parse.quote(place), auto=False)
    out["replies"].append("Showing " + place + " on the map")


def ask_gemini(prompt):
    """Short plain-text answer (used for jokes etc.)."""
    return _gemini_call(prompt[:500],
                        "You are Jarvis, a voice assistant. Answer in 2-3 short plain sentences, no markdown. "
                        "Reply in the user's language.", max_tokens=600)


def ai_plan(q, history):
    """Ask Gemini to turn the command (with chat history) into a list of actions."""
    contents = []
    for h in history[-10:]:
        role = "user" if h["role"] == "user" else "model"
        if not contents and role == "model":
            continue
        contents.append({"role": role, "parts": [{"text": h["content"]}]})
    contents.append({"role": "user", "parts": [{"text": q[:600]}]})
    txt = _gemini_call(contents, SYSTEM_PROMPT, json_mode=True)
    if not txt:
        return None
    clean = re.sub(r"^```(?:json)?|```$", "", txt.strip(), flags=re.M).strip()
    try:
        plan = json.loads(clean)
    except Exception:
        # Model ignored the JSON format: treat the raw text as a plain answer.
        return [{"a": "say", "text": txt}]
    if isinstance(plan, dict):
        plan = plan.get("actions", [plan] if "a" in plan else [])
    return plan if isinstance(plan, list) and plan else None


# ---------- sites ----------
SITES = {
    "youtube": "https://youtube.com", "google": "https://google.com",
    "gmail": "https://mail.google.com", "whatsapp": "https://web.whatsapp.com",
    "instagram": "https://instagram.com", "facebook": "https://facebook.com",
    "github": "https://github.com", "linkedin": "https://linkedin.com",
    "chatgpt": "https://chat.openai.com", "claude": "https://claude.ai",
    "maps": "https://maps.google.com", "drive": "https://drive.google.com",
    "spotify": "https://open.spotify.com", "amazon": "https://amazon.in",
    "flipkart": "https://flipkart.com", "twitter": "https://x.com",
    "colab": "https://colab.research.google.com", "netflix": "https://netflix.com",
}

# Voice recognition often mishears site names.
ALIASES = {
    "utube": "youtube", "utub": "youtube", "youtub": "youtube", "yutube": "youtube",
    "youtu": "youtube", "yourtube": "youtube", "youdo": "youtube", "youdoo": "youtube",
    "youtubee": "youtube", "gmale": "gmail", "gmil": "gmail", "jimail": "gmail",
    "whatsap": "whatsapp", "watsapp": "whatsapp", "whatsup": "whatsapp",
    "insta": "instagram", "fb": "facebook", "gpt": "chatgpt", "map": "maps",
    "googl": "google", "spotifi": "spotify", "spotifay": "spotify",
    "यूट्यूब": "youtube", "गूगल": "google", "जीमेल": "gmail", "व्हाट्सएप": "whatsapp",
    "स्पोटिफाई": "spotify", "इंस्टाग्राम": "instagram", "फेसबुक": "facebook",
}


def resolve_site(name):
    key = re.sub(r"[^a-z0-9\u0900-\u097f]", "", name.lower())
    key = ALIASES.get(key, key)
    if key in SITES:
        return key
    close = difflib.get_close_matches(key, list(SITES.keys()), n=1, cutoff=0.72)
    return close[0] if close else None


# ---------- safe calculator (no eval) ----------
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg,
       ast.Mod: operator.mod}


def _eval(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
        return n.value
    if isinstance(n, ast.BinOp):
        left, right = _eval(n.left), _eval(n.right)
        if isinstance(n.op, ast.Pow) and abs(right) > 100:
            raise ValueError("exponent too large")
        return OPS[type(n.op)](left, right)
    if isinstance(n, ast.UnaryOp):
        return OPS[type(n.op)](_eval(n.operand))
    raise ValueError("unsupported")


def calc(text):
    t = text
    words = [("multiplied by", "*"), ("divided by", "/"), ("plus", "+"), ("minus", "-"),
             ("times", "*"), ("into", "*"), ("power", "**"), ("by", "/"), ("x", "*"), ("mod", "%")]
    for a, b in words:
        t = re.sub(r"\b" + re.escape(a) + r"\b", b, t)
    t = re.sub(r"[^0-9+\-*/().% ]", "", t).strip()
    return round(_eval(ast.parse(t, mode="eval").body), 4)


def link(out, name, url, auto=True):
    """auto=True means the browser should try to open it by itself."""
    out["links"].append({"name": name, "url": url, "auto": auto})


# ---------- YouTube ----------
def youtube_ids(query, n=8):
    """Return up to n video IDs for a query. API key first, scraping as backup."""
    key = os.getenv("YOUTUBE_API_KEY")
    if key:
        try:
            r = requests.get("https://www.googleapis.com/youtube/v3/search", params={
                "part": "snippet", "q": query, "type": "video", "videoEmbeddable": "true",
                "maxResults": n, "key": key}, timeout=8)
            ids = [i["id"]["videoId"] for i in r.json().get("items", []) if i.get("id", {}).get("videoId")]
            if ids:
                return ids
        except Exception as e:
            print("YOUTUBE API ERROR:", e)
    try:
        r = requests.get("https://www.youtube.com/results", params={"search_query": query},
                         headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9",
                                  "Cookie": "CONSENT=YES+1"}, timeout=8)
        found = re.findall(r'"videoId":"([\w-]{11})"', r.text)
        return list(dict.fromkeys(found))[:n]
    except Exception:
        return []


def play_on(out, target, query):
    """target = 'youtube' or 'spotify'."""
    if out["links"] and out["links"][-1]["url"] == SITES.get(target):
        out["links"].pop()  # "open youtube and play X": no need to open the home page too
    if target == "spotify":
        link(out, "Spotify: " + query, "https://open.spotify.com/search/" + urllib.parse.quote(query))
        out["replies"].append("Opening " + query + " on Spotify")
        return
    ids = youtube_ids(query)
    yt = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(query)
    if ids:
        out["player"] = {"ids": ids, "title": query}
        link(out, "YouTube: " + query, "https://www.youtube.com/watch?v=" + ids[0], auto=False)
        out["replies"].append("Playing " + query)
    else:
        link(out, "YouTube: " + query, yt)
        out["replies"].append("I could not load the player, so I opened YouTube results for " + query)


def run_plan(plan, out):
    has_search = any(isinstance(x, dict) and x.get("a") in ("google", "web_search") for x in plan[:4])
    for act in plan[:4]:
        if not isinstance(act, dict):
            continue
        a = str(act.get("a", ""))
        qy = str(act.get("q", ""))[:150]
        if a == "open":
            name = str(act.get("site", ""))[:60]
            site = resolve_site(name)
            if site:
                link(out, site, SITES[site])
                out["replies"].append("Opening " + site)
            elif re.fullmatch(r"[a-z0-9\-]+(\.[a-z0-9\-]+)*\.[a-z]{2,}", name.lower().replace(" ", "")):
                link(out, name, "https://" + name.lower().replace(" ", ""))
                out["replies"].append("Opening " + name)
            elif name:
                web_answer(name, out)
        elif a == "youtube_play" and qy:
            play_on(out, "youtube", qy)
        elif a == "youtube_search" and qy:
            play_on(out, "youtube", qy)
        elif a == "spotify" and qy:
            play_on(out, "spotify", qy)
        elif a in ("google", "web_search") and qy:
            web_answer(qy, out)
        elif a == "maps" and qy:
            show_map(out, qy)
        elif a == "stop_music":
            out["stop_player"] = True
            out["replies"].append("Music stopped")
        elif a == "say":
            text = str(act.get("text", "")).strip()[:1500]
            if text and not has_search:  # the search result is the answer, so skip "I am searching..." filler
                out["replies"].append(text)


# ---------- patterns ----------
SONG_WORDS = r"(?:gaane|gane|gaana|gana|songs?|music|गाने|गाना|गीत)"
PLAY_VERBS = r"(?:chalao|chala do|chalado|bajao|baja do|bajado|sunao|suna do|lagao|laga do|play|चलाओ|बजाओ|सुनाओ|लगाओ)"
SINGER_RE = re.compile(r"^(?:play\s+)?(.+?)\s+(?:ke|ki|ka|के|की|का)\s+" + SONG_WORDS +
                       r"(?:\s+" + PLAY_VERBS + r")?(?:\s+(?:on|par|pe)\s+(?:youtube|spotify))?$")
SONGS_OF_RE = re.compile(r"^(?:play\s+)?(?:songs?|music|gaane|gaana)\s+(?:of|by)\s+(.+)$")
PLAY_RE = re.compile(r"^(?:play|gaana bajao|gana bajao|bajao|chalao|प्ले|गाना बजाओ)\s+(.+)$")
STOP_RE = re.compile(r"^(?:stop|pause|band kar|band karo|stop the|गाना बंद|बंद करो|रुको)\s*(?:the\s+)?"
                     r"(?:music|song|songs|gaana|gana|player|video|it|karo|kar do)?\s*$|"
                     r"^(?:music|gaana|gana|song)\s+(?:band|stop)(?:\s+(?:karo|kar do))?$")


def clean_play_query(s):
    s = re.sub(r"\b(?:on|in|par|pe)\s+(?:youtube|spotify)\b", "", s).strip()
    s = re.sub(r"\b(?:youtube|spotify)\s+(?:par|pe|me|mein)\b", "", s).strip()
    return s


# ---------- one command ----------
def handle(q, out, st):
    q = q.strip()
    if not q:
        return
    ql = q.lower().rstrip(".?!")

    if ql in ("help", "what can you do", "commands", "madad", "kya kar sakte ho"):
        out["replies"].append(
            "I can open sites, play songs by singer name, answer any question, search, show weather and news, "
            "keep notes and tasks, set timers, calculate, show maps, prepare WhatsApp messages and tell jokes. "
            "You can chain tasks with the word and.")
        return

    # stop music
    if STOP_RE.match(ql):
        out["stop_player"] = True
        out["replies"].append("Music stopped")
        return

    # timer / reminder
    m = re.search(r"(\d+)\s*(second|sec|minute|min|hour|ghante|ghanta|घंटे|घंटा|मिनट|सेकंड)", ql)
    if m and any(w in ql for w in ("timer", "remind", "alarm", "टाइमर")):
        n, unit = int(m.group(1)), m.group(2)
        if unit.startswith(("hour", "ghant", "घंट")):
            secs, name = n * 3600, "hour"
        elif unit.startswith(("min", "मिनट")):
            secs, name = n * 60, "minute"
        else:
            secs, name = n, "second"
        label = "your timer"
        if "remind" in ql:
            m2 = re.search(r"\b(?:to|ki)\s+(.+?)(?:\s+in\s+\d+.*)?$", q, flags=re.I)
            if m2:
                label = m2.group(1)
        out["timers"].append({"seconds": min(secs, 86400), "label": label})
        out["replies"].append("Timer set for " + str(n) + " " + name + ("s" if n != 1 else ""))
        return

    # notes and tasks (stored in the user's own browser)
    m = re.match(r"^(add note|take note|note)\s+(.+)$", q, flags=re.I)
    if m:
        t = m.group(2)[:200]
        if len(st["notes"]) < 50:
            st["notes"].append(t)
        out["replies"].append("Note saved: " + t)
        return
    if "show notes" in ql or "read notes" in ql or ql in ("notes", "my notes"):
        if st["notes"]:
            out["replies"].append("Your notes: " + "; ".join(str(i + 1) + ". " + n for i, n in enumerate(st["notes"])))
        else:
            out["replies"].append("You have no notes yet")
        return
    m = re.match(r"^(add task|task)\s+(.+)$", q, flags=re.I)
    if m:
        t = m.group(2)[:200]
        if len(st["tasks"]) < 50:
            st["tasks"].append(t)
        out["replies"].append("Task added: " + t)
        return
    if "show tasks" in ql or "my tasks" in ql or re.search(r"\b(?:todo|to do list)\b", ql):
        if st["tasks"]:
            out["replies"].append("Your tasks: " + "; ".join(str(i + 1) + ". " + t for i, t in enumerate(st["tasks"])))
        else:
            out["replies"].append("You have no tasks yet")
        return
    if "clear notes" in ql:
        st["notes"].clear()
        out["replies"].append("Notes cleared")
        return
    if "clear tasks" in ql:
        st["tasks"].clear()
        out["replies"].append("Tasks cleared")
        return

    # whatsapp: "whatsapp 919876543210 hello"
    m = re.match(r"(?:send )?whatsapp (?:to )?(\d{10,13})\s*(?:saying|message)?\s*(.*)", q, flags=re.I)
    if m:
        num = m.group(1) if len(m.group(1)) > 10 else "91" + m.group(1)
        link(out, "WhatsApp message", "https://wa.me/" + num + "?text=" + urllib.parse.quote(m.group(2)))
        out["replies"].append("WhatsApp message is ready")
        return

    # music: "arijit singh ke gaane chalao", "songs of atif aslam", "play kesariya"
    s = None
    m = SINGER_RE.match(ql) or SONGS_OF_RE.match(ql)
    if m:
        s = clean_play_query(m.group(1)) + " songs"
    else:
        m = PLAY_RE.match(ql)
        if m:
            s = m.group(1)
    if s is not None:
        target = "spotify" if ("spotify" in ql or st.get("last_site") == "spotify") else "youtube"
        s = clean_play_query(s)
        if s in ("", "music", "song", "songs", "gaana", "gana", "गाना"):
            s = "latest hindi songs"
        play_on(out, target, s)
        return

    # maps
    m = re.match(r"(?:navigate to|directions to|map of|show map of)\s+(.*)", ql)
    if m:
        show_map(out, m.group(1))
        return

    # youtube search (no autoplay)
    m = re.match(r"(?:search|find|dhundo)\s+(.*?)\s+(?:on|in|par|pe)\s+youtube$", ql) or \
        re.match(r"youtube (?:search|par search)\s+(.*)", ql)
    if m:
        play_on(out, "youtube", m.group(1))
        return

    # google search
    m = re.match(r"(?:search for|search|google|dhundo)\s+(.*)", ql)
    if m:
        web_answer(m.group(1), out)
        return

    # open a site
    m = re.match(r"^(?:open|ओपन)\s+(.+)$", ql) or re.match(r"^(.+?)\s+(?:kholo|khol do|khol de|खोलो|खोल दो)$", ql)
    if m:
        name = m.group(1).strip()
        site = resolve_site(name)
        if site:
            link(out, site, SITES[site])
            st["last_site"] = site
            out["replies"].append("Opening " + site)
        elif re.fullmatch(r"[a-z0-9\-]+(\.[a-z0-9\-]+)*\.(com|in|org|net|io|ai|co|app|dev)", name.replace(" ", "")):
            link(out, name, "https://" + name.replace(" ", ""))
            out["replies"].append("Opening " + name)
        else:
            out["replies"].append("Mujhe site '" + name + "' nahi pata. Main iske baare me search karta hun.")
            web_answer(name, out)
        return

    # weather: "weather in delhi", "delhi ka mausam", "mausam jabalpur"
    if re.search(r"\b(?:weather|mausam)\b|मौसम", ql):
        city = None
        m = re.search(r"(?:weather|mausam|मौसम)\s+(?:in|of|at|for|ka|ki)?\s*(.+)$", ql) or \
            re.search(r"^(?:what(?:'s| is) the\s+)?(.+?)\s+(?:ka|ki|me|mein|का|की|में)\s+(?:weather|mausam|मौसम)", ql)
        if m:
            city = re.sub(r"\b(?:kaisa|kaisi|kya|hai|today|aaj|how|is|the|like|right now)\b", "", m.group(1)).strip()
        if city:
            try:
                w = requests.get("https://wttr.in/" + urllib.parse.quote(city) + "?format=%C,+%t,+humidity+%h",
                                 timeout=8).text.strip()
                out["replies"].append("Weather in " + city + ": " + w)
            except Exception:
                out["replies"].append("Could not fetch the weather right now")
        else:
            out["replies"].append("Which city? Say for example: weather in Delhi")
        return

    # news
    if re.search(r"\b(?:news|khabar|khabrein)\b", ql):
        try:
            r = requests.get("https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en", timeout=8)
            titles = [i.find("title").text.rsplit(" - ", 1)[0] for i in ET.fromstring(r.content).iter("item")][:5]
            out["replies"].append("Top news: " + ". ".join(titles))
        except Exception:
            out["replies"].append("Could not fetch the news right now")
        return

    # time / date (only for short, clear questions so real questions go to the AI)
    if re.fullmatch(r"(?:(?:tell me |what(?:'s| is) |what )?(?:the )?(?:current )?time(?: now| please| is it| is it now)?|"
                    r"(?:abhi )?(?:samay|time) kya (?:hai|hua hai)|(?:abhi )?kitne baje (?:hain?|hai))", ql):
        out["replies"].append(st["now"].strftime("The time is %I:%M %p"))
        return
    if re.fullmatch(r"(?:(?:tell me |what(?:'s| is) |what )?(?:the )?(?:today'?s )?(?:date|day)(?: today)?|today'?s date|"
                    r"aaj (?:ki )?(?:date|tarikh)(?: kya hai)?|aaj kya (?:date|tarikh|din) hai)", ql):
        out["replies"].append(st["now"].strftime("Today is %A, %d %B %Y"))
        return

    # calculator (before the AI so "what is 5 plus 5" is answered instantly)
    if ql.startswith(("calculate", "calc ")) or re.search(
            r"\d\s*(?:\+|-|\*|/|plus|minus|times|into|x|divided by|multiplied by|mod|power)\s*\d", ql):
        try:
            out["replies"].append("The answer is " + str(calc(re.sub(r"^calc(?:ulate)?\s*", "", ql))))
            return
        except Exception:
            pass

    # joke
    if re.search(r"\b(?:joke|chutkula)\b", ql):
        try:
            j = requests.get("https://official-joke-api.appspot.com/random_joke", timeout=8).json()
            out["replies"].append(j["setup"] + " ... " + j["punchline"])
        except Exception:
            out["replies"].append(ask_gemini("Tell one short clean joke") or "Could not fetch a joke right now")
        return

    # everything else: Gemini (any question, chat, or a complex command)
    plan = ai_plan(q, st["history"])
    if plan:
        run_plan(plan, out)
        return

    # Gemini did not answer: show the reason and a free Wikipedia answer inside the chat
    hint = ai_error_hint()
    if hint:
        out["replies"].append(hint)
    if not wiki_answer(q, out) and not hint:
        out["replies"].append("Mujhe iska jawab nahi mil paya.")


COMMAND_START = re.compile(
    r"^(?:open|play|search|google|note|add|set|remind|weather|navigate|whatsapp|send|show|ओपन|प्ले)\b|"
    r".+\s(?:kholo|chalao|bajao)$", re.I)
SPLIT = re.compile(
    r"\s+(?:and then|and|then|aur|phir|also)\s+"
    r"(?=(?:open|play|search|google|what|who|tell|weather|time|date|note|add|show|remind|set|"
    r"calculate|news|joke|navigate|whatsapp|send|explain|write|translate|summarize|ask|stop)\b)", re.I)


def split_commands(text):
    """Split 'open youtube and play X' into two commands. Questions are never split."""
    if COMMAND_START.match(text.strip()):
        return [p for p in SPLIT.split(text) if p.strip()]
    return [text]


def clean_list(v):
    if not isinstance(v, list):
        return []
    return [str(x)[:200] for x in v][:50]


def clean_history(v):
    if not isinstance(v, list):
        return []
    res = []
    for h in v[-12:]:
        if isinstance(h, dict) and h.get("role") in ("user", "assistant") and isinstance(h.get("content"), str):
            res.append({"role": h["role"], "content": h["content"][:600]})
    return res


def get_now(tzname):
    if ZoneInfo is not None:
        for name in (tzname, "Asia/Kolkata"):
            try:
                return datetime.datetime.now(ZoneInfo(name))
            except Exception:
                continue
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    return datetime.datetime.now(ist)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    return {"status": "success", "message": "Jarvis backend is working",
            "ai": bool(gclient), "youtube_api": bool(os.getenv("YOUTUBE_API_KEY"))}


@app.route("/api/diagnose")
def diagnose():
    """Open /api/diagnose: tests every model with a plain call and a JSON call (what chat uses)."""
    if not gclient:
        return {"ok": False, "error": "GEMINI_API_KEY not loaded from .env"}
    rows = []
    for name in MODELS:
        row = {"model": name}
        for label, js in (("plain", False), ("json", True)):
            try:
                cfg = {"max_output_tokens": 1000}
                if js:
                    cfg["response_mime_type"] = "application/json"
                r = gclient.models.generate_content(
                    model=name, config=cfg,
                    contents='Return JSON {"ok": true}' if js else "Say hello in one short sentence.")
                row[label] = "OK: " + ((r.text or "EMPTY ANSWER").strip()[:60])
            except Exception as e:
                row[label] = "ERROR: " + str(e)[:250]
        rows.append(row)
    return {"results": rows, "youtube_api_key_set": bool(os.getenv("YOUTUBE_API_KEY"))}


@app.errorhandler(429)
def too_many(_e):
    return jsonify({"error": "Too many requests. Please wait a minute and try again."}), 429


@app.route("/api/chat", methods=["POST"])
@chat_limit
def chat():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", ""))[:400].strip()
    print("CMD:", text, flush=True)
    now = get_now(str(data.get("tz", "Asia/Kolkata")))
    st = {"notes": clean_list(data.get("notes")), "tasks": clean_list(data.get("tasks")),
          "history": clean_history(data.get("history")), "now": now}
    out = {"replies": [], "links": [], "timers": []}
    for part in split_commands(text):
        try:
            handle(part, out, st)
        except Exception as e:
            print("HANDLE ERROR:", e)
            out["replies"].append("Sorry, something went wrong with that command")
    out["notes"], out["tasks"] = st["notes"], st["tasks"]
    return jsonify(out)


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", 5000)))
