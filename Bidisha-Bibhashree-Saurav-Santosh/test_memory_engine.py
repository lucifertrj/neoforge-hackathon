
from memory_engine import extract_memories

conversation = """
I am learning Python.
I understand loops, but I find recursion difficult.
I want to improve my problem-solving skills.
"""

memories = extract_memories(conversation)

print("\nEXTRACTED MEMORIES:\n")

for memory in memories:
    print(memory)
