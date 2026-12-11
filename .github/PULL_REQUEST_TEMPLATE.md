## Summary

<!-- What user-visible behavior changes? -->

## Related issue

Closes #

## Implementation notes

<!-- Key decisions, API/schema changes, migrations, rollout or operational notes. -->

## Verification

- [ ] `ruff check backend`
- [ ] `ruff format --check backend`
- [ ] `pytest -q`
- [ ] Manual checks/screenshots for UI changes

## Safety and data

- [ ] No secrets, PAN, OTPs, payment credentials, or private user data in this change
- [ ] Money uses integer paise and order/payment state is server-authoritative
- [ ] New failure/retry/authorization edge cases are covered
