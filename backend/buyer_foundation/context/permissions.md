# Buyer Foundation — Permissions

> Last verified against code: 2026-11-25

## Purpose
One shared list of buyer actions, and which role may do each. Routes use it so permission rules are the same across buyer agents.

## How it works, step by step
1. `BuyerAction` lists the actions: `buyer.read`, `buyer.research`, `buyer.review`, `buyer.match`, `buyer.draft_communication`, `buyer.approve_quote`, `buyer.send_communication`, `buyer.modify_business_record`.
2. `ROLE_ACTIONS` gives each role its allowed actions:
   - `admin`: every action.
   - `sales`: read, research, review, match, and draft communication only.
   - Any other role: nothing.
3. `can_perform(role, action)` returns true or false.
4. `buyer_intent/api.py` uses it in the `user` guard (needs READ) and the `reviewer` guard (needs REVIEW). `buyer_matching` imports those guards, so its routes use the same rules.

## Key code
| Where | What |
|---|---|
| `permissions.py:BuyerAction` | The action list |
| `permissions.py:ROLE_ACTIONS` | Role to actions map |
| `permissions.py:can_perform` | The check |
| `buyer_intent/api.py:user`, `reviewer` | Where it is used |

## Data it reads and writes
Nothing. It is a pure check with no database access.

## Rules, guards and edge cases
- Sales users can never approve a quote, send a message or change a business record through this list.
- This only answers "may this role ask for this action". The route still has to check the sign-in and call the check. Its own docstring says so.
- Admin-only routes in matching use `u['role']=='admin'` directly, not this list.
- `buyer_rfq` has its own `admin` guard and does not use this list.
- The actions `APPROVE_QUOTE`, `SEND_COMMUNICATION`, `MODIFY_BUSINESS_RECORD`, `RESEARCH`, `MATCH` and `DRAFT_COMMUNICATION` are not checked anywhere found in the code (unclear).

## Tests
`test_buyer_foundation.py::test_permissions_keep_sales_away_from_consequential_actions`.

## Change notes
- 2026-11-25: Initial write-up from code.
