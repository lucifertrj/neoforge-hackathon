
from memory_engine import retrieve_relevant_memories

memories = [
    {
        "fact": "The student understands Python loops.",
        "topic": "Python"
    },
    {
        "fact": "The student now understands Python recursion.",
        "topic": "Python"
    },
    {
        "fact": "The student wants to improve problem-solving skills.",
        "topic": "Academic Goals"
    },
    {
        "fact": "The student is learning machine learning.",
        "topic": "Machine Learning"
    }
]

query = "Give me some recursion practice problems."

results = retrieve_relevant_memories(query, memories)

print("\nRELEVANT MEMORIES:\n")

for memory in results:
    print(memory)
