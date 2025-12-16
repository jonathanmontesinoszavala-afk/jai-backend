import os
import json
import re
from datetime import datetime
from math import sqrt
from time import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import httpx
from openai import OpenAI

# =========================
# BASIC SETUP
# =========================

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # public access
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

openai_key = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=openai_key) if openai_key else None

# =========================
# MEMORY (PER USER)
# =========================

DATA_DIR = "jai_data"
MEMORY_FILE = os.path.join(DATA_DIR, "memory.json")
os.makedirs(DATA_DIR, exist_ok=True)

if os.path.exists(MEMORY_FILE):
    with open(MEMORY_FILE, "r", encoding="utf-8") as f:
        memory = json.load(f)
else:
    memory = {"users": {}}

def save_memory():
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(memory, f, indent=4)

def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

# =========================
# RATE LIMIT (ANTI-SPAM)
# =========================

rate_limit = {}

def allow_request(username):
    t = time()
    last = rate_limit.get(username, 0)
    if t - last < 1:
        return False
    rate_limit[username] = t
    return True

# =========================
# INPUT MODELS
# =========================

class ChatRequest(BaseModel):
    username: str
    message: str

# =========================
# MATH ENGINE (SAFE)
# =========================

def extract_math(text):
    text = text.replace("x", "*").replace("X", "*").replace(" ", "")
    match = re.findall(r'[0-9+\-*/^().sqrt]+', text)
    return match[0] if match else None

def solve_math(text):
    if "=" in text or "?" in text:
        return None
    expr = extract_math(text)
    if not expr:
        return None
    try:
        expr = expr.replace("^", "**")
        return eval(expr, {"__builtins__": None, "sqrt": sqrt})
    except:
        return None

# =========================
# WEB SEARCH (DUCKDUCKGO)
# =========================

async def web_search(query):
    async with httpx.AsyncClient() as c:
        url = f"https://api.duckduckgo.com/?q={query}&format=json&no_redirect=1"
        try:
            r = await c.get(url, timeout=5)
            data = r.json()
            return data.get("AbstractText") or "No clear result found."
        except:
            return "Web search failed."

# =========================
# AI FALLBACK
# =========================

async def ai_reply(prompt):
    if not client:
        return "AI is currently unavailable."

    try:
        r = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.6,
            max_tokens=300
        )
        return r.choices[0].message.content.strip()
    except:
        return "AI error occurred."

# =========================
# CHAT ENDPOINT
# =========================

@app.post("/chat")
async def chat(req: ChatRequest):
    user = req.username.strip()
    msg = req.message.strip()

    if not user or not msg:
        return {"response": "Username and message required."}

    if not allow_request(user):
        return {"response": "Slow down."}

    memory["users"].setdefault(user, {"conversation": []})

    # Math first
    result = solve_math(msg)
    if result is not None:
        reply = f"The answer is {result}"
    else:
        # AI fallback
        reply = await ai_reply(msg)

        # If AI fails, try web search
        if "I don't know" in reply.lower():
            reply = await web_search(msg)

    memory["users"][user]["conversation"].append({
        "time": now(),
        "user": msg,
        "jai": reply
    })
    save_memory()

    return {"response": reply}

# =========================
# SYSTEM DIAGNOSTIC
# =========================

@app.post("/command")
async def command(req: ChatRequest):
    if req.message.lower() == "arc-reactor-diagnostic":
        return {
            "response": f"Users: {len(memory['users'])} | Total messages: {sum(len(u['conversation']) for u in memory['users'].values())}"
        }

    return {"response": "Unknown command."}

print("JAI backend ready.")
