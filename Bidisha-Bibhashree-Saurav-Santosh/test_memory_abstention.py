
from memory_engine import check_memory_availability

memories = [
    {
        "fact": "The student now understands Python recursion.",
        "topic": "Python"
    },
    {
        "fact": "The student wants to improve problem-solving.",
        "topic": "Academic Goals"
    }
]

query = "What is my favourite cricket team?"

result = check_memory_availability(query, memories)

print("\nABSTENTION RESULT:\n")
print(result)
