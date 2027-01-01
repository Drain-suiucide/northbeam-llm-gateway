"""Build the standalone educational simulator from an explicit asset list."""

import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src = root / "app/static"
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
html = (src / "index.html").read_text(encoding="utf8")
for start, stop in [
    ('  <section class="transport">', "</article>"),
    ('  <section id="access">', "</article>"),
]:
    html = html[: html.index(start)] + html[html.index(stop, html.index(start)) :]
html = (
    html.replace("/static/", "./")
    .replace('  <script defer src="./access.js"></script>', "")
    .replace(
        '<script defer src="./app.js">',
        '<script defer src="./demo.js"></script>\\n  <script defer src="./app.js">',
    )
    .replace(
        '<a href="/docs">API docs ↗</a>',
        '<a href="https://github.com/Drain-suiucide/northbeam-llm-gateway">Source</a>',
    )
    .replace("Local inference and demo estimates", "Browser simulation · sample data")
    .replace("GitHub ↗", "GitHub")
    .replace(">←</button>", ">Previous</button>")
    .replace(">→</button>", ">Next</button>")
    .replace("Northbeam LLM Gateway", "Northbeam · Interactive demo")
    .replace(
        "<main>",
        '<main><p class="demoNote"><b>Interactive demo</b> · Simulated responses and metrics. Requests stay in this tab. Reload to reset.</p>',
    )
    .replace("Checking Ollama...", "Demo")
    .replace(
        "Classify this customer request: please update the delivery status.",
        "Where is my delivery?",
    )
    .replace("across this gateway", "in this tab")
    .replace("\\n  <script", "\n  <script")
)
(out / "index.html").write_text(html, encoding="utf8")
for name in ["app.js", "rules.js", "activity.js"]:
    js = (src / name).read_text(encoding="utf8").replace("fetch(", "demoFetch(")
    if name == "app.js":
        js = js.split("$('#check').onclick")[0]
        js = (
            js[: js.index("engine.onchange")]
            + """engine.replaceChildren(new Option('Auto / simulation', 'auto'),
          new Option('Llama 3.2 / 3B', 'llama3.2:3b'),new Option('Llama 3.1 / 8B', 'llama3.1:8b'));
engine.disabled = false;
$('#send').disabled = false;
"""
            + js[js.index("async function refresh") :]
        )
        js = js.replace("Generating locally...", "Simulating…").replace("'LOCAL'", "'DEMO'")
    if name == "rules.js":
        js = js.replace("$('#baseUrl').textContent = location.origin + '/v1';", "").replace(
            "Installed locally", "Simulated models"
        )
    (out / name).write_text(js, encoding="utf8")
(out / "demo.js").write_bytes((root / "demo/demo.js").read_bytes())
css = (src / "styles.css").read_text(encoding="utf8")
css += """
.demoNote{padding:10px 0;margin:0;color:var(--wine);border-bottom:1px solid var(--line);font-size:15px}
#send:after{content:none}
select{appearance:none;padding-right:30px;background-image:linear-gradient(45deg,transparent 50%,#555 50%),linear-gradient(135deg,#555 50%,transparent 50%);background-position:calc(100% - 17px) 50%,calc(100% - 12px) 50%;background-size:5px 5px;background-repeat:no-repeat}
"""
(out / "styles.css").write_text(css, encoding="utf8")
