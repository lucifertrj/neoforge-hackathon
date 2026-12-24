
import os
import json

from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()

MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


def get_ai_client():
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError("GEMINI_API_KEY is missing from .env")

    return genai.Client(api_key=api_key)


def extract_memories(conversation):
    """
    Extract useful, long-term learning facts
    from a student's conversation.
    """

    if not conversation or not conversation.strip():
        return []

    client = get_ai_client()

    prompt = f"""
You are the memory extraction engine of Recall,
an AI study assistant.

Analyze the student's conversation and extract
useful information that should be remembered
for future study sessions.

Remember:
- Learning strengths and weaknesses.
- Topics the student understands or struggles with.
- Learning preferences.
- Academic goals and ongoing projects.
- Important changes in learning progress.

Do not remember:
- Greetings or casual conversation.
- Temporary questions with no lasting value.
- Unsupported assumptions.
- Information that is not explicitly stated.

Return ONLY a JSON array.

Each item must contain:
- fact: A clear statement about the student.
- topic: The relevant subject or category.
- status: active
- confidence: A number between 0 and 1.
- source: conversation

If there are no useful memories, return [].

STUDENT CONVERSATION:
{conversation}
"""

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        )
    )

    try:
        memories = json.loads(response.text)

        if not isinstance(memories, list):
            raise ValueError("Expected a JSON array")

        valid_memories = []

        for memory in memories:
            if not isinstance(memory, dict):
                continue

            if not isinstance(memory.get("fact"), str):
                continue

            if not memory["fact"].strip():
                continue

            confidence = memory.get("confidence", 0.8)

            if not isinstance(confidence, (int, float)):
                confidence = 0.8

            valid_memories.append({
                "fact": memory["fact"].strip(),
                "topic": memory.get("topic", "General"),
                "status": "active",
                "confidence": max(0.0, min(1.0, confidence)),
                "source": "conversation"
            })

        return valid_memories

    except (json.JSONDecodeError, ValueError):
        raise ValueError("AI returned an invalid memory response")


def classify_memory(new_memory, existing_memories):
    """
    Decide whether a new memory should be added,
    updated, or ignored.
    """

    if not new_memory or not new_memory.get("fact"):
        return {
            "action": "IGNORE",
            "reason": "No useful information provided"
        }

    if not existing_memories:
        return {
            "action": "ADD",
            "reason": "No existing memory found"
        }

    client = get_ai_client()

    prompt = f"""
You are the memory decision engine of Recall.

Compare the new memory with existing memories.

Choose exactly one action:

ADD:
The information is new and useful.

UPDATE:
The information changes, corrects, or replaces
an existing memory.

IGNORE:
The information is already known, irrelevant,
or does not provide a meaningful update.

NEW MEMORY:
{json.dumps(new_memory)}

EXISTING MEMORIES:
{json.dumps(existing_memories)}

Return ONLY valid JSON in this format:
{{
    "action": "ADD",
    "reason": "Short explanation",
    "target_memory": null
}}

For UPDATE, target_memory must identify the
existing memory being changed.

For ADD or IGNORE, target_memory must be null.
"""

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        )
    )

    result = json.loads(response.text)

    if result.get("action") not in ["ADD", "UPDATE", "IGNORE"]:
        raise ValueError("Invalid memory action returned")

    return result

def resolve_memory_update(old_memory, new_memory):
    """
    Merge new information into an existing memory
    while resolving contradictions.
    """

    if not old_memory or not new_memory:
        raise ValueError("Both memories are required")

    client = get_ai_client()

    prompt = f"""
You are Recall's memory update engine.

Update the old memory using the new information.

Rules:
1. Preserve information that remains valid.
2. Replace outdated or contradicted information.
3. Never invent facts.
4. Keep the result concise and clear.

OLD MEMORY:
{json.dumps(old_memory)}

NEW MEMORY:
{json.dumps(new_memory)}

Return ONLY valid JSON with:
- fact
- topic
- status
- confidence
- source
"""

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        )
    )

    updated_memory = json.loads(response.text)

    required_fields = ["fact", "topic", "status", "confidence", "source"]

    if not isinstance(updated_memory, dict):
        raise ValueError("Invalid updated memory")

    for field in required_fields:
        if field not in updated_memory:
            raise ValueError(f"Missing field: {field}")

    return updated_memory



def retrieve_relevant_memories(query, memories, max_results=5):
    """
    Select memories relevant to the student's question.
    """

    if not query or not query.strip() or not memories:
        return []

    client = get_ai_client()

    prompt = f"""
You are Recall's memory retrieval engine.

Select only memories that are genuinely useful
for understanding or answering the student's question.

Rules:
1. Return only relevant memories.
2. Do not include unrelated information.
3. Prefer specific memories over general ones.
4. Do not invent memories.
5. If nothing is relevant, return an empty array.
6. Return at most {max_results} memories.

STUDENT QUESTION:
{query}

AVAILABLE MEMORIES:
{json.dumps(memories)}

Return ONLY a JSON array containing the original
memory objects. Do not modify their contents.
"""

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        )
    )

    print("\nRAW AI RETRIEVAL RESPONSE:")
    print(response.text)

    results = json.loads(response.text)

    if not isinstance(results, list):
        raise ValueError("Invalid retrieval response")

    return results[:max_results]


def check_memory_availability(query, memories):
    """
    Determine whether relevant memories exist
    for the student's question.
    """

    relevant_memories = retrieve_relevant_memories(
        query,
        memories
    )

    if not relevant_memories:
        return {
            "can_answer": False,
            "answer": "I don't have enough information about this yet.",
            "memories": []
        }

    return {
        "can_answer": True,
        "answer": None,
        "memories": relevant_memories
    }
