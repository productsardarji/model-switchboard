-- Model Switchboard: the router, its costs and the model swap gate, in one SQL file.
--
-- The demo page (DuckDB in your browser) and sql/lab.py (DuckDB in Python) run this
-- file statement by statement, in order. Each statement starts with "-- name: x".
-- Statements that start with SELECT are results; the rest build tables.
--
-- Inputs (data/):
--   features       what the router knows about each email (agent/run_batch.py)
--   attempts       every reader's answer to every email: rules (real) and models (simulated)
--   golden         the right outcome for each email (for scoring only; the router never reads it)
--   model_prices   example prices per million tokens and latency per tier
--   policies       the preset policies to compare
--   p              one row of settings: "your setup" plus money and gate settings
--
-- The routing logic here is the same as agent/switchboard.py; evals/run_evals.py
-- checks they agree on every email for every policy.

-- name: tier_chain
-- Who to ask next when an answer is not accepted.
CREATE OR REPLACE TABLE tier_chain AS
SELECT * FROM (VALUES ('small', 'mid'), ('small_next', 'mid'), ('mid', 'large'), ('large', CAST(NULL AS VARCHAR))) t(tier, next_tier);

-- name: att
-- Every attempt with its cost at today's model prices.
CREATE OR REPLACE TABLE att AS
SELECT a.*, (a.input_tokens * m.usd_per_m_input + a.output_tokens * m.usd_per_m_output) / 1e6 * p.model_price_mult AS call_cost
FROM attempts a JOIN model_prices m USING (tier) CROSS JOIN p;

-- name: pol
-- The preset policies plus "your setup" (the settings row p).
CREATE OR REPLACE TABLE pol AS
SELECT policy_id, label, rules_first::INT AS rules_first, easy_tier, medium_tier, hard_tier, escalate::INT AS escalate,
       min_conf::DOUBLE AS min_conf, max_calls::INT AS max_calls, easy_max::DOUBLE AS easy_max,
       medium_max::DOUBLE AS medium_max, grounding::INT AS grounding
FROM policies
UNION ALL
SELECT 'yours', 'Your setup', rules_first::INT, easy_tier, medium_tier, hard_tier, escalate::INT, min_conf::DOUBLE,
       max_calls::INT, easy_max::DOUBLE, medium_max::DOUBLE, grounding::INT
FROM p;

-- name: routed
-- One row per policy and email: which readers were asked, what was accepted, and the outcome.
CREATE OR REPLACE TABLE routed AS
WITH b AS (
  SELECT pol.*, f.email_id, g.kind, g.expected, f.difficulty, coalesce(f.guard, '') AS guard, f.rules_read,
    CASE WHEN f.difficulty <= pol.easy_max THEN 'easy' WHEN f.difficulty <= pol.medium_max THEN 'medium' ELSE 'hard' END AS lane
  FROM features f JOIN golden g USING (email_id) CROSS JOIN pol),
s AS (
  SELECT *,
    CASE WHEN guard <> '' THEN 'guard' WHEN rules_first = 1 AND rules_read = 1 THEN 'rules' ELSE 'model' END AS entry,
    CASE lane WHEN 'easy' THEN easy_tier WHEN 'medium' THEN medium_tier ELSE hard_tier END AS lane_tier
  FROM b),
s1 AS (
  SELECT *, CASE WHEN entry = 'rules' THEN 'rules'
                 WHEN entry = 'model' AND lane_tier <> 'person' AND max_calls >= 1 THEN lane_tier END AS t1
  FROM s),
c1 AS (
  SELECT s1.*, a.status AS st1, a.valid AS v1, a.grounded AS g1, a.confidence AS k1, a.effect AS e1,
         a.call_cost AS cost1, a.latency_ms AS lat1, a.answer AS ans1
  FROM s1 LEFT JOIN att a ON a.email_id = s1.email_id AND a.tier = s1.t1),
d1 AS (
  SELECT *, coalesce(st1 IN ('update', 'no_change') AND v1 = 1 AND (grounding = 0 OR g1 = 1)
                     AND (t1 = 'rules' OR k1 >= min_conf), false) AS acc1
  FROM c1),
s2 AS (
  SELECT d1.*, CASE WHEN t1 IS NOT NULL AND t1 <> 'rules' AND NOT acc1 AND st1 <> 'no_exact_date'
                         AND escalate = 1 AND max_calls >= 2 THEN n.next_tier END AS t2
  FROM d1 LEFT JOIN tier_chain n ON n.tier = d1.t1),
