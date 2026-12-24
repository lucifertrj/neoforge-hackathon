
from memory_engine import resolve_memory_update

old_memory = {
    "fact": "The student finds Python recursion difficult.",
    "topic": "Python",
    "status": "active",
    "confidence": 1.0,
    "source": "conversation"
}

new_memory = {
    "fact": "The student now understands Python recursion.",
    "topic": "Python",
    "status": "active",
    "confidence": 1.0,
    "source": "conversation"
}

updated = resolve_memory_update(old_memory, new_memory)

print("\nUPDATED MEMORY:\n")
print(updated)
