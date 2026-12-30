# Run on Windows (free, no API key)

Install Python 3.10+ (tick "Add to PATH"), Git and Ollama (https://ollama.com).
Open Command Prompt inside the handbook-rag folder.

## 1. Set up
    ollama pull llama3.2
    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt

## 2. Test with sample data
    pytest
    python -m handbook_rag.ingest sample_handbook
    python -m handbook_rag.rag "Who approves expense claims?"

## 3. GitLab handbook
    git clone --depth 1 https://gitlab.com/gitlab-com/content-sites/handbook.git data/handbook
    python -m handbook_rag.ingest data/handbook/content --folders handbook/finance
    python -m handbook_rag.evaluate

Evaluation makes many model calls and can be slow. Add the scores to README.md.

## 4. Upload to GitHub
Create an empty repository named handbook-rag, then:

    git init
    git add .
    git commit -m "Handbook RAG assistant with citations"
    git branch -M main
    git remote add origin https://github.com/YOUR_USERNAME/handbook-rag.git
    git push -u origin main