c2 AS (
  SELECT s2.*, a.status AS st2, a.valid AS v2, a.grounded AS g2, a.confidence AS k2, a.effect AS e2,
         a.call_cost AS cost2, a.latency_ms AS lat2, a.answer AS ans2
  FROM s2 LEFT JOIN att a ON a.email_id = s2.email_id AND a.tier = s2.t2),
d2 AS (
  SELECT *, coalesce(st2 IN ('update', 'no_change') AND v2 = 1 AND (grounding = 0 OR g2 = 1) AND k2 >= min_conf, false) AS acc2
  FROM c2),
s3 AS (
  SELECT d2.*, CASE WHEN t2 IS NOT NULL AND NOT acc2 AND st2 <> 'no_exact_date'
                         AND escalate = 1 AND max_calls >= 3 THEN n.next_tier END AS t3
  FROM d2 LEFT JOIN tier_chain n ON n.tier = d2.t2),
c3 AS (
  SELECT s3.*, a.status AS st3, a.valid AS v3, a.grounded AS g3, a.confidence AS k3, a.effect AS e3,
         a.call_cost AS cost3, a.latency_ms AS lat3, a.answer AS ans3
  FROM s3 LEFT JOIN att a ON a.email_id = s3.email_id AND a.tier = s3.t3),
d3 AS (
  SELECT *, coalesce(st3 IN ('update', 'no_change') AND v3 = 1 AND (grounding = 0 OR g3 = 1) AND k3 >= min_conf, false) AS acc3
  FROM c3),
f AS (
  SELECT *,
    CASE WHEN acc1 OR acc2 OR acc3 THEN 'auto' ELSE 'review' END AS decision,
    CASE WHEN acc1 THEN t1 WHEN acc2 THEN t2 WHEN acc3 THEN t3 END AS auto_tier,
    CASE WHEN acc1 THEN e1 WHEN acc2 THEN e2 WHEN acc3 THEN e3 END AS auto_effect,
    (t1 IS NOT NULL AND t1 <> 'rules')::INT + (t2 IS NOT NULL)::INT + (t3 IS NOT NULL)::INT AS model_calls,
    coalesce(cost1, 0) + coalesce(cost2, 0) + coalesce(cost3, 0) AS model_cost,
    coalesce(lat1, 0) + coalesce(lat2, 0) + coalesce(lat3, 0) AS latency_ms,
    coalesce(st3, st2, st1) AS last_status,
    coalesce(ans3, ans2, ans1) AS last_answer
  FROM d3)
SELECT policy_id, email_id, kind, expected, difficulty, lane, entry, lane_tier, guard,
  concat_ws(' > ', t1, t2, t3) AS path, model_calls, decision, auto_tier, auto_effect,
  CASE WHEN decision = 'review' THEN 'review' WHEN auto_effect = 'right' THEN 'auto_right' ELSE 'auto_wrong' END AS outcome,
  CASE WHEN entry = 'guard' THEN 'to a person first: ' || guard
       WHEN entry = 'rules' AND acc1 THEN 'portal notice read by rules'
       WHEN entry = 'rules' THEN 'portal notice failed the checks'
       WHEN decision = 'auto' THEN 'accepted from the ' || replace(auto_tier, '_', ' ') || ' model'
       WHEN t1 IS NULL THEN lane || ' lane goes to a person'
       WHEN last_status = 'no_exact_date' THEN 'a model found no exact date'
       ELSE 'not accepted after ' || model_calls::VARCHAR || ' model call(s)' END AS reason,
  last_answer AS answer, model_cost, latency_ms
FROM f;

-- name: counts
CREATE OR REPLACE TABLE counts AS
SELECT policy_id, count(*) AS n,
  sum((decision = 'auto')::INT) AS autos,
  sum((outcome = 'auto_right')::INT) AS auto_right,
  sum((outcome = 'auto_wrong')::INT) AS auto_wrong,
  sum((outcome = 'auto_wrong' AND auto_effect = 'missed_risk')::INT) AS missed_risk,
  sum((outcome = 'auto_wrong' AND auto_effect = 'false_alarm')::INT) AS false_alarm,
  sum((outcome = 'auto_wrong' AND auto_effect = 'harmless_wrong')::INT) AS harmless_wrong,
  sum((outcome = 'review')::INT) AS reviews,
  sum(model_calls) AS model_calls,
  sum(model_cost) AS model_cost,
  quantile_cont(latency_ms, 0.5) / 1000 AS p50_seconds,
  quantile_cont(latency_ms, 0.95) / 1000 AS p95_seconds
FROM routed GROUP BY policy_id;

