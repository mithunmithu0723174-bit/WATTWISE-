# WattWise Engineering Rules & Workflow

## Core Rules
- **Single deterministic math source:** All money (₹) and kWh figures come from the Python functions in `calc/`. The AI model never calculates or invents a number.
- **No fabricated data:** Never invent tariff rates, subsidies, APIs, or government integrations. If a fact is unverified, mark it `"unverified"` in code and UI and tell the user.
- **Tariff provenance:** Store every tariff value with its `source_url`, `effective_date`, and `last_checked_date`.
- **Secrets management:** No secrets in code or git. Use `.env` and keep `.env.example` updated.
- **Untrusted input:** Treat all user input (appliance names, CSVs, bill images, chat messages) as untrusted. Always HTML-escape rendered text and sanitize/validate inputs.
- **Tests & continuity:** Add tests for every fix and feature. Do not remove working features without asking.
- **Clear communication:** Explain changes in simple English.

## Phase Execution Workflow
1. Do one phase at a time.
2. For bug fixes, verify each bug, write a failing test first, then implement the fix.
3. At the end of each phase:
   - Run the full test suite (`pytest`).
   - Start the app and inspect the main screens in a real browser.
   - Report clearly what is **verified** and what is **unverified**.
   - Stop and wait for explicit approval before starting the next phase.
