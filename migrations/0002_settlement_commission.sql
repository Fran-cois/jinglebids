ALTER TABLE settlements
ADD COLUMN platform_fee_bps INTEGER CHECK (platform_fee_bps BETWEEN 0 AND 10000);
