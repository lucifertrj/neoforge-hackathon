"""Streamlit interface."""
import json
from pathlib import Path
import streamlit as st
from answer import ask
from search import get_index
from verify import check

st.set_page_config(page_title="Haqdar")
st.title("Haqdar")
st.write("Find government welfare schemes you may be eligible for.")
q = st.text_area("Describe your situation: age, state, occupation, income")
if st.button("Find schemes") and q.strip():
    t = json.loads(Path("results/tuning.json").read_text()); p = t["methods"][t["best_method"]]["params"]
    with st.spinner("Searching..."):
        chunks = get_index(p["size"]).search(q, p["k"], p["w"])
        reply, _, _ = ask(q, chunks); kept, dropped = check(reply, chunks)
    if not kept: st.warning("No supported answer was found in the collected schemes.")
    groups = {}
    for c in kept: groups.setdefault(chunks[int(c["source"]) - 1]["name"], []).append(c)
    for name, cl in groups.items():
        st.subheader(name)
        for c in cl: st.markdown("- " + c["text"])
        st.markdown(f"Source: {chunks[int(cl[0]['source']) - 1]['link']}")
    if dropped: st.caption(f"{dropped} claim(s) without proof were withheld.")
    st.info("This is guidance only. The concerned government department decides eligibility.")
