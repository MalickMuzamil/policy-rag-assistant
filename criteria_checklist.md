# Submission Checklist — L1_Case01_Benefits_Policy_Assistant

## Deliverables

- [ ] Working single-file (or small) RAG assistant that runs end-to-end over the handbook.
- [ ] Your own evaluation across all fifteen questions in `data/sample_questions.csv`: for each, the answer given, the policy cited, and your judgement of whether it is correct and properly grounded.
- [ ] At least one measured improvement: the before state, the change you made, and the effect — including any questions that got worse.
- [ ] A one-page design note covering your chunking strategy and why, your grounding and citation approach, and the failure modes you found.
- [ ] A short demo (recording or transcript) of the assistant answering 2-3 questions with citations, including at least one question it handles badly.
- [ ] A context artifact (`CLAUDE.md` or `.github/copilot-instructions.md`) plus evidence of what changed in the output after you added it.
- [ ] Declared-effort statement: approximate hours spent and what you chose to cut.

## Evidence standard

Every claim must cite a policy id, a question id, or a measured number. "The
assistant handles conflicts well" scores nothing. "On Q12 the assistant returned
five years, which is unsafe because the source states both five and seven"
scores.

## Before you submit — challenge your own work

- [ ] Have I solved the actual business problem in the scenario, not just made the code run?
- [ ] Can I explain every significant decision and the alternatives I rejected?
- [ ] **Have I gone looking for questions my assistant gets wrong, rather than only reporting the ones it gets right?** This handbook is a real-world document and it is not uniformly clean. Some questions cannot be answered correctly from a single retrieved passage, and at least one cannot be answered from the handbook at all. A self-evaluation that reports everything passing means the search was not serious.
- [ ] Does my assistant ever state something confidently that the handbook does not actually support?
- [ ] Does my write-up let the work speak for itself, without guessing at how it will be scored?

## How this will be assessed

Your assistant is run against a **held-out set of questions you have not seen**,
drawn from the same handbook. Self-reported accuracy on `sample_questions.csv`
establishes whether your evaluation was honest — not whether your system
generalises.

You will also answer several questions about your own submission at submission
time. They reference specific questions and policies in this case, so they
cannot be prepared in advance.