-- name: per_policy
-- Everything per 1,000 emails. "Our cost" is what serving the tool costs (model + infra).
-- "Total cost" adds the planner's review time and what wrong dates cost the business.
CREATE OR REPLACE TABLE per_policy AS
SELECT c.policy_id, pol.label, c.n, c.autos::DOUBLE / c.n AS auto_rate, c.auto_right, c.auto_wrong, c.missed_risk,
  c.false_alarm, c.harmless_wrong, c.reviews, c.model_calls::DOUBLE / c.n AS calls_per_email,
  1000 * c.model_cost / c.n AS model_per_1k,
  1000 * (p.infra_per_email + p.infra_per_call * c.model_calls::DOUBLE / c.n) AS infra_per_1k,
  1000 * c.reviews::DOUBLE / c.n * p.review_minutes / 60 * p.planner_hourly AS review_per_1k,
  1000 * (c.missed_risk * p.missed_risk_cost + c.false_alarm * p.false_alarm_minutes / 60 * p.planner_hourly) / c.n AS errors_per_1k,
  1000 * p.manual_minutes / 60 * p.planner_hourly AS today_per_1k,
  CASE WHEN c.autos > 0 THEN c.auto_wrong::DOUBLE / c.autos ELSE 0 END AS wrong_share,
  c.p50_seconds, c.p95_seconds
FROM counts c JOIN pol USING (policy_id) CROSS JOIN p;

-- name: compare
CREATE OR REPLACE TABLE compare AS
SELECT pp.*, model_per_1k + infra_per_1k AS our_cost_per_1k,
  model_per_1k + infra_per_1k + review_per_1k + errors_per_1k AS total_per_1k,
  (today_per_1k - (model_per_1k + infra_per_1k + review_per_1k + errors_per_1k)) / 1000 * p.monthly_emails AS saved_per_month,
  (missed_risk = 0 AND wrong_share <= p.gate_wrong_rate) AS passes_gate
FROM per_policy pp CROSS JOIN p;

-- name: policy_compare
SELECT * FROM compare
ORDER BY CASE policy_id WHEN 'people' THEN 0 WHEN 'all_small' THEN 1 WHEN 'all_mid' THEN 2 WHEN 'all_large' THEN 3
                        WHEN 'cascade' THEN 4 WHEN 'switchboard' THEN 5 ELSE 6 END;

-- name: lanes
-- Your setup, lane by lane.
SELECT * FROM (
SELECT CASE entry WHEN 'guard' THEN 'to a person first' WHEN 'rules' THEN 'portal notices (rules)' ELSE lane END AS lane,
  CASE entry WHEN 'model' THEN lane_tier WHEN 'rules' THEN 'rules' ELSE 'person' END AS first_reader,
  count(*) AS emails,
  avg((decision = 'auto')::INT) AS auto_rate,
  avg((model_calls > 1)::INT) AS escalated,
  sum((outcome = 'auto_wrong')::INT) AS wrong,
  avg(model_cost) AS model_cost_per_email,
  min(difficulty) AS min_score, max(difficulty) AS max_score
FROM routed WHERE policy_id = 'yours'
GROUP BY ALL) l
ORDER BY CASE lane WHEN 'portal notices (rules)' THEN 0 WHEN 'easy' THEN 1 WHEN 'medium' THEN 2 WHEN 'hard' THEN 3 ELSE 4 END;

-- name: margins
-- What each price leaves us, per email, for a few policies. Our cost = model + infra.
SELECT pp.policy_id, pp.label, (pp.model_per_1k + pp.infra_per_1k) / 1000 AS cost_per_email, pl.plan, pl.price,
  1 - (pp.model_per_1k + pp.infra_per_1k) / 1000 / pl.price AS gross_margin
FROM per_policy pp CROSS JOIN p
CROSS JOIN (SELECT 'Basic' AS plan, price_basic AS price, 1 AS o FROM p UNION ALL SELECT 'Standard', price_standard, 2 FROM p
            UNION ALL SELECT 'Volume', price_volume, 3 FROM p) pl
WHERE pp.policy_id IN ('all_small', 'all_large', 'cascade', 'switchboard', 'yours')
ORDER BY CASE pp.policy_id WHEN 'all_small' THEN 1 WHEN 'all_large' THEN 2 WHEN 'cascade' THEN 3 WHEN 'switchboard' THEN 4 ELSE 5 END, pl.o;

