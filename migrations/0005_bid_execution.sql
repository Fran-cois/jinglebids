ALTER TABLE bids ADD COLUMN code TEXT;
ALTER TABLE bids ADD COLUMN execution_cost_micros INTEGER CHECK (execution_cost_micros >= 0);
ALTER TABLE bids ADD COLUMN execution_time_ms INTEGER CHECK (execution_time_ms >= 1);
