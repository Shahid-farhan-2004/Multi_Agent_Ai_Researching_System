import contextlib
import html
import io
import re
import sys

import streamlit as st

st.set_page_config(page_title="Research Desk", page_icon="📚", layout="centered")

# Import your pipeline. Fail with a readable message instead of a traceback.
try:
    from pipeline import run_research_pipeline
except Exception as e:
    msg = str(e)
    if "docstring" in msg.lower():
        st.error(
            "A tool in tools.py has no docstring. Add a one-line docstring under "
            "`def web_search(...)` and `def scrape_url(...)`, then reload."
        )
    else:
        st.error(f"Could not load pipeline.py: {msg[:300]}")
    st.stop()

# ---------------------------------------------------------------- styling
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Instrument+Serif&family=IBM+Plex+Sans:wght@400;500;600&display=swap');

:root {
  --bg: #EEF2F4;
  --surface: #FFFFFF;
  --ink: #16212B;
  --muted: #5B6B78;
  --line: #D5DEE4;
  --teal: #0B6E75;
  --teal-soft: #DCEEF0;
  --error: #B3261E;
}

.stApp { background: var(--bg); }
html, body, [class*="css"], .stMarkdown, p, li, label {
  font-family: 'IBM Plex Sans', system-ui, sans-serif;
  color: var(--ink);
}
#MainMenu, footer, header[data-testid="stHeader"] { visibility: hidden; height: 0; }
.block-container { max-width: 820px; padding-top: 2.2rem; padding-bottom: 4rem; }

.masthead h1 {
  font-family: 'Instrument Serif', Georgia, serif;
  font-weight: 400;
  font-size: 3.1rem;
  line-height: 1.05;
  margin: 0 0 .5rem 0;
  letter-spacing: -0.01em;
}
.masthead p { color: var(--muted); font-size: 1.05rem; max-width: 52ch; margin: 0 0 1.6rem 0; }

