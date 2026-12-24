
from datetime import datetime
from pathlib import Path
import base64

import streamlit as st

from recall_service import (
    chat_with_recall,
    get_saved_memories,
    delete_saved_memory,
    delete_all_memories,
)

# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="Recall | AI Study Buddy",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)

BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / "Recall_logo.png"

st.session_state.setdefault("page", "Chat")
st.session_state.setdefault("messages", [])

# ==========================================
# LOGO
# ==========================================

logo_html = ""

if LOGO_PATH.exists():
    logo_base64 = base64.b64encode(
        LOGO_PATH.read_bytes()
    ).decode()

    logo_html = f"""
    <div class="recall-logo">
        <img src="data:image/png;base64,{logo_base64}">
    </div>
    """

# ==========================================
# CUSTOM CSS
# ==========================================

st.markdown("""
<style>

/* Main colours */
:root {
    --sage: #829B75;
    --dark-sage: #526B48;
    --light-sage: #EAF0E5;
    --cream: #FAFBF7;
    --white: #FFFFFF;
    --text: #29382A;
    --muted: #778174;
}

/* Overall background */
.stApp {
    background: #FAFBF7;
    color: var(--text);
}

/* Hide Streamlit branding */
[data-testid="stAppDeployButton"],
[data-testid="stMainMenu"],
footer {
    display: none;
}

/* Main content */
.block-container {
    max-width: 1100px;
    padding-top: 3rem;
    padding-bottom: 3rem;
}

/* Sidebar */
[data-testid="stSidebar"] {
    background: #EDF2E8;
    border-right: 1px solid #D8E1D2;
}

[data-testid="stSidebar"] > div:first-child {
    padding-top: 2rem;
}

/* Logo */
.recall-logo {
    display: flex;
    justify-content: center;
    align-items: center;
    margin: 10px auto 38px auto;
    padding: 10px;
}

.recall-logo img {
    width: 225px;
    height: auto;
    object-fit: contain;
    filter:
        drop-shadow(0 0 12px rgba(255,255,255,0.95))
        drop-shadow(0 5px 14px rgba(100,130,75,0.30));
    transition: transform 0.3s ease, filter 0.3s ease;
}

.recall-logo img:hover {
    transform: scale(1.05);
    filter:
        drop-shadow(0 0 17px rgba(255,255,255,1))
        drop-shadow(0 6px 18px rgba(100,130,75,0.38));
}

/* Sidebar buttons */
[data-testid="stSidebar"] .stButton button {
    width: 100%;
    min-height: 46px;
    border-radius: 13px;
    border: 1px solid #D6DFD0;
    background: #FFFFFF;
    color: #354633;
    font-weight: 500;
    transition: all 0.2s ease;
}

[data-testid="stSidebar"] .stButton button:hover {
    background: #E0EADB;
    border-color: #829B75;
    color: #354633;
}

/* General buttons */
.stButton button {
    border-radius: 13px;
    border: 1px solid #D7E0D1;
    background: #FFFFFF;
    color: #354633;
    min-height: 45px;
    transition: all 0.2s ease;
}

.stButton button:hover {
    background: #EAF0E5;
    border-color: #829B75;
    color: #354633;
}

/* Primary buttons */
.stButton button[kind="primary"] {
    background: #829B75;
    border: 1px solid #829B75;
    color: white;
}

.stButton button[kind="primary"]:hover {
    background: #526B48;
    border-color: #526B48;
    color: white;
}

/* Headings */
h1, h2, h3 {
    color: #354B35 !important;
    font-weight: 650 !important;
}

/* Welcome section */
.welcome {
    text-align: center;
    margin-top: 15vh;
    margin-bottom: 45px;
}

.welcome h1 {
    font-size: 38px;
    letter-spacing: -1px;
}

.welcome p {
    color: #788276;
    font-size: 16px;
}

/* Suggestion cards */
div[data-testid="column"] .stButton button {
    min-height: 55px;
    border-radius: 14px;
    background: #F0F4EC;
    border: 1px solid #DCE5D7;
    color: #42563E;
}

div[data-testid="column"] .stButton button:hover {
    background: #E1EBDD;
    transform: translateY(-2px);
}

/* Chat messages */
[data-testid="stChatMessage"] {
    background: transparent;
    border: none;
    padding: 12px 5px;
}

/* Chat input */
[data-testid="stChatInput"] {
    border: 1px solid #D5DFCE;
    border-radius: 17px;
    background: white;
}

[data-testid="stChatInput"] textarea {
    color: #354633;
}

/* Cards and containers */
[data-testid="stVerticalBlockBorderWrapper"] {
    background: #FFFFFF;
    border: 1px solid #DFE7D9;
    border-radius: 16px;
    padding: 10px;
}

/* Metrics */
[data-testid="stMetric"] {
    background: #EFF4EB;
    border: 1px solid #DCE5D7;
    border-radius: 16px;
    padding: 18px;
}

[data-testid="stMetricValue"] {
    color: #526B48;
}

/* Expanders */
[data-testid="stExpander"] {
    background: #FFFFFF;
    border: 1px solid #DCE5D7;
    border-radius: 13px;
}

/* Dividers */
hr {
    border-color: #D7E0D1;
}

/* Captions */
.stCaption {
    color: #788276;
}

/* Text */
p, label {
    color: #465344;
}

/* Success and info messages */
[data-testid="stAlert"] {
    border-radius: 13px;
}

/* Smooth transitions */
* {
    transition: background-color 0.2s ease;
}

</style>
""", unsafe_allow_html=True)


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def go_to(page):
    st.session_state.page = page


