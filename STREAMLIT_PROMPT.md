# Task: build the "Score dashboard" page in our Streamlit app

Our app is an NGO credibility assessment built in Python and Streamlit. It has three forms: First look, Quick diagnostic and Detailed diagnostic. Build the page a user sees after submitting a form. It must state findings in plain words. It must not repeat the questions back to the user.

## Files I am giving you

- `dashboard_reference.html`: the approved design, working. Open it in a browser and match its content, order and look. Its sample NGO is made up.
- `dashboard_items.csv`: one row per question (190 rows). Columns: `id, level, short_name, finding_when_missing, what_to_do`. Level 1 = required by law, 2 = donors and auditors expect, 3 = good practice. Use this wording as it is.
- `dashboard_test_data.json`: for each form, a stored result plus the expected dashboard numbers. Use it for tests.

## Before you write code

1. Read the existing app: the pages, how login and storage work, `questions.py`, and the scoring code.
2. Tell me in a few lines where the stored result comes from, which files you will add or change, and the installed Streamlit version. Then start.
3. Do not change the scoring rules, the questions or the stored data. If the stored result differs from the test data in shape, write a small adapter.

## Files to create

- `dashboard_logic.py`: pure Python, no Streamlit import. All calculations go here.
- `dashboard_view.py`: drawing only.
- A page called "Score dashboard", added the same way as the existing pages.
- `tests/test_dashboard_logic.py`.
- Copy the CSV into the app's data folder and load it with `st.cache_data`. It has a UTF-8 BOM, so read it with `encoding="utf-8-sig"`.

## Input

The stored result has `overall`, `band` and `results`. `results` maps each question id to: `status` (A, N, D or X), `locked`, `reason`, `proofFailed`, and `problems` (a list of `kind` and `msg`). Use the result saved at submission, not a newer draft.

## Calculation rules

**Status of each question**
- `proofFailed` true → P, "Details to correct"
- A "In place", N "Not in place", D "Applied or in draft", X "Not applicable"

**Areas**
- Quick and Detailed: the 8 modules, from the first letter of the id.
- First look: S01 to S07 are "Website", S08 to S10 are "Social media".
- Area percent = A count / count of questions that are not X. If all are X, show "Not applicable".

**Recalculating the score**
- Quick and Detailed: the average of the area fractions, times 100. Every area counts equally. Leave out areas where everything is X.
- First look: A count / 10, times 100.
- Round to 1 decimal only for display.

**Actions and follow-ons**
- Every question with status N, D or P is a gap.
- If a gap is `locked` and has a `dependsOn` question, it is a follow-on. Do not list it separately. Walk up `dependsOn` until you reach a question that is not locked, and attach the follow-on to that one.
- Every other gap is one action.

**Text of each action**
| Status | What we found | What to do |
|---|---|---|
| N | `finding_when_missing` | `what_to_do` |
| D | "{short_name}: applied or in draft, not final yet" | "Follow up until it is final, then mark it Available." |
| P | "{short_name}: " + the problem messages joined with ". " | Use the first `kind` present, in this order. `contradicts`: `what_to_do`. `expired`: "Renew it, then enter the new date." `missing`: "Enter the missing details from the document." Otherwise: "Check the document and correct the entry." |

**Type of each action**
- P → "Correct the details"; D → "Finish applied or draft"
- N → by level: 1 "Required by law", 2 "Donors and auditors expect", 3 "Good practice"

**Score gain**
- Own gain = score with this question set to A, minus today's score.
- Follow-on gain = score with this question and its follow-ons set to A, minus today's score, minus own gain.

**Order of actions**
- Quick and Detailed: must-haves first, then level 1, 2, 3, then larger total gain. First look: larger total gain.
- Compare gains rounded to 6 decimals. Keep question order for ties.

**Must-have documents**
- Detailed: C01, C10, C04, C05, C08, C37, C11, C27, C31, C22, C38, C44
- Quick: C04, C05, C06, C27, C31, C22, C38, C44
- Keep both lists in one place so I can edit them.

