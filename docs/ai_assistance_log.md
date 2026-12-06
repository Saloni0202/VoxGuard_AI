# AI Assistance Log

## Tools used
| Tool | Used for |
|---|---|
| Claude (Anthropic, claude.ai chat with a code-execution sandbox) | Generated the initial code for all modules, tests, dataset, dashboard, benchmark and documents from the project brief; ran the test suite and benchmark in its sandbox. |

The developer is responsible for reviewing, understanding and running everything. **Developer: edit this table to reflect any other tools you actually used.**

## Defects in AI-generated code that were caught during this build (factual record)
1. **Audit persistence order bug** - the first version flushed a new `Audit` row before its `status` was set, causing a NOT NULL violation. It was caught by the first API smoke test; the system behaved as designed (call marked FAILED, no audit, not SAFE - invariant I4), and the code was reordered.
2. **Sentence splitter broke on titles** - "Mr. Verma's account..." was split at "Mr.", so a privacy violation in the labelled set was missed (EVAL-015). Fixed with abbreviation look-behinds.
3. **Negation regex gaps** - apostrophes in words ("it's") and "no investment is risk-free" were not handled by the first negation pattern. Fixed and covered by tests.
4. **Over-optimistic detection numbers** - the labelled set was written together with the rules and scores 1.0. A separate 14-case held-out probe, written afterwards and not used for tuning, gave recall 0.125 (1 of 8 positives). The README reports both.

## Developer's own record (to be completed by the developer)
Describe one flawed AI suggestion you personally found while working on this project: what the AI proposed, how you diagnosed it, and how you corrected it.

- Suggestion:
- Diagnosis:
- Correction:
