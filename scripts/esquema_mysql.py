"""Estruturas esperadas para a criação original e as migrações."""

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Coluna:
    tipo: str
    nula: bool = False
    padrao: str | None = None
    extra: str = ""


@dataclass(frozen=True)
class Tabela:
    colunas: dict[str, Coluna]
    primaria: tuple[str, ...] = ("id",)
    unicas: tuple[str, ...] = ()
    referencias: dict[str, str] = field(default_factory=dict)
    cascade: bool = False
    checks: tuple[str, ...] = ()


ID = Coluna("int", extra="auto_increment")
INTEIRO = Coluna("int")
DATA = Coluna("date")
INSTANTE = Coluna("datetime")
TOKEN = Coluna("char(64)")
QUALIDADE = Coluna("varchar(7)")
QUALIDADES = "IN ('SD', 'HD', 'FULL_HD', '4K')"

BASE = {
    "pais": Tabela(
        {"id": ID, "codigo": Coluna("char(2)"), "nome": Coluna("varchar(100)")},
        unicas=("codigo",),
    ),
    "cliente": Tabela(
        {
            "id": ID,
            "id_pais": INTEIRO,
            "nome_completo": Coluna("varchar(150)"),
            "data_nascimento": DATA,
            "data_cadastro": DATA,
            "email": Coluna("varchar(254)"),
        },
        unicas=("email",),
        referencias={"id_pais": "pais"},
    ),
    "filme": Tabela(
        {
            "id": ID,
            "titulo": Coluna("varchar(50)"),
            "classificacao_indicativa": INTEIRO,
            "idioma_original": Coluna("varchar(50)"),
            "produtora": Coluna("varchar(50)"),
            "duracao": INTEIRO,
            "sinopse": Coluna("varchar(250)"),
            "ano_lancamento": INTEIRO,
        },
        checks=("duracao > 0",),
    ),
    "sessao": Tabela(
        {
            "id": ID,
            "id_cliente": INTEIRO,
            "id_filme": INTEIRO,
            "data": DATA,
            "hora_inicio": Coluna("time"),
            "duracao": INTEIRO,
            "dispositivo": Coluna("varchar(50)"),
            "qualidade_usada": QUALIDADE,
        },
        referencias={"id_cliente": "cliente", "id_filme": "filme"},
        checks=("duracao > 0", f"qualidade_usada {QUALIDADES}"),
    ),
    "plano": Tabela(
        {
            "id": ID,
            "nome": Coluna("varchar(100)"),
            "valor_mensal": Coluna("decimal(10,2)"),
            "quantidade_dispositivos": INTEIRO,
            "qualidade_maxima": QUALIDADE,
        },
        checks=("valor_mensal > 0", "quantidade_dispositivos > 0", f"qualidade_maxima {QUALIDADES}"),
    ),
    "assinatura": Tabela(
        {
            "id": ID,
            "id_plano": INTEIRO,
            "id_cliente": INTEIRO,
            "data_inicio": DATA,
            "data_termino": Coluna("date", nula=True),
        },
        referencias={"id_plano": "plano", "id_cliente": "cliente"},
        checks=("data_termino IS NULL OR data_termino > data_inicio",),
    ),
    "genero": Tabela({"id": ID, "tipo": Coluna("varchar(100)")}),
    "filme_genero": Tabela(
        {"id_filme": INTEIRO, "id_genero": INTEIRO},
        primaria=("id_filme", "id_genero"),
        referencias={"id_filme": "filme", "id_genero": "genero"},
    ),
    "filme_pais": Tabela(
        {"id_filme": INTEIRO, "id_pais": INTEIRO},
        primaria=("id_filme", "id_pais"),
        referencias={"id_filme": "filme", "id_pais": "pais"},
    ),
    "avalia": Tabela(
        {"id_cliente": INTEIRO, "id_filme": INTEIRO, "data": DATA, "nota": INTEIRO},
        primaria=("id_cliente", "id_filme"),
        referencias={"id_cliente": "cliente", "id_filme": "filme"},
        checks=("nota BETWEEN 1 AND 5",),
    ),
    "favorita": Tabela(
        {"id_cliente": INTEIRO, "id_filme": INTEIRO, "data": DATA},
        primaria=("id_cliente", "id_filme"),
        referencias={"id_cliente": "cliente", "id_filme": "filme"},
    ),
}

