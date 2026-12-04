# WattWise Project Rules (`AGENTS.md`)

- All money and kWh figures come from the Python functions in `calc/`. The AI model never calculates or invents a number.
- Never invent tariff rates, subsidies, APIs or government integrations. If a fact is unverified, mark it `"unverified"` in code and UI and tell the user.
- Store every tariff value with its source URL, effective date and last-checked date.
- No secrets in code or git. Use `.env` and keep `.env.example` updated.
- Treat all user input (names, CSVs, bill images, chat messages) as untrusted.
- Add tests for every fix and feature. Do not remove working features without asking.
- Explain changes in simple English.

## Product & Delivery Standards
- Real-world orientation only: do not create demo users, seeded demo logins, or default passwords.
- English-only UI and AI responses (simple, clear English; do not use Kannada).
- Brand palette: Jet Black (`#09090B`), Cerulean Blue (`#0EA5E9` / `#007BA7`), and Neon Rose (`#FF2E93`) across Dark and Light modes.
