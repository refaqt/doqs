# 2026-11-30 — A decision was merged, but the docs that people follow did not change

## What happened

ADR-024 (generic parts from requirements to CAD, and variants by brand) was merged as a decision
record only. The guides, the templates, the scripts and the agent routes still taught the old way:
`roles.md` covered only a machine that buys one part, `use-part` wrote a brand-specific SysML part,
and no skill showed abstract parts or variations. A person or an agent who followed the docs, and
did not read the decision record, still designed brand first. The user had to point this out.

## Why it went wrong

A decision record says why. It is not where people look when they do the work: they follow the
guide, copy a template, run a script, or are sent somewhere by `AGENTS.md`. Since ADR-022, agents
read less at the start, so a rule that only a decision record holds is never read. The same gap
caused the original problem: ADR-005 already said "name the job, not the product", but the routes
did not lead there.

## Prevention rule

A decision record that changes how people work lands in the same change as the guide, the
templates, the scripts and the agent routes it changes. Until then its status stays Proposed. When
you write one, list in it every living file it changes, and check each one before you set it to
Accepted.

## Related

- [ADR-024](../decisions/2026-11-30_generic-parts-and-variants.md)
- [ADR-005 role modules](../decisions/2026-09-18_role-modules.md)
- [ADR-022 agents read less at the start](../decisions/2026-11-26_lean-agent-context.md)
