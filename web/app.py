import os, requests
from functools import wraps
from flask import Flask, request, redirect, render_template_string, Response

app = Flask(__name__)
TOKEN = os.environ["GITHUB_TOKEN"]          # fine-grained PAT: Actions read/write
REPO = os.environ["GITHUB_REPO"]            # যেমন "yourname/fanedit"
PASSWORD = os.environ.get("APP_PASSWORD", "")
API = f"https://api.github.com/repos/{REPO}"
H = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json"}


def guard(f):
    @wraps(f)
    def w(*a, **k):
        au = request.authorization
        if PASSWORD and (not au or au.password != PASSWORD):
            return Response("login", 401, {"WWW-Authenticate": 'Basic realm="fanedit"'})
        return f(*a, **k)
    return w


PAGE = """
<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>Fan Edit</title>
<style>body{font-family:sans-serif;max-width:720px;margin:2rem auto;padding:0 1rem}
input,select{width:100%;padding:.5rem;margin:.2rem 0 .8rem;box-sizing:border-box}
button{padding:.6rem 1.2rem}td,th{padding:.3rem .6rem;border-bottom:1px solid #ddd;text-align:left}</style>
<h2>Fan Edit Runner</h2>
{% if msg %}<p><b>{{msg}}</b></p>{% endif %}
<form method=post action=/run>
 Mode<select name=mode><option>candidates</option><option>build</option></select>
 Movie URL<input name=movie_url required>
 Music URL (build)<input name=music_url>
 Clips (build) — 12:30-12:40,45:10-45:18<input name=clips>
 Every N beats<input name=every value=2>
 Speed<input name=speed value=0.85>
 Length (sec)<input name=length value=25>
 <button>Run</button>
</form>
<h3>সাম্প্রতিক runs</h3>
<table><tr><th>#</th><th>Status</th><th>Result</th></tr>
{% for r in runs %}<tr><td>{{r.id}}</td><td>{{r.status}} {{r.conclusion or ''}}</td>
<td>{% for a in r.arts %}<a href="/download/{{a}}">download</a> {% endfor %}</td></tr>{% endfor %}
</table>
"""


@app.get("/")
@guard
def index():
    runs = []
    r = requests.get(f"{API}/actions/workflows/edit.yml/runs?per_page=8", headers=H, timeout=20)
    for run in r.json().get("workflow_runs", []):
        arts = []
        if run["status"] == "completed":
            ar = requests.get(f"{API}/actions/runs/{run['id']}/artifacts", headers=H, timeout=20).json()
            arts = [a["id"] for a in ar.get("artifacts", []) if not a["expired"]]
        run["arts"] = arts
        runs.append(type("R", (), run))
    return render_template_string(PAGE, runs=runs, msg=request.args.get("msg"))


@app.post("/run")
@guard
def run():
    inputs = {k: v for k, v in request.form.items() if v}
    r = requests.post(f"{API}/actions/workflows/edit.yml/dispatches", headers=H,
                      json={"ref": "main", "inputs": inputs}, timeout=20)
    return redirect("/?msg=" + ("Started" if r.status_code == 204 else f"Error {r.status_code}"))


@app.get("/download/<int:aid>")
@guard
def download(aid):
    r = requests.get(f"{API}/actions/artifacts/{aid}/zip", headers=H,
                     allow_redirects=False, timeout=20)
    return redirect(r.headers["Location"])
