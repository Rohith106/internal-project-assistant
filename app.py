"""
DataForge Knowledge Assistant — Streamlit App
Multi-chat with persistent history, follow-up support, clear & delete.
"""

import os
import json
import time
import streamlit as st
from config import BASE_DIR

# ─────────────────── Chat Storage ───────────────────

CHAT_DIR = os.path.join(BASE_DIR, "chat_history")
os.makedirs(CHAT_DIR, exist_ok=True)


def _chat_path(chat_id: str) -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in chat_id)
    return os.path.join(CHAT_DIR, f"{safe}.json")


def load_chat_index() -> dict:
    """Return {chat_id: {"title": str, "created": float}} from disk."""
    index: dict = {}
    for fname in os.listdir(CHAT_DIR):
        if fname.endswith(".json"):
            path = os.path.join(CHAT_DIR, fname)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                cid = data.get("id", fname[:-5])
                index[cid] = {
                    "title": data.get("title", "Untitled Chat"),
                    "created": data.get("created", 0),
                }
            except Exception:
                pass
    # Sort newest first
    return dict(sorted(index.items(), key=lambda x: x[1]["created"], reverse=True))


def load_chat(chat_id: str) -> dict:
    path = _chat_path(chat_id)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"id": chat_id, "title": "New Chat", "created": time.time(), "messages": []}


