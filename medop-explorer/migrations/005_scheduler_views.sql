BEGIN;
SET search_path = medop, public;

-- ------------------------------------------------
-- Current active queue (queued + assigned)
-- ------------------------------------------------
CREATE OR REPLACE VIEW medop.v_current_queue AS
SELECT
  rqi.queue_item_id,
  rqi.cluster_id,
  rqi.fairness_bucket::text AS fairness_bucket,
  rqi.queue_state::text AS queue_state,
  rqi.priority_score,
  rqi.score_components,
  rqi.due_at,
  rqi.created_at,
  rqi.last_transition_at,

  pc.canonical_problem_text,
  pc.review_state::text AS cluster_review_state,

  ra.reviewer_id,
  r.display_name AS reviewer_name,
  ra.assigned_at,

  CASE
    WHEN rqi.due_at IS NULL THEN NULL
    WHEN rqi.due_at < NOW() THEN 'overdue'
    WHEN rqi.due_at < NOW() + INTERVAL '24 hours' THEN 'due_soon'
    ELSE 'on_time'
  END AS sla_status,

  (EXTRACT(EPOCH FROM (NOW() - rqi.created_at)) / 3600.0) AS queue_age_hours

FROM medop.review_queue_item rqi
JOIN medop.problem_cluster pc ON rqi.cluster_id = pc.cluster_id
LEFT JOIN medop.review_assignment ra
  ON rqi.queue_item_id = ra.queue_item_id
  AND ra.completed_at IS NULL
  AND ra.unassigned_at IS NULL
LEFT JOIN medop.reviewer r ON ra.reviewer_id = r.reviewer_id
WHERE rqi.queue_state IN ('queued','assigned');

-- ------------------------------------------------
-- Bucket backlog
-- ------------------------------------------------
CREATE OR REPLACE VIEW medop.v_bucket_backlog AS
SELECT
  pc.fairness_bucket::text AS fairness_bucket,
  COUNT(*) FILTER (WHERE pc.review_state='draft_auto') AS draft_auto_count,
  COUNT(*) FILTER (WHERE pc.review_state='needs_review') AS needs_review_count,
  COUNT(*) FILTER (
    WHERE EXISTS (
      SELECT 1 FROM medop.review_queue_item rqi
      WHERE rqi.cluster_id = pc.cluster_id
        AND rqi.queue_state IN ('queued','assigned')
    )
  ) AS in_queue_count
FROM medop.problem_cluster pc
GROUP BY pc.fairness_bucket;

-- ------------------------------------------------
-- SLA breaches
-- ------------------------------------------------
CREATE OR REPLACE VIEW medop.v_sla_breaches AS
SELECT
  rqi.queue_item_id,
  rqi.cluster_id,
  rqi.fairness_bucket::text AS fairness_bucket,
  rqi.queue_state::text AS queue_state,
  rqi.due_at,
  rqi.created_at,
  pc.canonical_problem_text,
  ra.reviewer_id,
  r.display_name AS reviewer_name,
  (EXTRACT(EPOCH FROM (NOW() - rqi.due_at)) / 3600.0) AS hours_overdue
FROM medop.review_queue_item rqi
JOIN medop.problem_cluster pc ON rqi.cluster_id = pc.cluster_id
LEFT JOIN medop.review_assignment ra
  ON rqi.queue_item_id = ra.queue_item_id
  AND ra.completed_at IS NULL
  AND ra.unassigned_at IS NULL
LEFT JOIN medop.reviewer r ON ra.reviewer_id = r.reviewer_id
WHERE rqi.due_at IS NOT NULL
  AND rqi.due_at < NOW()
  AND rqi.queue_state IN ('queued','assigned');

-- ------------------------------------------------
-- Reviewer workload
-- ------------------------------------------------
CREATE OR REPLACE VIEW medop.v_reviewer_workload AS
SELECT
  r.reviewer_id,
  r.display_name,
  COUNT(*) FILTER (WHERE ra.completed_at IS NULL AND ra.unassigned_at IS NULL) AS active_assignments,
  COUNT(*) FILTER (WHERE ra.completed_at::date = CURRENT_DATE) AS completed_today,
  COUNT(*) FILTER (WHERE ra.completed_at >= date_trunc('week', CURRENT_DATE)) AS completed_this_week,
  AVG(EXTRACT(EPOCH FROM (ra.completed_at - ra.assigned_at)) / 3600.0)
    FILTER (WHERE ra.completed_at IS NOT NULL AND ra.completed_at >= NOW() - INTERVAL '30 days')
    AS avg_completion_hours_30d
FROM medop.reviewer r
LEFT JOIN medop.review_assignment ra ON r.reviewer_id = ra.reviewer_id
WHERE r.active = true
GROUP BY r.reviewer_id, r.display_name;

COMMIT;
