import os, json, subprocess, requests
from urllib.parse import urlparse

# --- Charge les clés depuis .env (jamais sur GitHub) ---
if os.path.exists(".env"):
    for line in open(".env"):
        if "=" in line and not line.startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ[k] = v

# --- Fournisseurs, essayés dans l'ordre. Change les modèles ici si besoin ---
PROVIDERS = [
    {"name": "Groq", "key": "GROQ_KEY",
     "url": "https://api.groq.com/openai/v1/chat/completions",
     "model": "llama-3.3-70b-versatile"},
    {"name": "Gemini", "key": "GEMINI_KEY",
     "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
     "model": "gemini-2.0-flash"},
    {"name": "OpenRouter", "key": "OPENROUTER_KEY",
     "url": "https://openrouter.ai/api/v1/chat/completions",
     "model": "deepseek/deepseek-chat-v3-0324:free"},
]

SYSTEM = """Tu es un agent de programmation qui travaille dans Termux (Android).
Réponds UNIQUEMENT en JSON valide, sans texte autour, avec UNE action :
{"cmd": "commande shell"}                         exécuter une commande
{"write": {"path": "dossier/fichier.py", "content": "contenu complet"}}   créer ou écraser un fichier
{"done": "message final"}                         tâche terminée
Tu vois le résultat de chaque action avant de continuer. Échappe bien les retours à la ligne (\\n) et guillemets dans le JSON."""

# ---------- Mémoire Neon (optionnelle, via l'API HTTP : rien à compiler) ----------
NEON = os.environ.get("NEON_URL")

def sql(query, params=None):
    if not NEON:
        return []
    host = urlparse(NEON).hostname
    try:
        r = requests.post(f"https://{host}/sql",
            headers={"Neon-Connection-String": NEON, "Content-Type": "application/json"},
            json={"query": query, "params": params or []}, timeout=30)
        return r.json().get("rows", [])
    except Exception as e:
        print(f"⚠️  Neon indisponible ({e})")
        return []

def init_db():
    sql("CREATE TABLE IF NOT EXISTS tasks (id serial PRIMARY KEY, task text, result text, created timestamptz DEFAULT now())")

def history():
    rows = sql("SELECT task, result FROM tasks ORDER BY id DESC LIMIT 5")
    if not rows:
        return ""
    lines = [f"- {r['task']} => {r['result']}" for r in reversed(rows)]
    return "Tâches récentes (mémoire) :\n" + "\n".join(lines)

def save(task, result):
    sql("INSERT INTO tasks (task, result) VALUES ($1, $2)", [task, result[:1000]])

# ---------- Appel du modèle : rotation des clés puis des fournisseurs ----------
import time, re
DEAD = {}  # clé épuisée -> heure de retour

def keys_for(prefix):
    """Trouve GROQ_KEY, GROQ_KEY_1, GROQ_KEY_2... dans l'ordre."""
    found = [(k, v.strip()) for k, v in os.environ.items()
             if (k == prefix or k.startswith(prefix + "_")) and v.strip()]
    def num(kv):
        m = re.search(r"(\d+)$", kv[0])
        return int(m.group(1)) if m else 0
    return sorted(found, key=num)

def ask(msgs):
    for p in PROVIDERS:
        for name, key in keys_for(p["key"]):
            if DEAD.get(name, 0) > time.time():
                continue
            try:
                r = requests.post(p["url"],
                    headers={"Authorization": f"Bearer {key}"},
                    json={"model": p["model"], "messages": msgs}, timeout=90)
            except Exception as e:
                print(f"⚠️  {name} erreur réseau ({e}), clé suivante...")
                continue
            if r.status_code == 200:
                return r.json()["choices"][0]["message"]["content"]
            if r.status_code == 404:
                print(f"⚠️  {p['name']} : modèle introuvable, change-le dans PROVIDERS.")
                break
            # 429 quota, 401/403 clé invalide, 5xx : on met la clé de côté
            DEAD[name] = time.time() + (86400 if r.status_code in (401, 403) else 3600)
            print(f"⚠️  {name} indisponible ({r.status_code}), clé suivante...")
    raise SystemExit("❌ Toutes les clés sont épuisées. Réessaie plus tard.")

def parse(text):
    try:
        return json.loads(text[text.index("{"):text.rindex("}") + 1])
    except Exception:
        return {"done": text}

def confirm(auto):
    if auto:
        return True, True
    rep = input("Valider ? [o]ui / [n]on / [a]uto : ").lower()
    return rep in ("o", "a"), rep == "a"

def run_task(task, auto):
    msgs = [{"role": "system", "content": SYSTEM}]
    mem = history()
    if mem:
        msgs.append({"role": "system", "content": mem})
    msgs.append({"role": "user", "content": task})
    for _ in range(25):
        reply = ask(msgs)
        msgs.append({"role": "assistant", "content": reply})
        step = parse(reply)

        if "done" in step:
            print("\n✅", step["done"])
            save(task, step["done"])
            return auto

        if "write" in step:
            w = step["write"]
            path, content = w.get("path", ""), w.get("content", "")
            print(f"\n📝 Créer {path} ({len(content)} caractères)")
            ok, auto = confirm(auto)
            if not ok:
                msgs.append({"role": "user", "content": "Refusé par l'utilisateur."})
                continue
            try:
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                open(path, "w").write(content)
                out = f"Fichier {path} écrit."
            except Exception as e:
                out = f"Erreur: {e}"
            print(out)
            msgs.append({"role": "user", "content": f"Résultat:\n{out}"})
            continue

        cmd = step.get("cmd", "")
        print(f"\n$ {cmd}")
        ok, auto = confirm(auto)
        if not ok:
            msgs.append({"role": "user", "content": "Refusé par l'utilisateur."})
            continue
        try:
            p = subprocess.run(cmd, shell=True, capture_output=True,
                               text=True, timeout=120)
            out = (p.stdout + p.stderr)[-3000:] or "(aucune sortie)"
        except Exception as e:
            out = f"Erreur: {e}"
        print(out)
        msgs.append({"role": "user", "content": f"Résultat:\n{out}"})
    return auto

if __name__ == "__main__":
    init_db()
    auto = False
    while True:
        task = input("\n🧠 Ta demande (ou 'q') : ")
        if task.strip() == "q":
            break
        auto = run_task(task, auto)
