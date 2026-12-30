# Checking the parser by eye

Checked on 24 December 2026 with Docling 2.159.2, table mode "accurate", no OCR. `rpa inspect <arXiv ID>` writes the
page used for this: each PDF page beside the passages extracted from it. The viewing was done by Claude from
screenshots of 10 pages in 9 papers. It is a sample, not a full proofread, and a person should repeat it for any paper
that matters.

## What was viewed

| Paper, page | Why this page | Result |
| --- | --- | --- |
| MemGPT, 5 | Two columns, Tables 2 and 3 | Reading order right. Both tables match the PDF. |
| Human-like Memory Recall, 5 | Two columns, tables made of two stacked blocks | Order and numbers right. Text spanning columns is repeated in each cell. |
| Generative Agents, 9 | Two columns under a wide figure | Order right. Text drawn inside the figure is absent; the caption is there. |
| LoCoMo, 7 | Wide tables with group headings | Numbers right, group headings joined to column names. The model name is blank where one label covers several rows. |
| LongMemEval, 6 | Two tables side by side | Figure 3b right. In 3a, rows for ChatGPT and Coze ran together. |
| A-Mem, 6 | Table 1, with row labels printed sideways | Numbers right, **labels wrong**: some model names are blank, shifted, or stuck to the method name. |
| ReadAgent, 7 | Table 2, dense and grouped | **Badly damaged**: many cells hold the values of several rows. |
| MemoryAgentBench, 5 | Table with several datasets per row | Datasets, lengths and descriptions ran together within each category. |
| ExpeL, 29 (30, 32 and 33 also empty) | Pages with no passages | The pages hold example runs drawn as figures. No body text was lost. |

LoCoMo's Table 3 gives a recall of 247.4. That looked like a parsing error, but the PDF prints it.

## What was done about it

**Merged rows.** This is the dangerous fault. A quote such as `93.4% 94.8%` is in the parsed text word for word, so the
quote check alone would accept it while the number belongs to another row. `src/rpa/tables.py` detects cells that hold
several numbers. It also detects rows whose first cell is blank because one label was printed for several rows. The model is warned about such a table, and an answer that quotes a damaged row is marked `partial`
with a note to compare it with the PDF. The other rows of the same table can still be used.

**Table mode.** Docling's "fast" mode was tried on 22 of the 35 papers used here. The rest were not run, because the
result was already clear:

| | Accurate (kept) | Fast |
| --- | --- | --- |
| Table rows found | 1,542 | 1,635 |
| Rows with merged numbers | 41 | 61 |

Fast mode was better on Zep (0 damaged rows against 2, with many more rows found) and worse on A-Mem (20 against 5) and
ReadAgent (27 against 17).

**Evaluation questions.** No gold answer rests on a damaged table. `rpa eval check` confirms that every gold quote is in
its parsed paper.

## Known limits

- A wrong row label, as in parts of A-Mem's Table 1, is not detected. A blank one is. **Check numbers from tables against the PDF**; each citation links to
  its page.
- Words split over two lines can lose their hyphen ("fixedmemory").
- Formulas come out as plain characters and are not reliable.
- Text inside figures is not read.
- A paragraph that runs over a page break is cited to the page where it starts.
