# Next steps

1. **Run the first evaluation** and read every failure in `docs/results.md`. Each one is labelled as a retrieval or generation problem.
2. **Revise Solution C from those failures.** Save it as a new run and keep the first one, so the change can be measured.
3. **Score the main set by hand.** Compare your scores with "Facts found" and note where they disagree.
4. **Ask a teammate for new held-out questions**, written without looking at the router.
5. **Test each guardrail alone.** Turn off the number check, then the per-paper search, and see what each one is worth.
6. **Try a reranker** on the top 30 passages and weigh the gain against the extra time.
7. **Compare Docling with PyMuPDF** on questions whose answers sit in tables.
