ALTER TABLE progresso_reproducao ADD COLUMN atualizado_em DATETIME(6) NULL;

-- A migração 003 só conserva o último horário de interação da sessão associada.
UPDATE progresso_reproducao p
JOIN reproducao r ON r.id = p.id_reproducao
SET p.atualizado_em = r.ultima_interacao_em
WHERE p.atualizado_em IS NULL AND p.posicao_ms > 0;
