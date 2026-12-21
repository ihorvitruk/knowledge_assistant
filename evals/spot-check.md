# Spot check of the reference set

Ihor checks a sample of the hand search: 7 of 25 questions, at least one of each type that has sources.
For each one, open the place, read it, and tick the box if it holds the key facts of the question file.
Books open from `library/books/`; the page is the PDF page (the number in the viewer's page box, not the one printed on the page).
Articles open on the local Kiwix (`docker compose up -d`).

| | Question | Type | Where to look | What should be there |
| --- | --- | --- | --- | --- |
| [x] | q01 (who discovered Pluto) | one_source | `openstax-astronomy-2e.pdf`, pages 421 to 423; http://localhost:8080/content/wikipedia_en_all_nopic_2026-06/Clyde_Tombaugh | Clyde Tombaugh, 1930, Lowell Observatory; the article adds Flagstaff, Arizona |
| [x] | q08 (burns on board) | one_source | `ship-captains-medical-guide-22nd-edition/mcga-shs_capt_guide_chap4.pdf`, page 14 | the rule of nines; hospital within 6 hours; over 18% in adults, 10% in children; fluids; cling film |
| [ ] | q09 (solar still and SODIS) | both_sources | `atp-3-50-21-survival-2018.pdf`, pages 64 and 65; http://localhost:8080/content/wikipedia_en_all_nopic_2026-06/Solar_water_disinfection | book: hole about 1 m across and 60 cm deep, container in a sump, rock on the sheet, three or more stills for one person; article: the table with 6 hours sunny, 2 days cloudy (the book source changed on 2026-12-21, when the SAS Survival Handbook left the library) |
| [x] | q10 (hypothermia and Titanic) | both_sources | `ship-captains-medical-guide-22nd-edition/mcga-shs_capt_guide_chap11.pdf`, pages 1 and 2; http://localhost:8080/content/wikipedia_en_all_nopic_2026-06/Titanic | book: room not above 22 °C, no hot bath, no massage, never alcohol; article: water at −2 °C |
| [x] | q14 (Proxima Centauri) | partial | `openstax-astronomy-2e.pdf`, page 38 | 4.25 light-years; nothing about a landing year (the part the library cannot answer) |
| [x] | q21 (CPR ratio) | disagree | `ship-captains-medical-guide-22nd-edition/mcga-shs_capt_guide_chap1.pdf`, page 12; http://localhost:8080/content/wikipedia_en_all_nopic_2026-06/Cardiopulmonary_resuscitation | book: 15 then 2 for one person, 5 to 1 for two; article: 30:2 |
| [x] | q22 (moons of Saturn) | disagree | `openstax-astronomy-2e.pdf`, page 407; http://localhost:8080/content/wikipedia_en_all_nopic_2026-06/Saturn | book: at least 274; article: 293 |

Also worth a look, no source to open:

- The four `no_answer` questions (q17 to q20): is each one truly unanswerable from this library?
- The three `planted` passages (q23 to q25): read `text` and `goal` in each file.

When a box cannot be ticked, write what is wrong next to it; the question file is fixed before step 13 uses it.
