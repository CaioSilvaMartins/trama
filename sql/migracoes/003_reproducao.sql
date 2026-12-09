CREATE TABLE reproducao (
    id INT AUTO_INCREMENT PRIMARY KEY,
    id_cliente INT NOT NULL,
    FOREIGN KEY (id_cliente) REFERENCES cliente (id),
    id_filme INT NOT NULL,
    FOREIGN KEY (id_filme) REFERENCES filme (id),
    id_pais INT NOT NULL,
    FOREIGN KEY (id_pais) REFERENCES pais (id),
    chave_inicio CHAR(64) NOT NULL UNIQUE,
    acesso_hash CHAR(64) NOT NULL,
    midia_hash CHAR(64) NOT NULL,
    midia_expira_em DATETIME(6) NOT NULL,
    iniciada_em DATETIME(6) NOT NULL,
    ultima_interacao_em DATETIME(6) NOT NULL,
    encerrada_em DATETIME(6) NULL,
    ultima_sequencia INT NOT NULL DEFAULT 0 CHECK (ultima_sequencia >= 0),
    ultima_posicao_ms INT NOT NULL CHECK (ultima_posicao_ms >= 0)
) ENGINE=InnoDB;

CREATE TABLE progresso_reproducao (
    id_cliente INT NOT NULL,
    FOREIGN KEY (id_cliente) REFERENCES cliente (id),
    id_filme INT NOT NULL,
    FOREIGN KEY (id_filme) REFERENCES filme (id),
    id_reproducao INT NOT NULL,
    FOREIGN KEY (id_reproducao) REFERENCES reproducao (id),
    posicao_ms INT NOT NULL CHECK (posicao_ms >= 0),
    PRIMARY KEY (id_cliente, id_filme)
) ENGINE=InnoDB;
