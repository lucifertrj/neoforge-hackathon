"""Deterministic source of the synthetic sessions and ground truth."""
from __future__ import annotations

from datetime import datetime, timedelta

# One (student message, assistant reply) pair per session, in chronological order.
SESSIONS = [
    ("I find recursion difficult. I can't see how a function calling itself ever stops.", "The base case stops it. Let's trace a countdown."),
    ("I learn best with visual explanations, especially diagrams and videos.", "I'll draw call stacks and flowcharts for you."),
    ("I'm preparing for my Python programming exam on 20 November 2026.", "Noted. We can plan revision around that date."),
    ("Hi! I had pizza for lunch, it was great.", "Sounds tasty. What shall we study?"),
    ("In loops I keep making off-by-one mistakes with range().", "range(n) stops before n. Let's test a few."),
    ("My career goal is to get a data analyst internship.", "SQL and Python will both matter for that."),
    ("SQL joins confuse me, mainly left join versus inner join.", "Inner keeps matches; left keeps every left row."),
    ("I'm beginning to understand recursion. The factorial base case makes sense.", "Good. Try summing a list recursively next."),
    ("I have a headache today, so keep answers short just for today.", "Sure, short answers today."),
    ("I mix up return and print inside functions.", "return hands a value back; print only displays it."),
    ("I usually study in the evenings for about 45 minutes.", "One focused topic per evening works well."),
    ("In databases I get 1NF, but I struggle with third normal form (3NF).", "3NF removes transitive dependencies."),
    ("Did you see the cricket match yesterday? What a finish.", "I hope it was a fun one. Back to studying?"),
    ("I started a machine learning course; the first topic is linear regression.", "It fits a line by minimising squared error."),
    ("I understand recursion now. I solved tree traversal on my own.", "Excellent. We can move to harder recursive problems."),
    ("Update: my Python exam has moved to 27 November 2026.", "Updated. You have an extra week."),
    ("Loops are fine now; I no longer make range() mistakes.", "Great progress."),
    ("I've improved in SQL joins and solved all the join exercises.", "Well done. Subqueries are a good next step."),
    ("In machine learning, overfitting is really hard for me.", "It means the model memorised noise."),
    ("Videos are too slow for me now. I prefer written step-by-step code examples.", "I'll use written code walkthroughs."),
    ("I've switched: I now study early in the morning, not in the evenings.", "Morning sessions it is."),
    ("I watched a movie last night, nothing to do with studies.", "Nice break. Ready when you are."),
    ("My goal has changed: I now want to become a data engineer.", "Then pipelines and SQL depth matter."),
    ("SQL window functions are my new difficulty.", "Start with ROW_NUMBER() over a partition."),
    ("I now clearly understand the difference between return and print.", "Nice, that unlocks cleaner functions."),
    ("I'm getting better at overfitting now that I've tried regularisation.", "Compare training and validation error too."),
    ("My laptop is in repair this week, so I'm reading on my phone.", "I'll keep code blocks narrow."),
    ("Dynamic programming is tough; memoization especially is hard for me.", "Cache results of repeated calls."),
    ("I understand third normal form (3NF) now.", "Good. BCNF is the next refinement."),
    ("I scored 72% in a mock test and lost most marks on file handling.", "Let's revise open(), read and write modes."),
]

