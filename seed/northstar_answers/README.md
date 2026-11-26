# Northstar answers — demo inputs that resolve the deal

**Synthetic demo data.** These files are invented replies from Lantern staff and from the customer. They exist so you can show a deal going from "stuck" to "ready to submit". None of it is real.

## How to use
1. **Company library** (as an admin): Company library → Documents → Choose files → upload both files in `company_library/`.
   - Renewed insurance certificate: clears Q-021 in every deal
   - Pen-test retest letter: clears Q-008 in every deal
2. **Northstar deal** → Sources → **Choose folder** → `deal_uploads/`.
   - `vendor_risk_questionnaire.csv` is Priya's corrected questionnaire. It has the same file name, so it is treated as a **new version**: Q-024 to Q-060 get their real question text and go from "Question missing" to analysed.
   - The owner confirmations (Anthony, Parsa, Mina, Jai) answer the open topics. Each comes from the topic's accountable owner, so it counts as *verified*.
   - Priya's email confirms Records Management applies and states the retention it needs.

## What should happen
- Blockers clear: subprocessors (Mina), inference region (Anthony), pen test, insurance.
- Q-001 to Q-023 and Q-024 to Q-060 become Supported. A few may stay Unverified, which is fine because a human still approves everything.
- Each track's stage becomes **Ready to submit**. The Outbox drops most asks; approve answers to build the package.

You can also upload files one at a time for a slower, step-by-step demo: watch the Activity diff after each one.
