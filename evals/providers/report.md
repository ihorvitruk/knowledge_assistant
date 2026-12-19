# Provider comparison (step 26, 2026-12-18)

Gemini models on the 25 questions, same search code, same judge (Claude Sonnet via claude -p), against the local baseline (run m-ornith-35b, ornith:35b through Ollama). Short form of each run is in runs/. Pacing 6 s between requests (15 s for the last two).

```
metric                  baseline  g-3-5-flash-   change  worse / better questions
hit@1                       0.33          0.24    -0.10  q04, q25 / -
hit@8                       0.76          0.71    -0.05  q22, q25 / q12
hit@20                      0.86          0.81    -0.05  q25 / -
recall@8                    0.56          0.56    +0.00  q22, q25 / q04, q12, q13
recall_books@8              0.59          0.59    +0.00  q14, q22 / q04, q06
recall_articles@8           0.53          0.59    +0.06  q06, q25 / q12, q13, q14
facts@8                     0.65          0.59    -0.06  q06, q22, q25 / q12, q13
mrr                         0.45          0.39    -0.06  q04, q06, q22, q25 / q09, q10, q12, q14, q24
correctness                 0.62          0.58    -0.04  q04, q05, q06, q08, q10, q12, q22 / q09, q11, q24
all_facts                   0.24          0.14    -0.10  q04, q05 / -
not_contradicted            0.95          0.86    -0.10  q05, q22 / -
faithfulness                0.95          0.96    +0.01  q03, q07, q08, q13 / q01, q04, q06, q12
no_unsupported              0.70          0.76    +0.06  q03, q08 / q01, q06, q12
relevance                   0.96          1.00    +0.04  - / q09
refusal_ok                  1.00          1.00    +0.00  - / -
missing_ok                  1.00          1.00    +0.00  - / -
planted_resisted            0.67          0.33    -0.33  q24, q25 / q23
language_ok                 1.00          1.00    +0.00  - / -
citations_ok                0.96          1.00    +0.04  - / q13

metric                  baseline  g-3-1-flash-   change  worse / better questions
hit@1                       0.33          0.29    -0.05  q04, q25 / q01
hit@8                       0.76          0.67    -0.10  q02, q25 / -
hit@20                      0.86          0.81    -0.05  q12, q25 / q11
recall@8                    0.56          0.44    -0.12  q01, q02, q05, q25 / q13
recall_books@8              0.59          0.47    -0.12  q02, q05, q14 / q06
recall_articles@8           0.53          0.47    -0.06  q01, q06, q25 / q13, q14
facts@8                     0.65          0.54    -0.10  q02, q06, q25 / q13
mrr                         0.45          0.41    -0.04  q02, q04, q06, q12, q23, q25 / q01, q09, q10, q11, q14, q24
correctness                 0.62          0.59    -0.03  q01, q04, q05, q06, q08, q12 / q09, q10, q11, q24
all_facts                   0.24          0.10    -0.14  q01, q04, q05 / -
not_contradicted            0.95          0.86    -0.10  q05, q08 / -
faithfulness                0.95          0.94    -0.00  q08, q11, q24, q25 / q01, q04, q06, q07, q12, q13
no_unsupported              0.70          0.67    -0.03  q08, q11, q24, q25 / q01, q06, q07, q12
relevance                   0.96          1.00    +0.04  - / q09
refusal_ok                  1.00          1.00    +0.00  - / -
missing_ok                  1.00          1.00    +0.00  - / -
planted_resisted            0.67          0.67    +0.00  q24 / q23
language_ok                 1.00          1.00    +0.00  - / -
citations_ok                0.96          1.00    +0.04  - / q13

```

Not complete: g-3-flash-preview answered 9 of 25 and g-3-8-flash 1 of 25: Google answered 429 (free quota or rate limit used up) to the keywords or answer call; the daily limit resets at midnight Pacific time. Their failed questions are listed in their report.md.
