import os

from dotenv import load_dotenv

load_dotenv()

LLM_MODEL = os.getenv("LLM_MODEL", "llama3.2")
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
CHUNK_CHARS = int(os.getenv("CHUNK_CHARS", "1500"))
INDEX_PATH = "index"
COLLECTION = "handbook"
TOP_K = 5
