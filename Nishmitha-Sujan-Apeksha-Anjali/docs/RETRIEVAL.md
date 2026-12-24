# Choosing how to search

`rpa eval retrieval` reproduces the first table. It needs the index, but no API key.

**Data.** 36 facts drawn from randomly sampled passages, each asked for in two ways, so 72 queries. They are separate
from the 30 evaluation questions. A query counts as found when a passage holding the fact is among the results.
**Rule**, written before measuring: the method that finds the most in its top 8 wins, and a simpler one wins if it is
within 2 queries.

| Method | Keyword queries | Plain queries | All | Mean reciprocal rank | ms per query |
| --- | --- | --- | --- | --- | --- |
| Dense (bge-small) | 26/36 | 17/36 | 43/72 | 0.33 | 32 |
| BM25 | 35/36 | 11/36 | 46/72 | 0.42 | 5 |
| **Hybrid, used** | 35/36 | 19/36 | **54/72** | 0.42 | 29 |
| Hybrid + reranker | 33/36 | 20/36 | 53/72 | 0.50 | about 800 |

The embedded store and a Qdrant 1.21.0 server give the same counts. Times come from a 4-core CPU and vary with load.

## The first test set was biased

At first there were only the keyword queries. They were written while looking at the passage, so they borrowed its
words. BM25 and hybrid tied at 35/36, and the rule would have picked BM25 as the simpler. Students who have not read
the paper do not know its words, so a second phrasing without them was added for every fact. On those, BM25 finds 11 of
36 and hybrid 19.

## A larger embedding model

bge-base against bge-small, both as hybrid search cut at 8 results from a search of 16: 57/72 against 55/72. That is
within 2, so the smaller model stays. The larger one took 301 s to index the papers instead of 85 s, and about 80 ms per
query.

## How many passages

| Passages returned | Keyword | Plain | All | Characters |
| --- | --- | --- | --- | --- |
| 8 | 35/36 | 19/36 | 54/72 | 8,000 |
| **12, used** | 36/36 | 23/36 | **59/72** | 11,900 |
| 16 | 36/36 | 26/36 | 62/72 | 15,900 |

This had no rule set in advance; 12 is a judgement. The first four extra passages add 5 found queries for about 1,000
tokens, and the next four add 3. Plain RAG and the agent use the same number, so the choice favours neither.
`RPA_TOP_K` changes it.

## What this means for the agent

With 12 passages, one search still misses 13 of the 36 plainly worded facts. For the plain queries missed in the top 8,
the right paper was always among the results and only the passage was wrong. That is the case `read_section` is for.
Whether it is worth its cost is for the evaluation to say.