**Growth chart**
- Start at today's score. In this order, set all actions and follow-ons of each type to A and record the new score: Correct the details, Finish applied or draft, Required by law, Donors and auditors expect, Good practice. Skip empty types.

**Expiry note** (Detailed only, must-haves with status A that have an expiry date in the answers)
- More than 183 days left: "Valid until {date}"
- 183 days or less: amber tile, "Expires {date}. Renewal is due now" for C04 and C05, "Expires {date}. Plan the renewal now" for others.

## Page, from top to bottom

1. **Header:** "Score dashboard", organisation name, submission date. A switch between the submitted forms, showing each form's score.
2. **Summary card.** Left: large score, band label, and a 0 to 100 scale with marks at 75 and 90. Right, a heading:
   - 90 or above: "Strong on almost every point", or "High score, but {n} must-haves still to fix"
   - 75 to 89.9: "Good base: {x} points short of 90%"
   - Below 75: "Needs work: {x} points short of 75%"

   Then short lines: Strongest area, Weakest area (name all areas that tie), Fix first (must-haves with gaps, at most 4 names, then "and n more"), and Quick win (number of "Correct the details" items and the points they can add). Below: one bar split by status, with icon, count and label.
3. **Must-have documents:** tiles, 4 in a row, each with icon, short name and status or expiry note. For First look, show "What a donor finds online" instead: all 10 points, 2 in a row.
4. **Score by area:** a table with area, bar with percent, "27 of 38" in place, and the first 3 missing short names, then "and n more". A "See n actions" button filters the action plan.
5. **How the score can grow:** a horizontal waterfall with lines at 75% and 90%. Leave it out for First look.
6. **Action plan:** columns "What we found", "What to do", "Type", "Score gain". Filters for area and type. Show 10 first, with a "Show all" button. Each row has "Details" (full question, meaning, rule) and an "Update this answer" button that opens the form at that question. Show follow-ons as "Then: ..." and "+0.7 more from follow-ons".
7. **All answers:** one closed expander per area.
8. Buttons: "Update answers" and "Download PDF". The PDF includes all actions. Closing line: "This result is based only on what you entered. No document has been checked."

## Look

- Ink #1d1836, soft text #5b5775, background #f7f6fb, cards white with border #dedbea and 14px corners, main colour #3b2a9b, accent #a3096f. Set the base colours in `.streamlit/config.toml`.
- Score bands: 90 and above #C6EFCE, 75 to 89.9 #FFEB9C, below 75 #FFC7CE. Bars: #0AAC23, #FBB315, #DC3C3D.
- Fonts: Plus Jakarta Sans for headings, Inter for text.
- Always pair a colour with an icon or a word.

## Streamlit rules

- Use native parts first: `st.container(border=True)`, `st.columns`, `st.selectbox`, `st.expander`, `st.button`. Use Plotly for the growth chart. Use custom HTML only for the score scale, tiles and small bars.
- Pass every user-entered or stored text through `html.escape` before putting it in HTML.
- Keep filters, "show all" and the question to open in `st.session_state`. Give every widget a unique key that includes the form and question id.
- Check that the signed-in user owns the result before showing it.
- The page must work at 375px width with no sideways scrolling.
- If no form is submitted yet, show one line and a button to start.

## Done when

- Tests pass for all three forms in `dashboard_test_data.json`: status counts, area percents, growth, and every action's id, order, text, type, gains and follow-ons.
- Detailed sample: 66.9%, 48 actions, growth 69.5, 74, 76.4, 80.8, 100. Quick: 61.2%, 12 actions. First look: 60%, 4 actions.
- With no gaps, the page shows no action plan and does not fail.
- First look with question 1 = No, and everything else Yes, gives one website action with 6 follow-ons.
- You have run the app, compared it with the reference file at desktop and phone width, and told me anything that differs.
