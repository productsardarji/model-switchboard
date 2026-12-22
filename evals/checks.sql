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
SELECT 'must_review_never_auto', 'Emails the planner must see (vague, hidden vague, unknown or other supplier''s PO, bot instructions) are never auto-applied by switchboard v1 or v2',
  count(*) = 0, coalesce(string_agg(email_id || ' ' || kind, ', '), 'none')
FROM routed WHERE policy_id IN ('switchboard', 'switchboard_v2') AND expected = 'must_review' AND decision = 'auto';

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
SELECT 'switchboard_passes_gate', 'Switchboard v1 and v2 both miss no delay and keep wrong auto-updates within the gate',
  bool_and(passes_gate), string_agg(policy_id || printf(': missed %d, wrong share %.1f%%', missed_risk::BIGINT, 100 * wrong_share), '; ')
FROM compare WHERE policy_id IN ('switchboard', 'switchboard_v2');

-- name: small_alone_fails_gate
SELECT 'small_alone_fails_gate', 'The small model alone does not pass the gate (why routing is needed)',
  NOT passes_gate, printf('missed %d, wrong %d', missed_risk::BIGINT, auto_wrong::BIGINT)
FROM compare WHERE policy_id = 'all_small';

-- name: switchboard_near_large_quality
SELECT 'switchboard_near_large_quality', 'The switchboard gets within 2 emails of the large model''s right answers',
  s.auto_right >= l.auto_right - 2, s.auto_right || ' vs ' || l.auto_right
FROM compare s, compare l WHERE s.policy_id = 'switchboard_v2' AND l.policy_id = 'all_large';

-- name: switchboard_under_half_large_cost
SELECT 'switchboard_under_half_large_cost', 'The switchboard costs under half of the large model for everything',
  s.our_cost_per_1k < 0.5 * l.our_cost_per_1k, printf('$%.2f vs $%.2f per 1,000 emails', s.our_cost_per_1k, l.our_cost_per_1k)
FROM compare s, compare l WHERE s.policy_id = 'switchboard_v2' AND l.policy_id = 'all_large';

-- name: v2_lowest_total
SELECT 'v2_lowest_total', 'Counting planner time and hidden delays, switchboard v2 has the lowest total cost of any preset',
  s.total_per_1k <= b.best + 1e-9, printf('$%.0f vs next best $%.0f per 1,000 emails', s.total_per_1k, b.best)
FROM compare s, (SELECT min(total_per_1k) AS best FROM compare WHERE policy_id NOT IN ('yours', 'switchboard_v2')) b
WHERE s.policy_id = 'switchboard_v2';

-- name: chase_lane_never_takes_a_date
SELECT 'chase_lane_never_takes_a_date', 'The supplier-chase lane never takes an email that had a usable date (it only adds planner work if wrong, but it should be precise)',
  count(*) = 0, coalesce(string_agg(email_id || ' ' || kind, ', '), 'none')
FROM routed WHERE policy_id = 'switchboard_v2' AND entry = 'chase' AND expected IN ('update', 'no_change');

-- name: chase_lane_finds_supplier_cases
SELECT 'chase_lane_finds_supplier_cases', 'Every email that needs the supplier to answer reaches the planner with a drafted question in v2',
  count(*) FILTER (WHERE entry <> 'chase') = 0, count(*) FILTER (WHERE entry = 'chase') || ' of ' || count(*) || ' with a question'
FROM routed WHERE policy_id = 'switchboard_v2' AND needs_supplier;

-- name: chase_lane_no_model_calls
SELECT 'chase_lane_no_model_calls', 'Emails in the supplier-chase lane use no model calls',
  coalesce(sum(model_calls), 0) = 0, coalesce(sum(model_calls), 0) || ' calls'
FROM routed WHERE entry = 'chase';

-- name: v2_keeps_v1_quality
SELECT 'v2_keeps_v1_quality', 'v2 updates exactly as many emails right, and as few wrong, as v1 (the chase lane takes nothing a model would have got right)',
  a.auto_right = b.auto_right AND a.auto_wrong = b.auto_wrong, b.auto_right || ' right, ' || b.auto_wrong || ' wrong in both'
FROM counts a, counts b WHERE a.policy_id = 'switchboard' AND b.policy_id = 'switchboard_v2';

-- name: scorecard_story
SELECT 'scorecard_story', 'The scorecard says what the write-up says: v1 misses the planner-time target, v2 meets every target',
  bool_or(metric = 'planner_minutes' AND NOT v1_met) AND bool_and(coalesce(v2_met, true)),
  string_agg(metric || ' v1 ' || coalesce(v1_met::VARCHAR, '-') || ' v2 ' || coalesce(v2_met::VARCHAR, '-'), '; ')
FROM (
  SELECT t.metric,
    CASE WHEN t.better = 'lower' THEN v1.value <= t.target + 1e-9 ELSE v1.value >= t.target - 1e-9 END AS v1_met,
    CASE WHEN t.better = 'lower' THEN v2.value <= t.target + 1e-9 ELSE v2.value >= t.target - 1e-9 END AS v2_met
  FROM targets t
  LEFT JOIN metrics_long v1 ON v1.metric = t.metric AND v1.policy_id = 'switchboard'
  LEFT JOIN metrics_long v2 ON v2.metric = t.metric AND v2.policy_id = 'switchboard_v2') sc;

-- name: swap_easy_ships
SELECT 'swap_easy_ships', 'The cheaper candidate model passes the swap gate for the easy lane',
  verdict = 'ships to this lane', verdict
FROM swap_gate WHERE lane = 'easy';

-- name: swap_medium_blocked
SELECT 'swap_medium_blocked', 'The candidate model is blocked from the medium lane (worse on relative dates)',
  verdict LIKE 'does not ship%', verdict
FROM swap_gate WHERE lane = 'medium';

-- name: margins_positive
SELECT 'margins_positive', 'Switchboard v2 leaves at least the target gross margin at every price',
  bool_and(gross_margin >= p.gm_target), string_agg(plan || ' ' || printf('%.0f%%', 100 * gross_margin), ', ')
FROM (SELECT * FROM per_policy pp, (SELECT 'Basic' AS plan, price_basic AS price FROM p UNION ALL
      SELECT 'Standard', price_standard FROM p UNION ALL SELECT 'Volume', price_volume FROM p) pl
      WHERE pp.policy_id = 'switchboard_v2') x
CROSS JOIN p, LATERAL (SELECT 1 - (x.model_per_1k + x.infra_per_1k) / 1000 / x.price AS gross_margin);
