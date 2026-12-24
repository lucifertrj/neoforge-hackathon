# Haqdar
An assistant that helps people find government welfare schemes, with a source link for every answer.

## Team
- Preethi S V
- Pragna B M
- Nishant Jadhav
- Sneha Suresh

## How to run

    pip install -r requirements.txt
    python ingest.py
    python tune.py
    python -m pytest -q
    python evaluate.py
    streamlit run app.py

`evaluate.py` and `app.py` need a Gemini API key in the GEMINI_API_KEY environment variable.
Without it, `evaluate.py` still scores the search.

## Results
On 15 test questions, Recall@k rose from 11/15 (73%) to 14/15 (93%) after tuning with Bayesian optimisation.

## Data
Scheme text: Hugging Face dataset smartduketech/indian-government-schemes-2025 (CC-BY-4.0), taken from myscheme.gov.in.
