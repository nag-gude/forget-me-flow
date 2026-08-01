-- sequence 1 delete_row
DELETE FROM customer WHERE customer_id = $subject_id;

-- sequence 2 delete_row
DELETE FROM orders WHERE customer_id = $subject_id;

-- sequence 3 delete_row
DELETE FROM ml_customer_features WHERE customer_id = $subject_id;

-- sequence 4 regenerate_derivative
DELETE FROM customer_order_stats WHERE customer_id = $subject_id;
-- regenerate remaining rollups from upstream sources as needed;

-- sequence 5 invalidate_extract
INSERT INTO bi_extract_state(dashboard_key, status, note) VALUES ('customer_ltv_overview', 'invalidated', 'Subject remediation — local fixture flag only');