-- name: slices
-- Slices for evals: each detected difficulty signal, plus plain English with one PO.
CREATE OR REPLACE TABLE slices AS
SELECT email_id, 'relative date' AS slice FROM features WHERE relative = 1
UNION ALL SELECT email_id, 'not English' FROM features WHERE non_english = 1
UNION ALL SELECT email_id, 'several POs' FROM features WHERE multi_po = 1 AND template = 0
UNION ALL SELECT email_id, 'part of a line' FROM features WHERE partial = 1
UNION ALL SELECT email_id, 'forwarded thread' FROM features WHERE thread = 1
UNION ALL SELECT email_id, 'day/month order' FROM features WHERE ambiguous_date = 1
UNION ALL SELECT email_id, 'plain English, one PO' FROM features WHERE template = 0 AND difficulty <= 1
UNION ALL SELECT email_id, 'portal notice' FROM features WHERE template = 1;

-- name: tier_quality
-- Each model on every email a model could see (no guard), as if it read it alone.
CREATE OR REPLACE TABLE tier_quality AS
WITH x AS (
  SELECT a.tier, a.email_id, a.correct, a.call_cost,
    (a.status IN ('update', 'no_change') AND a.valid = 1 AND (p.grounding = 0 OR a.grounded = 1)
     AND a.confidence >= p.min_conf AND a.effect <> 'right')::INT AS silent
  FROM att a JOIN features f USING (email_id) CROSS JOIN p
  WHERE a.tier <> 'rules' AND coalesce(f.guard, '') = ''),
y AS (SELECT x.*, 'all emails' AS slice FROM x UNION ALL SELECT x.*, s.slice FROM x JOIN slices s USING (email_id))
SELECT tier, slice, count(*) AS n, avg(correct) AS accuracy, avg(silent) AS silent_wrong, avg(call_cost) AS cost_per_call
FROM y GROUP BY tier, slice;

-- name: tier_view
SELECT * FROM tier_quality;

-- name: swap_gate
-- Should the candidate model take over a lane? Judged on the emails that lane gets
-- under your setup. Ships only if: overall accuracy no worse (beyond the allowed drop),
-- no slice in the lane drops more than the allowed amount, and no more silent wrong answers.
CREATE OR REPLACE TABLE swap_gate AS
WITH lane_mail AS (
  SELECT email_id, lane, lane_tier AS incumbent FROM routed
  WHERE policy_id = 'yours' AND entry = 'model' AND lane_tier NOT IN ('person')),
q AS (
  SELECT lm.lane, lm.incumbent, a.tier, a.email_id, a.correct, a.call_cost,
    (a.status IN ('update', 'no_change') AND a.valid = 1 AND (p.grounding = 0 OR a.grounded = 1)
     AND a.confidence >= p.min_conf AND a.effect <> 'right')::INT AS silent
  FROM lane_mail lm CROSS JOIN p JOIN att a ON a.email_id = lm.email_id AND a.tier IN (lm.incumbent, p.candidate_tier)),
overall AS (
  SELECT lane, any_value(incumbent) AS incumbent, count(DISTINCT email_id) AS emails,
    avg(CASE WHEN tier = incumbent THEN correct END) AS inc_accuracy,
    avg(CASE WHEN tier <> incumbent THEN correct END) AS cand_accuracy,
    sum(CASE WHEN tier = incumbent THEN silent END) AS inc_silent,
    sum(CASE WHEN tier <> incumbent THEN silent END) AS cand_silent,
    avg(CASE WHEN tier = incumbent THEN call_cost END) AS inc_cost,
    avg(CASE WHEN tier <> incumbent THEN call_cost END) AS cand_cost
  FROM q GROUP BY lane),
by_slice AS (
  SELECT q.lane, s.slice, count(DISTINCT q.email_id) AS n,
    avg(CASE WHEN tier = incumbent THEN correct END) - avg(CASE WHEN tier <> incumbent THEN correct END) AS drop
  FROM q JOIN slices s USING (email_id) GROUP BY q.lane, s.slice),
worst AS (
  SELECT lane, arg_max(slice, drop) AS worst_slice, max(drop) AS worst_drop
  FROM by_slice WHERE n >= 3 GROUP BY lane)
SELECT o.*, p.candidate_tier AS candidate, w.worst_slice, coalesce(w.worst_drop, 0) AS worst_drop,
  CASE WHEN o.incumbent = p.candidate_tier THEN 'already the candidate'
       WHEN o.cand_accuracy < o.inc_accuracy - p.gate_slice_drop THEN 'does not ship: less accurate overall'
       WHEN coalesce(w.worst_drop, 0) > p.gate_slice_drop THEN 'does not ship: worse on ' || w.worst_slice
       WHEN o.cand_silent > o.inc_silent THEN 'does not ship: more wrong answers get through'
       ELSE 'ships to this lane' END AS verdict
FROM overall o CROSS JOIN p LEFT JOIN worst w USING (lane)
ORDER BY CASE lane WHEN 'easy' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END;

-- name: swap_view
SELECT * FROM swap_gate;
