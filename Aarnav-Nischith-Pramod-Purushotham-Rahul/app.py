"""Demo page: ask one question and compare the systems side by side.

    streamlit run app.py
"""
import streamlit as st

from cite_scout.config import Settings
from cite_scout.context import Context
from cite_scout.systems import LABELS, SYSTEMS

st.set_page_config(page_title="CiteScout", layout="wide")
st.title("CiteScout")
st.caption("Ask about papers on RAG and LLM agents. See which route each system takes and what it costs.")


@st.cache_resource(show_spinner="Opening the library")
def context() -> Context:
    return Context.open(Settings())


try:
    ctx = context()
except (RuntimeError, FileNotFoundError) as e:
    st.error(str(e))
    st.stop()

question = st.text_input("Question", "How do Self-RAG and CRAG differ in how they judge retrieved passages?")
chosen = st.multiselect("Systems", list(LABELS), default=["baseline", "d"], format_func=LABELS.get)

if st.button("Ask", type="primary") and question and chosen:
    for column, name in zip(st.columns(len(chosen)), chosen):
        with column:
            st.subheader(LABELS[name])
            ctx.start()
            try:
                with st.spinner("Working"):
                    result = SYSTEMS[name](question, ctx)
            except Exception as e:  # show it and let the other systems run
                st.error(f"{type(e).__name__}: {e}")
                continue
            trace = ctx.trace
            st.markdown(result.text)
            st.caption(f"Route: {result.route} · {trace.prompt_tokens + trace.completion_tokens} tokens "
                       f"· {trace.seconds:.1f} s")
            for e in result.cited:
                with st.expander(f"[{e.n}] {e.title}, {e.section}"):
                    st.text(e.text)
                    st.markdown(f"https://arxiv.org/abs/{e.paper_id}")
            with st.expander("Trace"):
                st.json(trace.steps)
