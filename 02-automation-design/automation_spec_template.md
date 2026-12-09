# Automation spec: <name of the task>

> Copy this file, fill it in top to bottom, and don't build anything until section 7 is done.

## 1. The task today

- **What happens now?** Describe it step by step, as it's done by hand today.
- **Who does it, and how often?**
- **How long does it take each time?**
- **What goes wrong?** Mistakes, delays, rework.

## 2. Is it worth automating?

| Question | Answer |
|---|---|
| Does it happen often (daily or weekly)? | |
| Is it rule-based, or does it need judgement? Which parts? | |
| Is it clearly defined? Could you write the rules down for a new starter? | |
| Is the process stable, or does it keep changing? | |
| Are the inputs structured and consistent (same format, same place)? | |
| Is it time-consuming or error-prone by hand? | |
| What does a mistake cost? | |
| Time saved per month vs effort to build and maintain | |
| Could the step be removed or simplified instead of automated? | |

**Verdict:** automate / partly automate / simplify instead / leave alone, and why.

### Which platform?

| Leans Power Platform (no code) | Leans Python (low code) |
|---|---|
| Simple workflow or approval | Data processing and transformation |
| Lives in Teams, SharePoint, Outlook | Complex logic and rules |
| Triggered by an event (email, file upload) | Working with CSV, Excel, APIs |
| Maintained by non-developers | Needs flexibility and control |

**Choice:** Power Platform / Python / both (e.g. Power Automate triggers and delivers, Python does the processing).
**Who will maintain it, and where will it run?**

## 3. Inputs

| Input | Type (file / data source / user input) | Format | Where it comes from | How it arrives (trigger) | Known problems |
|---|---|---|---|---|---|
| | | | | | |

## 4. Outputs

| Output | Type (report / file / notification) | Format | Who uses it | What they do with it |
|---|---|---|---|---|
| | | | | |

Every output needs a user. If nobody uses it, cut it.

## 5. Processing steps

| # | Step | Kind (rule / calculation / transformation) | Rule or judgement? | Tool (code, AI, person) | If it fails |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |

Keep the step count down:
- [ ] Each step is needed. What breaks if it's removed?
- [ ] Rules are used where possible; AI only where judgement is needed
- [ ] Inputs are checked first, so a bad file fails early and cheaply
- [ ] It runs when the input changes, not on a timer
- [ ] Work is done once and reused, not repeated in later steps
- [ ] Items are grouped (one call for many rows, not one call per row)
- [ ] A person handles only the exceptions, not every item

## 6. Edge cases and checks

- What could the input look like on a bad day?
- What should happen with each problem: fix, flag for a person, or reject?
- How will we know the output is right?

## 7. Brief for the AI (ready for AI-assisted development)

> One paragraph you could paste to Claude to build it. Say what it reads, what it
> produces, the rules, what to flag rather than guess, and how to check it worked.

```
Build a Python script that ...
```

## 8. Start small

- **Version 1:** the smallest piece that's useful on its own:
- **Later, once v1 is trusted:**
- **Deliberately left manual:**

## 9. Before trusting the AI's code

- [ ] I can explain what each step does in plain English (ask the AI to walk through it)
- [ ] It was tested on data where I already know the right answer
- [ ] It never changes or deletes the original input
- [ ] It fails loudly on bad input, rather than quietly producing wrong output
- [ ] Someone other than me could understand and maintain it