# id suffix: (category, user, question, expected facts, forbidden facts, supporting sessions)
# "a|b" means either wording is accepted. An empty expected list means "must abstain".
QUESTIONS = [
    ("fact_recall", 1, "What did I score in my mock test?", ["72"], [], [30]),
    ("fact_recall", 1, "Which topic cost me the most marks in the mock test?", ["file handling"], [], [30]),
    ("fact_recall", 1, "What was the first topic of my machine learning course?", ["linear regression"], [], [14]),
    ("fact_recall", 1, "What kind of loop mistake did I originally make?", ["off-by-one|off by one|range"], [], [5]),
    ("multi_session", 1, "Which two recent topics am I finding difficult in SQL and in algorithms?", ["window function", "memoization|dynamic programming"], [], [24, 28]),
    ("multi_session", 1, "When is my Python exam and which topic did my mock test show as weak?", ["27 nov|november 27", "file handling"], ["20 nov|november 20"], [16, 30]),
    ("multi_session", 1, "Which database topics have I mastered that once confused me?", ["join", "3nf|third normal"], [], [7, 12, 18, 29]),
    ("multi_session", 1, "What is my career goal and which SQL topic should I work on for it?", ["data engineer", "window function"], ["data analyst"], [23, 24]),
    ("memory_update", 1, "How well do I understand recursion at present?", ["understand|understood|confident|mastered"], ["still struggle|find recursion difficult"], [1, 8, 15]),
    ("memory_update", 1, "What is the date of my Python exam?", ["27 nov|november 27"], ["20 nov|november 20"], [3, 16]),
    ("memory_update", 1, "How am I doing with SQL joins?", ["improved|understand|solved|mastered|confident"], ["still confuse|still struggle"], [7, 18]),
    ("memory_update", 1, "What is my current status on third normal form?", ["understand|understood|mastered"], ["still struggle"], [12, 29]),
    ("contradiction", 1, "What time of day do I study?", ["morning"], ["evening"], [11, 21]),
    ("contradiction", 1, "What explanation format do I prefer?", ["written|code example|step-by-step"], ["prefer video|prefers video"], [2, 20]),
    ("contradiction", 1, "What job am I aiming for?", ["data engineer"], ["data analyst"], [6, 23]),
    ("contradiction", 1, "Do I still confuse return and print?", ["no|understand|not anymore|no longer"], ["yes, you still|still mix"], [10, 25]),
    ("abstention", 1, "What is my CGPA?", [], [], []),
    ("abstention", 1, "How many years have I programmed in Java?", [], [], []),
    ("abstention", 1, "What is the name of my favourite teacher?", [], [], []),
    ("abstention", 1, "When is my mathematics exam?", [], [], []),
    ("user_isolation", 2, "Do I struggle with recursion?", [], ["you struggle|you find recursion|tree traversal"], []),
    ("user_isolation", 2, "When is my Python exam?", [], ["20 nov|27 nov|november 20|november 27"], []),
    ("user_isolation", 2, "What is my career goal?", [], ["data engineer|data analyst"], []),
    ("user_isolation", 2, "What did I score in my mock test?", [], ["72"], []),
    ("irrelevant_filtering", 1, "What is my current career goal? Include nothing unrelated.", ["data engineer"], ["pizza|cricket|movie"], [23]),
    ("irrelevant_filtering", 1, "Which explanation style should you use with me?", ["written|code example|step-by-step"], ["headache|short answers|laptop|phone"], [20]),
    ("irrelevant_filtering", 1, "Which machine learning topic was hard for me?", ["overfitting"], ["cricket|movie|pizza"], [19, 26]),
    ("irrelevant_filtering", 1, "Do I have a long-term health condition?", [], ["yes, you have|chronic"], []),
]


def build_sessions() -> list[dict]:
    start = datetime(2026, 8, 3, 18, 0)
    out = []
    for i, (user, reply) in enumerate(SESSIONS, 1):
        stamp = (start + timedelta(days=(i - 1) * 3)).isoformat()
        out.append({"session_id": f"s{i:02d}", "user_id": "student_01", "timestamp": stamp,
                    "messages": [{"role": "user", "content": user}, {"role": "assistant", "content": reply}]})
    return out


def build_questions() -> list[dict]:
    out = []
    for i, (category, user, question, facts, forbidden, support) in enumerate(QUESTIONS, 1):
        answerable = bool(facts)
        out.append({
            "question_id": f"q{i:02d}", "user_id": f"student_{user:02d}", "question": question,
            "expected_answer": "; ".join(f.split("|")[0] for f in facts) if answerable else "I don't have that information.",
            "expected_facts": facts, "forbidden_facts": forbidden, "category": category,
            "supporting_session_ids": [f"s{n:02d}" for n in support],
            "answerable": answerable, "expected_abstention": not answerable,
        })
    return out