def save_chat(chat_data: dict) -> None:
    path = _chat_path(chat_data["id"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(chat_data, f, indent=2)


def delete_chat_file(chat_id: str) -> None:
    path = _chat_path(chat_id)
    if os.path.exists(path):
        os.remove(path)


def create_new_chat() -> dict:
    chat_id = f"chat_{int(time.time() * 1000)}"
    data = {"id": chat_id, "title": "New Chat", "created": time.time(), "messages": []}
    save_chat(data)
    return data


def auto_title(messages: list[dict]) -> str:
    """Generate a title from the first user message."""
    for m in messages:
        if m["role"] == "user":
            text = m["content"]
            return text[:50] + ("…" if len(text) > 50 else "")
    return "New Chat"


# ─────────────────── Page Config ───────────────────
st.set_page_config(
    page_title="DataForge Knowledge Assistant",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─────────────────── Custom CSS ───────────────────
st.markdown(
    """
    <style>
    .stApp { max-width: 1200px; margin: 0 auto; }
    .source-box {
        background-color: #f0f2f6; border-left: 4px solid #4CAF50;
        padding: 10px 15px; margin: 5px 0; border-radius: 0 8px 8px 0; font-size: 0.9em;
    }
    .web-box {
        background-color: #fff3e0; border-left: 4px solid #FF9800;
        padding: 10px 15px; margin: 5px 0; border-radius: 0 8px 8px 0; font-size: 0.9em;
    }
    .chat-item {
        padding: 6px 10px; border-radius: 6px; margin: 2px 0;
        cursor: pointer; font-size: 0.9em;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ─────────────────── Session init ───────────────────

if "active_chat_id" not in st.session_state:
    idx = load_chat_index()
    if idx:
        st.session_state.active_chat_id = next(iter(idx))
    else:
        new = create_new_chat()
        st.session_state.active_chat_id = new["id"]

# ─────────────────── Sidebar ───────────────────
with st.sidebar:
    st.markdown("## ⚙️ Configuration")

    enable_web_search = st.toggle(
        "🌐 Enable Web Search", value=True,
        help="Search the web for tool/technology documentation and links.",
    )

    st.divider()

    # ── New Chat button ──
    if st.button("➕ New Chat", use_container_width=True):
        new = create_new_chat()
        st.session_state.active_chat_id = new["id"]
        st.rerun()

    st.markdown("### 💬 Chat History")

    chat_index = load_chat_index()

    if not chat_index:
        st.caption("No chats yet.")
    else:
        for cid, info in chat_index.items():
            is_active = cid == st.session_state.active_chat_id
            cols = st.columns([5, 1, 1])
            with cols[0]:
                label = f"{'▶ ' if is_active else ''}{info['title']}"
                if st.button(
                    label, key=f"sel_{cid}", use_container_width=True,
                    type="primary" if is_active else "secondary",
                ):
                    st.session_state.active_chat_id = cid
                    st.rerun()
            with cols[1]:
                if st.button("🗑", key=f"del_{cid}", help="Delete chat"):
                    delete_chat_file(cid)
                    if st.session_state.active_chat_id == cid:
                        remaining = {k: v for k, v in chat_index.items() if k != cid}
                        if remaining:
                            st.session_state.active_chat_id = next(iter(remaining))
                        else:
                            new = create_new_chat()
                            st.session_state.active_chat_id = new["id"]
                    st.rerun()
            with cols[2]:
                if st.button("🧹", key=f"clr_{cid}", help="Clear chat"):
                    data = load_chat(cid)
                    data["messages"] = []
                    data["title"] = "New Chat"
                    save_chat(data)
                    st.rerun()

    st.divider()

    st.markdown("### 💡 Try Asking")
    st.markdown(
        "- *How does authentication work?*\n"
        "- *What database is used for caching?*\n"
        "- *Explain the trade event pipeline*\n"
        "- *What is Apache Kafka? Give me the link*\n"
        "- *What are the API rate limits?*\n"
        "- *Tell me more about that* (follow-up!)"
    )

# ─────────────────── Main Area ───────────────────

st.markdown("# 🔍 DataForge Knowledge Assistant")
st.markdown(
    "*Ask anything about the DataForge Data Engineering Platform "
    "— or ask about any tool and get documentation links!*"
)

# ── Initialise RAG engine ──
if "rag_engine" not in st.session_state:
    with st.spinner("🔄 Loading knowledge base & models …"):
        try:
            from rag_engine import RAGEngine

            st.session_state.rag_engine = RAGEngine()
            st.success("✅ Knowledge base loaded!", icon="✅")
        except Exception as exc:
            st.error(f"Failed to initialise engine: {exc}")
            st.stop()

# ── Load active chat ──
chat_data = load_chat(st.session_state.active_chat_id)
messages = chat_data["messages"]

# ── Render chat messages ──
for msg in messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"], unsafe_allow_html=True)
        if msg["role"] == "assistant" and msg.get("rag_sources"):
            with st.expander("📄 Document Sources", expanded=False):
                for s in msg["rag_sources"]:
                    st.markdown(
                        f'<div class="source-box">'
                        f"<strong>{s['source']}</strong> "
                        f"&nbsp;•&nbsp; relevance: {s['score']:.2f}<br>"
                        f"<small>{s['text'][:200]}…</small></div>",
                        unsafe_allow_html=True,
                    )
        if msg["role"] == "assistant" and msg.get("web_sources"):
            with st.expander("🌐 Web Sources", expanded=False):
                for s in msg["web_sources"]:
                    st.markdown(
                        f'<div class="web-box">'
                        f'<a href="{s["url"]}" target="_blank">'
                        f"{s['title']}</a><br>"
                        f"<small>{s['snippet'][:200]}</small></div>",
                        unsafe_allow_html=True,
                    )

# ── Chat input ──
if prompt := st.chat_input("Ask about DataForge or any tech tool …"):
    # Add user message
    messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # Build history for follow-up context (only role + content)
    history_for_llm = [
        {"role": m["role"], "content": m["content"]} for m in messages[:-1]
    ]

    # Generate response
    with st.chat_message("assistant"):
        with st.spinner("🧠 Thinking …"):
            result = st.session_state.rag_engine.generate_answer(
                prompt,
                enable_web_search=enable_web_search,
                chat_history=history_for_llm,
            )

        st.markdown(result["answer"])

        if result["rag_sources"]:
            with st.expander("📄 Document Sources", expanded=False):
                for s in result["rag_sources"]:
                    st.markdown(
                        f'<div class="source-box">'
                        f"<strong>{s['source']}</strong> "
                        f"&nbsp;•&nbsp; relevance: {s['score']:.2f}<br>"
                        f"<small>{s['text'][:200]}…</small></div>",
                        unsafe_allow_html=True,
                    )

        if result["web_sources"]:
            with st.expander("🌐 Web Sources", expanded=True):
                for s in result["web_sources"]:
                    st.markdown(
                        f'<div class="web-box">'
                        f'<a href="{s["url"]}" target="_blank">'
                        f"{s['title']}</a><br>"
                        f"<small>{s['snippet'][:200]}</small></div>",
                        unsafe_allow_html=True,
                    )

    # Save assistant message
    messages.append({
        "role": "assistant",
        "content": result["answer"],
        "rag_sources": result["rag_sources"],
        "web_sources": result["web_sources"],
    })

    # Auto-title from first user message
    if chat_data["title"] == "New Chat":
        chat_data["title"] = auto_title(messages)

    # Persist to disk
    chat_data["messages"] = messages
    save_chat(chat_data)
    st.rerun()
