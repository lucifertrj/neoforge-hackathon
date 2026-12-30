# 🧠 Recall — AI Study Buddy

**An AI-powered study companion that remembers how you learn.**

Recall is an intelligent AI study buddy designed to make learning more personalized and continuous. Unlike traditional AI chatbots, Recall maintains a persistent memory of a student's learning preferences, strengths, difficulties, and progress across study sessions.

It uses this information to provide more relevant explanations and adapt its responses to each student's learning journey.

---

## ✨ Key Features

- **💬 AI-Powered Study Chat:** Ask academic questions and receive clear, step-by-step explanations.
- **🧠 Persistent AI Memory:** Remembers useful learning information across conversations and sessions.
- **🔍 Semantic Memory Retrieval:** Retrieves relevant memories based on the meaning of a student's query.
- **🔄 Intelligent Memory Management:** Identifies whether new information should be added, updated, or ignored.
- **📚 Personalized Learning:** Adapts explanations based on previously identified learning needs.
- **📈 Learning Progress:** Provides a dashboard for viewing learning activity and progress.
- **🗂️ Memory Management:** View and manage saved learning memories.
- **🎨 Responsive Interface:** A simple, modern interface with a sage-green visual theme.

## 🛠️ Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application development |
| Streamlit | Interactive web interface |
| Google Gemini | AI-powered responses and memory processing |
| Qdrant | Persistent vector database |
| Sentence Transformers | Embedding-related functionality |
| NumPy & Pandas | Data processing |
| Python-dotenv | Environment configuration |

## 🏗️ System Architecture

Recall uses a memory-enabled AI architecture to personalize conversations.

```text
             STUDENT
                |
                v
        STREAMLIT INTERFACE
                |
                v
          RECALL SERVICE
                |
        +-------+--------+
        |                |
        v                v
  MEMORY ENGINE      AI CHAT
        |                |
        v                |
  EXTRACT MEMORIES       |
        |                |
        v                |
  CLASSIFY MEMORY        |
  ADD / UPDATE / IGNORE  |
        |                |
        v                |
   QDRANT DATABASE       |
        |                |
        v                |
  SEMANTIC RETRIEVAL      |
        |                |
        +-------+--------+
                |
                v
       RELEVANT CONTEXT
                |
                v
          GEMINI AI
                |
                v
       PERSONALIZED ANSWER
                |
                v
             STUDENT
```

## 🧠 How Recall Works

1. **Conversation:** A student interacts with Recall through the chat interface.
2. **Memory Extraction:** The memory engine identifies useful learning information from the conversation.
3. **Memory Classification:** Each extracted memory is classified as ADD, UPDATE, or IGNORE.
4. **Persistent Storage:** Relevant memories are stored in Qdrant.
5. **Semantic Retrieval:** When the student asks a new question, Recall retrieves relevant previously stored memories.
6. **Personalized Response:** Gemini uses the retrieved context to generate an answer adapted to the student's learning needs.

## 📁 Project Structure

```text
Recall/
│
├── app.py                    # Main Streamlit application
├── recall_service.py         # AI chat and memory integration
├── memory_engine.py          # Memory extraction and classification
├── memory_store.py           # Persistent memory storage
├── config.py                 # Application configuration
├── evaluation.py             # Evaluation module
├── requirements.txt          # Project dependencies
│
├── data/
│   └── qdrant_db/             # Local Qdrant database
│
├── .streamlit/
│   └── config.toml            # Streamlit configuration
│
├── recall_logo.png           # Application logo
├── README.md
└── .env                      # Environment variables (not committed)
```

## 🚀 Getting Started

### Prerequisites

- Python 3.11
- Git
- Google Gemini API key

### 1. Clone the Repository

```bash
git clone https://github.com/dirtyprogrammer/Recall.git
cd Recall
```

### 2. Create a Virtual Environment

**Windows:**

```powershell
python -m venv .venv
.venv\Scripts\activate
```

### 3. Install Dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a `.env` file in the project root and add your Gemini API key using the environment variable name expected by `config.py` and the AI modules.

Do not commit your actual API key to GitHub.

### 5. Run the Application

```bash
python -m streamlit run app.py
```

Open the local URL displayed in your terminal, usually:

```text
http://localhost:8501
```

## 🧪 Testing

Run the project tests using:

```bash
python -m pytest
```

To test the memory service separately:

```bash
python -m pytest test_recall_service.py
```

## 🔐 Data and Privacy

- API keys should be stored locally in environment variables.
- The Qdrant database is maintained locally in the `data/` directory.
- Local memory data is not automatically synchronized between different computers.
- Do not upload personal API keys or private student information to public repositories.

## 👥 Team

**Developed collaboratively by a team of four.**


1.Bibhashree Rajbhandari: https://github.com/bibhashreerajbhandari


2.Bidisha Rajbanshi: https://github.com/BidishaRajbanshi


3.Santosh Kumar Gupta Rauniyar: https://github.com/santoshkumar-ad24


4.Saurav Sah

The project brings together application development, AI memory architecture, persistent storage, and evaluation.

## 🔗 Repository

[GitHub — dirtyprogrammer/Recall](https://github.com/dirtyprogrammer/Recall)

---

**Recall — Learn once. Remember better. Keep growing.**
