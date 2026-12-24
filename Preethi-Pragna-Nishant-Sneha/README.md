# Haqdar
Run in this order, from this folder:

    pip install -r requirements.txt
    python ingest.py
    python tune.py
    python -m pytest -q
    python evaluate.py
    streamlit run app.py

`evaluate.py` and `app.py` need a Gemini API key in the GEMINI_API_KEY environment variable.
Without it, `evaluate.py` still scores retrieval. If the Gemini limit is reached, run it again later to continue.
Scheme text: Hugging Face dataset smartduketech/indian-government-schemes-2025 (CC-BY-4.0), taken from myscheme.gov.in.
