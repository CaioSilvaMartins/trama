-- As datas legadas passam a representar meia-noite UTC, com os mesmos IDs.
ALTER TABLE assinatura
    MODIFY COLUMN data_inicio DATETIME(6) NOT NULL,
    MODIFY COLUMN data_termino DATETIME(6) NULL;
