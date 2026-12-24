import streamlit as st

from furniture_search.engine import Engine

st.set_page_config(page_title="Furniture search", page_icon="🛋️")


@st.cache_resource
def get_engine():
    return Engine()


engine = get_engine()
st.title("🛋️ Furniture search")
query = st.text_input("What are you looking for?", "small couch for a reading corner")
classes = sorted(engine.products["product_class"].unique())
product_class = st.sidebar.selectbox("Product class", ["Any"] + classes)
min_rating = st.sidebar.slider("Minimum rating", 0.0, 5.0, 0.0, 0.5)
methods = {"Hybrid + rerank": engine.rerank, "Hybrid": engine.hybrid,
           "Dense": engine.dense, "Keyword (BM25)": engine.keyword}
method = st.sidebar.radio("Method", list(methods))
compare = st.sidebar.checkbox("Compare with keyword search", value=True)


def show(column, title, search):
    column.subheader(title)
    found = search(query, 10, product_class=None if product_class == "Any" else product_class,
                   min_rating=min_rating)
    if not found:
        column.write("No products found.")
    for i in found:
        p = engine.products.iloc[i]
        column.markdown(f"**{p.product_name}**")
        column.caption(f"{p.product_class} · rating {p.average_rating}")


if query:
    if compare and method != "Keyword (BM25)":
        left, right = st.columns(2)
        show(left, "Keyword (BM25)", engine.keyword)
        show(right, method, methods[method])
    else:
        show(st, method, methods[method])