def new_chat():
    st.session_state.messages = []
    st.session_state.page = "Chat"


def load_memories():
    try:
        return get_saved_memories()
    except Exception as e:
        st.error(f"Could not load your memories: {e}")
        return None


def short_date(value):
    return datetime.fromisoformat(value).astimezone().strftime(
        "%d %b %Y"
    )


# ==========================================
# SIDEBAR
# ==========================================

with st.sidebar:

    # Recall logo without Streamlit image toolbar
    st.markdown(logo_html, unsafe_allow_html=True)

    st.button(
        "✏️  New chat",
        on_click=new_chat,
        use_container_width=True,
    )

    st.markdown("<br>", unsafe_allow_html=True)
    st.divider()
    st.markdown("<br>", unsafe_allow_html=True)

    for name, icon in [
        ("Chat", "💬"),
        ("My Memory", "🧠"),
        ("Progress", "📊"),
    ]:

        st.button(
            f"{icon}  {name}",
            key=f"nav_{name}",
            type=(
                "primary"
                if st.session_state.page == name
                else "secondary"
            ),
            on_click=go_to,
            args=(name,),
            use_container_width=True,
        )

    st.markdown("<br><br>", unsafe_allow_html=True)

    st.caption("🌿 Recall | Your AI Study Companion")


# ==========================================
# CHAT PAGE
# ==========================================

if st.session_state.page == "Chat":

    suggestion = None
    welcome = st.empty()

    if not st.session_state.messages:

        with welcome.container():

            st.markdown(
                """
                <div class="welcome">
                    <h1>What are you studying today?</h1>
                    <p>
                    I remember what you find easy and hard,
                    so we can pick up where you left off.
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )

            st.markdown("### Get started with Recall")

            ideas = {
                "📖  Explain a topic":
                    "Explain recursion in simple words.",

                "🎯  Practise weak areas":
                    "Give me practice questions on my weak areas.",

                "✨  Revise past topics":
                    "Help me revise my previous topics.",
            }

            columns = st.columns(3)

            for column, (label, text) in zip(
                columns, ideas.items()
            ):
                with column:
                    if st.button(
                        label,
                        use_container_width=True,
                    ):
                        suggestion = text

    # Display conversation history
    for message in st.session_state.messages:

        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    # User input
    prompt = (
        st.chat_input("Ask your study buddy anything...")
        or ""
    ).strip() or suggestion

    if prompt:

        welcome.empty()

        history = list(st.session_state.messages)

        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):

            with st.spinner("Recall is thinking... 🌿"):

                try:
                    answer = chat_with_recall(
                        prompt,
                        history=history,
                    )

                except Exception as e:
                    answer = f"Something went wrong: {e}"

                st.markdown(answer)

        st.session_state.messages += [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": answer},
        ]

        st.rerun()


# ==========================================
# MY MEMORY PAGE
# ==========================================

elif st.session_state.page == "My Memory":

    st.title("🧠 My Memory")

    st.caption(
        "Everything Recall remembers about your learning journey."
    )

    st.divider()

    memories = load_memories()

    if memories == []:

        st.info(
            "🌱 No memories yet. Chat with Recall and your "
            "learning information will appear here."
        )

    elif memories:

        st.subheader("Your saved memories")

        for memory in sorted(
            memories,
            key=lambda m: m["last_updated"],
            reverse=True,
        ):

            with st.container(border=True):

                text, action = st.columns([5, 1])

                with text:

                    st.markdown(
                        f"**{memory['fact']}**"
                    )

                    st.caption(
                        f"📚 {memory['topic']} · Updated "
                        f"{short_date(memory['last_updated'])}"
                    )

                with action:

                    if st.button(
                        "Delete",
                        key=f"delete_{memory['id']}",
                        use_container_width=True,
                    ):

                        delete_saved_memory(memory["id"])
                        st.rerun()

        st.divider()

        st.subheader("Manage memories")

        if st.checkbox(
            "I want to erase all my memories",
            key="confirm_erase",
        ):

            if st.button(
                "🗑️ Delete all memories",
                type="primary",
            ):

                delete_all_memories()
                st.session_state.messages = []
                st.rerun()


# ==========================================
# PROGRESS PAGE
# ==========================================

elif st.session_state.page == "Progress":

    st.title("📊 Learning Progress")

    st.caption(
        "Follow your progress and see how your knowledge grows."
    )

    st.divider()

    memories = load_memories()

    if memories == []:

        st.info(
            "🌱 Share what you're learning in the chat, "
            "and your topics will show up here."
        )

    elif memories:

        topics = {}

        for memory in memories:

            name = str(memory["topic"]).strip().title()

            topics.setdefault(name, []).append(memory)

        updated = sum(
            m["last_updated"] != m["created_at"]
            for m in memories
        )

        days = {
            short_date(m[key])
            for m in memories
            for key in ("created_at", "last_updated")
        }

        # Progress metrics
        st.subheader("Your learning overview")

        c1, c2, c3 = st.columns(3)

        c1.metric(
            "📚 Topics studied",
            len(topics),
        )

        c2.metric(
            "⭐ Memories improved",
            updated,
        )

        c3.metric(
            "📅 Active days",
            len(days),
        )

        st.divider()

        st.subheader("Your learning journey")

        ranked = sorted(
            topics.items(),
            key=lambda item: (-len(item[1]), item[0]),
        )

        for name, items in ranked:

            with st.expander(
                f"📖 {name} ({len(items)} memories)"
            ):

                for memory in items:

                    st.write(memory["fact"])

                    st.caption(
                        f"Updated {short_date(memory['last_updated'])}"
                    )

# ==========================================
# END
# ==========================================
