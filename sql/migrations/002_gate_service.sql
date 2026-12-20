-- Перевести отдельный турникет в ремонт можно без закрытия всего подъёмника.
-- Все ранее установленные устройства остаются в работе.
ALTER TABLE turnstiles ADD COLUMN in_service boolean;
UPDATE turnstiles SET in_service = true WHERE in_service IS NULL;
ALTER TABLE turnstiles ALTER COLUMN in_service SET DEFAULT true,
                       ALTER COLUMN in_service SET NOT NULL;