.stTextInput input {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: .85rem 1rem;
  font-size: 1.05rem;
  color: var(--ink);
}
.stTextInput input:focus { border-color: var(--teal); box-shadow: 0 0 0 3px var(--teal-soft); }
.stButton > button {
  border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink);
  font-weight: 500;
}
.stButton > button:hover { border-color: var(--teal); color: var(--teal); }
.stButton > button[kind="primary"] { background: var(--teal); border-color: var(--teal); color: #fff; }
.stButton > button[kind="primary"]:hover { background: #095b61; color: #fff; }
.stButton > button:focus-visible { outline: 3px solid var(--teal-soft); outline-offset: 2px; }

.pipeline { display: grid; grid-template-columns: repeat(4, 1fr); gap: 0; margin: 1.6rem 0 1.8rem 0; }
.stage { position: relative; padding: .9rem .9rem .9rem 0; }
.stage::before {
  content: ""; position: absolute; top: 1.35rem; left: 1.5rem; right: -.2rem; height: 2px; background: var(--line);
}
.stage:last-child::before { display: none; }
.stage.done::before { background: var(--teal); }
.dot {
  position: relative; z-index: 1;
  width: 1.1rem; height: 1.1rem; border-radius: 50%;
  background: var(--bg); border: 2px solid var(--line);
  margin-bottom: .7rem; display: block;
}
.stage.running .dot { border-color: var(--teal); background: var(--teal-soft); animation: pulse 1.4s ease-in-out infinite; }
.stage.done .dot { border-color: var(--teal); background: var(--teal); }
.stage.error .dot { border-color: var(--error); background: var(--error); }
.stage .name { font-weight: 600; font-size: .98rem; }
.stage .desc { color: var(--muted); font-size: .86rem; line-height: 1.35; padding-right: .6rem; }
.stage.waiting .name { color: var(--muted); }
@keyframes pulse { 0%,100% { box-shadow: 0 0 0 0 rgba(11,110,117,.35); } 50% { box-shadow: 0 0 0 6px rgba(11,110,117,0); } }
@media (prefers-reduced-motion: reduce) { .stage.running .dot { animation: none; } }
@media (max-width: 640px) {
  .pipeline { grid-template-columns: 1fr 1fr; row-gap: .4rem; }
  .stage::before { display: none; }
}

.stTabs [data-baseweb="tab-list"] { gap: 1.4rem; border-bottom: 1px solid var(--line); }
.stTabs [data-baseweb="tab"] { padding: .6rem 0; font-weight: 500; color: var(--muted); }
.stTabs [aria-selected="true"] { color: var(--ink); }
.paper {
  background: var(--surface); border: 1px solid var(--line); border-radius: 10px;
  padding: 1.6rem 1.8rem; margin-top: 1rem;
}
.score { font-family: 'Instrument Serif', Georgia, serif; font-size: 3.4rem; line-height: 1; }
.score small { font-size: 1.3rem; color: var(--muted); }
.srclist a { color: var(--teal); word-break: break-all; }
</style>
""",
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------- helpers
STAGES = [
    ("Search", "Finds sources on the web"),
    ("Read", "Opens the best page"),
    ("Write", "Drafts the report"),
    ("Review", "Scores the draft"),
]


def stepper_html(states):
    cells = []
    for (name, desc), s in zip(STAGES, states):
        cells.append(
            f'<div class="stage {s}"><span class="dot"></span>'
            f'<div class="name">{name}</div><div class="desc">{desc}</div></div>'
        )
    return f'<div class="pipeline">{"".join(cells)}</div>'


def as_text(value):
    """Gemini can return a list of content blocks instead of a string."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for block in value:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "".join(parts)
    return str(value)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "report"


def set_topic(value):
    st.session_state.topic = value


class ProgressWriter(io.TextIOBase):
    """Watches what pipeline.py prints and moves the tracker forward.

    pipeline.py prints a heading at the start of each step, so the app can
    follow along without any change to that file. Output is still passed
    through to the terminal.
    """

    def __init__(self, on_stage):
        self.on_stage = on_stage
        self.terminal = sys.stdout

    def write(self, s):
        self.terminal.write(s)
        t = s.strip().lower()
        if 0 < len(t) < 80:
            if t.startswith("step 1"):
                self.on_stage(1)
            elif t.startswith("step 2"):
                self.on_stage(2)
            elif t.startswith("step-3") or t.startswith("step 3"):
                self.on_stage(3)
            elif t == "final report":
                self.on_stage(4)
        return len(s)

    def flush(self):
        self.terminal.flush()


# ---------------------------------------------------------------- state
if "states" not in st.session_state:
    st.session_state.states = ["waiting"] * 4
if "result" not in st.session_state:
    st.session_state.result = None
if "topic" not in st.session_state:
    st.session_state.topic = ""

# ---------------------------------------------------------------- header
st.markdown(
    """
<div class="masthead">
  <h1>Research Desk</h1>
  <p>Give it a topic. Four agents search the web, read the best source, write a report and grade it.</p>
</div>
""",
    unsafe_allow_html=True,
)

st.text_input(
    "Research topic",
    key="topic",
    placeholder="e.g. How do free LLM API tiers compare in 2026?",
    label_visibility="collapsed",
)

c1, c2, c3, c4 = st.columns([1.1, 1.3, 1.3, 1.3])
with c1:
    run = st.button("Run research", type="primary", use_container_width=True)
for col, ex in zip((c2, c3, c4), ["Tavily API pricing", "RAG vs fine-tuning", "How transformers work"]):
    with col:
        st.button(ex, on_click=set_topic, args=(ex,), use_container_width=True)

stepper_slot = st.empty()
stepper_slot.markdown(stepper_html(st.session_state.states), unsafe_allow_html=True)

# ---------------------------------------------------------------- run
if run:
    topic = st.session_state.topic.strip()
    if not topic:
        st.warning("Enter a topic first.")
    else:
        st.session_state.result = None
        st.session_state.states = ["waiting"] * 4
        reached = {"n": 0}

        def on_stage(n):
            if n <= reached["n"]:
                return
            reached["n"] = n
            st.session_state.states = ["done" if i + 1 < n else "running" if i + 1 == n else "waiting" for i in range(4)]
            stepper_slot.markdown(stepper_html(st.session_state.states), unsafe_allow_html=True)

        stepper_slot.markdown(stepper_html(st.session_state.states), unsafe_allow_html=True)
        try:
            with contextlib.redirect_stdout(ProgressWriter(on_stage)):
                out = run_research_pipeline(topic)
            st.session_state.states = ["done"] * 4
            stepper_slot.markdown(stepper_html(st.session_state.states), unsafe_allow_html=True)
            st.session_state.result = {
                "topic": topic,
                "search_results": as_text(out.get("search_results", "")),
                "reader_result": as_text(out.get("reader_result", "")),
                "report": as_text(out.get("report", "")),
                "feedback": as_text(out.get("feedback", "")),
            }
        except Exception as e:
            states = st.session_state.states
            if "running" in states:
                states[states.index("running")] = "error"
            stepper_slot.markdown(stepper_html(states), unsafe_allow_html=True)
            msg = str(e)
            if "429" in msg or "quota" in msg.lower() or "rate" in msg.lower():
                st.error("The Gemini free tier hit its rate limit. Wait a minute and run it again.")
            else:
                st.error(f"The pipeline stopped at the stage marked in red. Details: {msg[:300]}")

# ---------------------------------------------------------------- results
res = st.session_state.result
if res:
    tab_report, tab_review, tab_sources = st.tabs(["Report", "Review", "Sources"])

    with tab_report:
        with st.container(border=True):
            st.markdown(res["report"])
        st.download_button(
            "Download report (.md)",
            data=res["report"],
            file_name=f"{slug(res['topic'])}.md",
            mime="text/markdown",
        )

    with tab_review:
        m = re.search(r"Score:\s*(\d+(?:\.\d+)?)\s*/\s*10", res["feedback"])
        if m:
            st.markdown(
                f'<div class="paper"><div class="score">{html.escape(m.group(1))}<small> / 10</small></div></div>',
                unsafe_allow_html=True,
            )
        with st.container(border=True):
            st.markdown(res["feedback"])

    with tab_sources:
        urls = list(dict.fromkeys(re.findall(r"https?://[^\s)\]>\"']+", res["search_results"])))
        if urls:
            items = "".join(
                f'<li><a href="{html.escape(u)}" target="_blank" rel="noopener">{html.escape(u)}</a></li>'
                for u in urls
            )
            st.markdown(f'<div class="paper srclist"><ul>{items}</ul></div>', unsafe_allow_html=True)
        else:
            st.info("No URLs were found in the search results.")
        with st.expander("Search agent output"):
            st.markdown(res["search_results"])
        with st.expander("Reader agent output"):
            st.markdown(res["reader_result"])