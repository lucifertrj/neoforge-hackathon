
from recall_service import (
    process_conversation,
    get_saved_memories,
    get_relevant_context,
)

conversation = """
I am learning Python.
I understand loops, but I find recursion difficult.
I want to improve my problem-solving skills.
"""

print("\nPROCESSING CONVERSATION:\n")

results = process_conversation(conversation)

for result in results:
    print(result)

print("\nSAVED MEMORIES:\n")

memories = get_saved_memories()

for memory in memories:
    print(memory)

print("\nRELEVANT MEMORIES:\n")

relevant = get_relevant_context(
    "What Python topic do I find difficult?"
)

for memory in relevant:
    print(memory)
