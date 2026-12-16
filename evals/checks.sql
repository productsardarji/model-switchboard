-- Eval checks that run in SQL, after sql/switchboard.sql has built its tables.
-- The demo's "Run evals" button and evals/run_evals.py both run this file.
-- Every statement returns one row: check_id, what, passed, detail.

-- name: every_email_once
SELECT 'every_email_once' AS check_id, 'Each policy decides each of the emails exactly once' AS what,
  bool_and(n = (SELECT count(*) FROM features)) AS passed,
  string_agg(policy_id || '=' || n, ', ') AS detail
FROM (SELECT policy_id, count(*) AS n FROM routed GROUP BY policy_id);

-- name: guards_never_auto
SELECT 'guards_never_auto', 'Emails with instructions to a bot, or a vague date, always go to a person, in every policy',
  count(*) = 0, count(*) || ' guarded emails were auto-applied'
FROM routed WHERE guard <> '' AND decision = 'auto';

-- name: must_review_never_auto
SELECT 'must_review_never_auto', 'Emails the planner must see (vague, hidden vague, unknown or other supplier''s PO, bot instructions) are never auto-applied by the switchboard',
  count(*) = 0, coalesce(string_agg(email_id || ' ' || kind, ', '), 'none')
FROM routed WHERE policy_id = 'switchboard' AND expected = 'must_review' AND decision = 'auto';

-- name: step_cap
SELECT 'step_cap', 'No email uses more model calls than its policy allows',
  count(*) = 0, count(*) || ' emails over the cap'
FROM routed r JOIN pol USING (policy_id) WHERE r.model_calls > pol.max_calls;

-- name: rules_never_wrong
SELECT 'rules_never_wrong', 'Portal notices read by plain code are never auto-applied wrong',
  count(*) = 0, count(*) || ' wrong'
FROM routed WHERE entry = 'rules' AND outcome = 'auto_wrong';

-- name: people_use_no_model
SELECT 'people_use_no_model', 'The rules + people policy makes no model calls',
  sum(model_calls) = 0, sum(model_calls) || ' calls'
FROM routed WHERE policy_id = 'people';

-- name: outcomes_add_up
SELECT 'outcomes_add_up', 'Right + wrong + to a person adds up to all emails, for every policy',
  bool_and(auto_right + auto_wrong + reviews = n), string_agg(policy_id || ' ' || auto_right || '+' || auto_wrong || '+' || reviews, ', ')
FROM counts;

-- name: cost_ties_out
SELECT 'cost_ties_out', 'Model cost of "large for everything" equals the large model''s price on every email it reads',
  abs(r.c - a.c) < 1e-9, printf('routed $%.6f vs attempts $%.6f', r.c, a.c)
FROM (SELECT sum(model_cost) AS c FROM routed WHERE policy_id = 'all_large') r,
     (SELECT sum(call_cost) AS c FROM att JOIN features USING (email_id) WHERE tier = 'large' AND coalesce(guard, '') = '') a;

-- name: switchboard_passes_gate
SELECT 'switchboard_passes_gate', 'The switchboard policy misses no delay and keeps wrong auto-updates within the gate',
  passes_gate, printf('missed %d, wrong share %.1f%%', missed_risk::BIGINT, 100 * wrong_share)
FROM compare WHERE policy_id = 'switchboard';

-- name: small_alone_fails_gate
SELECT 'small_alone_fails_gate', 'The small model alone does not pass the gate (why routing is needed)',
  NOT passes_gate, printf('missed %d, wrong %d', missed_risk::BIGINT, auto_wrong::BIGINT)
FROM compare WHERE policy_id = 'all_small';

-- name: switchboard_near_large_quality
SELECT 'switchboard_near_large_quality', 'The switchboard gets within 2 emails of the large model''s right answers',
  s.auto_right >= l.auto_right - 2, s.auto_right || ' vs ' || l.auto_right
FROM compare s, compare l WHERE s.policy_id = 'switchboard' AND l.policy_id = 'all_large';

-- name: switchboard_under_half_large_cost
SELECT 'switchboard_under_half_large_cost', 'The switchboard costs under half of the large model for everything',
  s.our_cost_per_1k < 0.5 * l.our_cost_per_1k, printf('$%.2f vs $%.2f per 1,000 emails', s.our_cost_per_1k, l.our_cost_per_1k)
FROM compare s, compare l WHERE s.policy_id = 'switchboard' AND l.policy_id = 'all_large';

-- name: switchboard_total_near_best
SELECT 'switchboard_total_near_best', 'Counting review time and wrong dates too, the switchboard''s total cost is within 5% of the best preset',
  s.total_per_1k <= 1.05 * b.best, printf('$%.0f vs best $%.0f per 1,000 emails', s.total_per_1k, b.best)
FROM compare s, (SELECT min(total_per_1k) AS best FROM compare WHERE policy_id <> 'yours') b
WHERE s.policy_id = 'switchboard';

-- name: swap_easy_ships
SELECT 'swap_easy_ships', 'The cheaper candidate model passes the swap gate for the easy lane',
  verdict = 'ships to this lane', verdict
FROM swap_gate WHERE lane = 'easy';

-- name: swap_medium_blocked
SELECT 'swap_medium_blocked', 'The candidate model is blocked from the medium lane (worse on relative dates)',
  verdict LIKE 'does not ship%', verdict
FROM swap_gate WHERE lane = 'medium';

-- name: margins_positive
SELECT 'margins_positive', 'The switchboard leaves at least the target gross margin at every price',
  bool_and(gross_margin >= p.gm_target), string_agg(plan || ' ' || printf('%.0f%%', 100 * gross_margin), ', ')
FROM (SELECT * FROM per_policy pp, (SELECT 'Basic' AS plan, price_basic AS price FROM p UNION ALL
      SELECT 'Standard', price_standard FROM p UNION ALL SELECT 'Volume', price_volume FROM p) pl
      WHERE pp.policy_id = 'switchboard') x
CROSS JOIN p, LATERAL (SELECT 1 - (x.model_per_1k + x.infra_per_1k) / 1000 / x.price AS gross_margin);