CONTAS = {
    "conta_acesso": Tabela(
        {
            "id_cliente": INTEIRO,
            "senha_hash": Coluna("varchar(255)"),
            "perfil": Coluna("enum('cliente','administrador')", padrao="cliente"),
        },
        primaria=("id_cliente",),
        referencias={"id_cliente": "cliente"},
    ),
    "sessao_acesso": Tabela(
        {
            "token_hash": TOKEN,
            "id_cliente": INTEIRO,
            "expira_em": INSTANTE,
            "criado_em": Coluna(
                "datetime", padrao="CURRENT_TIMESTAMP", extra="DEFAULT_GENERATED"
            ),
        },
        primaria=("token_hash",),
        referencias={"id_cliente": "conta_acesso"},
        cascade=True,
    ),
    "recuperacao_acesso": Tabela(
        {"token_hash": TOKEN, "id_cliente": INTEIRO, "expira_em": INSTANTE},
        primaria=("token_hash",),
        referencias={"id_cliente": "conta_acesso"},
        cascade=True,
    ),
}

ASSINATURAS = {
    "assinatura": replace(
        BASE["assinatura"],
        colunas={
            **BASE["assinatura"].colunas,
            "data_inicio": Coluna("datetime(6)"),
            "data_termino": Coluna("datetime(6)", nula=True),
        },
    ),
}

REPRODUCAO = {
    "reproducao": Tabela(
        {
            "id": ID,
            "id_cliente": INTEIRO,
            "id_filme": INTEIRO,
            "id_pais": INTEIRO,
            "chave_inicio": TOKEN,
            "acesso_hash": TOKEN,
            "midia_hash": TOKEN,
            "midia_expira_em": Coluna("datetime(6)"),
            "iniciada_em": Coluna("datetime(6)"),
            "ultima_interacao_em": Coluna("datetime(6)"),
            "encerrada_em": Coluna("datetime(6)", nula=True),
            "ultima_sequencia": Coluna("int", padrao="0"),
            "ultima_posicao_ms": INTEIRO,
        },
        unicas=("chave_inicio",),
        referencias={"id_cliente": "cliente", "id_filme": "filme", "id_pais": "pais"},
        checks=("ultima_sequencia >= 0", "ultima_posicao_ms >= 0"),
    ),
    "progresso_reproducao": Tabela(
        {
            "id_cliente": INTEIRO,
            "id_filme": INTEIRO,
            "id_reproducao": INTEIRO,
            "posicao_ms": INTEIRO,
        },
        primaria=("id_cliente", "id_filme"),
        referencias={"id_cliente": "cliente", "id_filme": "filme", "id_reproducao": "reproducao"},
        checks=("posicao_ms >= 0",),
    ),
}

RECENCIA_PROGRESSO = {
    "progresso_reproducao": replace(
        REPRODUCAO["progresso_reproducao"],
        colunas={
            **REPRODUCAO["progresso_reproducao"].colunas,
            "atualizado_em": Coluna("datetime(6)", nula=True),
        },
    ),
}

HISTORICO = "migracao_esquema"
COLUNAS_HISTORICO = Tabela(
    {
        "versao": INTEIRO,
        "checksum": Coluna("char(64)"),
        "estado": Coluna("enum('aplicando','aplicada')"),
    },
    primaria=("versao",),
)

CRIAR_HISTORICO = """
CREATE TABLE migracao_esquema (
    versao INT NOT NULL PRIMARY KEY,
    checksum CHAR(64) NOT NULL,
    estado ENUM('aplicando', 'aplicada') NOT NULL
) ENGINE=InnoDB
"""
