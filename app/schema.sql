-- Єдине джерело правди: журнал подій.
CREATE TABLE IF NOT EXISTS events (
    id               text PRIMARY KEY,          -- дедуплікація повторних доставок
    type             text        NOT NULL,
    created_at       timestamptz NOT NULL,
    received_at      timestamptz NOT NULL DEFAULT now(),
    account_id       text,
    authorization_id text,
    refund_id        text,
    amount           numeric(17, 2),
    currency         text,
    merchant         text,
    payload          jsonb       NOT NULL       -- подія повністю
);

CREATE INDEX IF NOT EXISTS events_account_idx ON events (account_id);

-- Кожен крок авторизації і кожне повернення враховуються один раз
CREATE UNIQUE INDEX IF NOT EXISTS events_auth_step_uniq
    ON events (authorization_id, type)
    WHERE type IN ('authorization.created',
                   'authorization.captured',
                   'authorization.reversed');

CREATE UNIQUE INDEX IF NOT EXISTS events_refund_uniq
    ON events (refund_id) WHERE type = 'refund.created';

-- Поточний стан авторизацій. Не залежить від порядку подій.
CREATE OR REPLACE VIEW authorizations AS
SELECT
    account_id,
    authorization_id,
    max(merchant) FILTER (WHERE type = 'authorization.created') AS merchant,
    max(currency) FILTER (WHERE type = 'authorization.created') AS currency,
    max(created_at) FILTER (WHERE type = 'authorization.created') AS created_at,
    max(amount) FILTER (WHERE type = 'authorization.created') AS authorized_amount,
    CASE
        WHEN bool_or(type = 'authorization.captured') THEN 'captured'
        WHEN bool_or(type = 'authorization.reversed') THEN 'reversed'
        ELSE 'pending'
    END AS status,
    coalesce(max(amount) FILTER (WHERE type = 'authorization.captured'), 0)
        AS captured_amount,
    -- повернення враховуємо лише тоді, коли вже відоме списання
    CASE
        WHEN bool_or(type = 'authorization.captured')
        THEN coalesce(sum(amount) FILTER (WHERE type = 'refund.created'), 0)
        ELSE 0
    END AS refunded_amount
FROM events
WHERE authorization_id IS NOT NULL
GROUP BY account_id, authorization_id;
