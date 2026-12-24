
from memory_engine import classify_memory

existing_memories = [
    {
        "fact": "The student finds Python recursion difficult.",
        "topic": "Python",
        "status": "active"
    }
]

new_memory = {
    "fact": "The student now understands Python recursion.",
    "topic": "Python",
    "status": "active",
    "confidence": 1.0,
    "source": "conversation"
}

result = classify_memory(new_memory, existing_memories)

print("\nMEMORY DECISION:\n")
print(result)
