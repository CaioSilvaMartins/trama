"""Aplica o esquema original e as migrações na conexão MySQL selecionada."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from getpass import getpass
from hashlib import sha256
import os
from pathlib import Path
import re

import mysql.connector

from .esquema_mysql import (
    ASSINATURAS, BASE, CONTAS, COLUNAS_HISTORICO, CRIAR_HISTORICO, HISTORICO, RECENCIA_PROGRESSO, REPRODUCAO,
)


class ErroMigracao(RuntimeError):
    """A migração foi interrompida e precisa de revisão."""


SQL = Path(__file__).resolve().parents[1] / "sql"
VERSOES = (
    (0, SQL / "criacao.sql", BASE),
    (1, SQL / "migracoes" / "001_contas.sql", CONTAS),
    (2, SQL / "migracoes" / "002_vigencia_assinaturas.sql", ASSINATURAS),
    (3, SQL / "migracoes" / "003_reproducao.sql", REPRODUCAO),
    (4, SQL / "migracoes" / "004_recencia_progresso.sql", RECENCIA_PROGRESSO),
)


@dataclass(frozen=True)
class Migracao:
    versao: int
    tabelas: dict
    comandos: tuple[str, ...]
    checksum: str


def ler_comandos(caminho):
    """Lê estes DDLs simples, que contêm um comando terminado em ';' por bloco."""
    texto = caminho.read_text(encoding="utf-8")
    sql = re.sub(r"^\s*--[^\n]*", "", texto, flags=re.MULTILINE)
    return tuple(comando.strip() for comando in sql.split(";") if comando.strip())


def _migracoes():
    for versao, caminho, tabelas in VERSOES:
        comandos = ler_comandos(caminho)
        if versao == 0:
            if comandos[:2] != ("CREATE DATABASE sistema_streaming", "USE sistema_streaming"):
                raise ErroMigracao("Cabeçalho inesperado em sql/criacao.sql.")
            comandos = comandos[2:]
        ddl = comandos
        if tabelas is ASSINATURAS:
            padrao = r"ALTER TABLE ([a-z_]+)\s+MODIFY COLUMN "
        elif tabelas is RECENCIA_PROGRESSO:
            if len(comandos) != 2 or not comandos[1].startswith("UPDATE progresso_reproducao "):
                raise ErroMigracao("Preenchimento inesperado na migração 004.")
            padrao = r"ALTER TABLE ([a-z_]+)\s+ADD COLUMN "
            ddl = comandos[:1]
        else:
            padrao = r"CREATE TABLE ([a-z_]+)\s*\("
        nomes = []
        for comando in ddl:
            inicio = re.match(padrao, comando)
            if not inicio:
                raise ErroMigracao(f"Comando inesperado na migração {versao:03d}.")
            nomes.append(inicio.group(1))
        if nomes != list(tabelas):
            raise ErroMigracao(f"Conjunto ou ordem de tabelas inesperado na versão {versao:03d}.")
        checksum = sha256(caminho.read_text(encoding="utf-8").encode()).hexdigest()
        yield Migracao(versao, tabelas, comandos, checksum)


def _consultar(cursor, sql, *parametros):
    cursor.execute(sql, parametros)
    return cursor.fetchall()


def _exigir(condicao, mensagem):
    if not condicao:
        raise ErroMigracao(mensagem)


def _inventario(cursor):
    return {
        nome: (tipo, engine, collation)
        for nome, tipo, engine, collation in _consultar(cursor, """
            SELECT TABLE_NAME, TABLE_TYPE, ENGINE, TABLE_COLLATION
            FROM information_schema.TABLES
            WHERE TABLE_SCHEMA = DATABASE()
        """)
    }


def _validar_colunas(cursor, nome, tabela, collation):
    encontradas = _consultar(cursor, """
        SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, EXTRA, COLLATION_NAME
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s
        ORDER BY ORDINAL_POSITION
    """, nome)
    esperadas = [
        (chave, coluna.tipo, "YES" if coluna.nula else "NO", coluna.padrao, coluna.extra,
         collation if coluna.tipo.startswith(("char(", "varchar(", "enum(")) else None)
        for chave, coluna in tabela.colunas.items()
    ]
    # MySQL antigo pode informar a largura de exibição de INT e a variante com parênteses.
    normalizadas = [
        (chave, "int" if tipo == "int(11)" else tipo, nula,
         "CURRENT_TIMESTAMP" if padrao in ("current_timestamp()", "CURRENT_TIMESTAMP()") else padrao,
         extra, comparacao)
        for chave, tipo, nula, padrao, extra, comparacao in encontradas
    ]
    _exigir(normalizadas == esperadas, f"Estrutura divergente em {nome}: colunas ou valores padrão.")


def _validar_indices(cursor, nome, tabela):
    grupos = defaultdict(list)
    for indice, nao_unico, coluna, prefixo, ordem, tipo, visivel in _consultar(cursor, """
        SELECT INDEX_NAME, NON_UNIQUE, COLUMN_NAME, SUB_PART, COLLATION, INDEX_TYPE, IS_VISIBLE
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s
        ORDER BY INDEX_NAME, SEQ_IN_INDEX
    """, nome):
        _exigir(
            coluna and prefixo is None and ordem == "A" and tipo == "BTREE" and visivel == "YES",
            f"Estrutura divergente em {nome}: índice {indice}.",
        )
        classe = "primaria" if indice == "PRIMARY" else "indice" if nao_unico else "unica"
        grupos[(indice, classe)].append(coluna)
    encontradas = Counter((classe, tuple(colunas)) for (_, classe), colunas in grupos.items())
    esperadas = Counter([("primaria", tabela.primaria)])
    esperadas.update(("unica", (coluna,)) for coluna in tabela.unicas)
    for coluna in tabela.referencias.keys() - set(tabela.unicas) - {tabela.primaria[0]}:
        esperadas[("indice", (coluna,))] += 1
    _exigir(encontradas == esperadas, f"Estrutura divergente em {nome}: chaves ou índices.")


def _coluna_referenciada(destino):
    return "id_cliente" if destino == "conta_acesso" else "id"


def _validar_referencias(cursor, nome, tabela):
    encontradas = _consultar(cursor, """
        SELECT k.COLUMN_NAME, k.REFERENCED_TABLE_NAME, k.REFERENCED_COLUMN_NAME,
               k.REFERENCED_TABLE_SCHEMA = DATABASE(), r.UPDATE_RULE, r.DELETE_RULE
        FROM information_schema.KEY_COLUMN_USAGE k
        JOIN information_schema.REFERENTIAL_CONSTRAINTS r
          ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA AND r.TABLE_NAME = k.TABLE_NAME
         AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
        WHERE k.TABLE_SCHEMA = DATABASE() AND k.TABLE_NAME = %s
          AND k.REFERENCED_TABLE_NAME IS NOT NULL
    """, nome)
    normalizadas = Counter(
        (coluna, destino, chave, mesmo_banco,
         "NO ACTION" if atualizar == "RESTRICT" else atualizar,
         "NO ACTION" if apagar == "RESTRICT" else apagar)
        for coluna, destino, chave, mesmo_banco, atualizar, apagar in encontradas
    )
    esperadas = Counter(
        (coluna, destino, _coluna_referenciada(destino), 1, "NO ACTION",
         "CASCADE" if tabela.cascade else "NO ACTION")
        for coluna, destino in tabela.referencias.items()
    )
    _exigir(normalizadas == esperadas, f"Estrutura divergente em {nome}: chaves estrangeiras.")


def _check_normalizado(expressao):
    # CHECK_CLAUSE pode devolver literais como _utf8mb4\'SD\'.
    expressao = re.sub(r"_utf8mb4\\?'([^'\\]*)\\?'", r"'\1'", expressao)
    return tuple(
        trecho if posicao % 2 else re.sub(r"[\s\x60()]", "", trecho).lower()
        for posicao, trecho in enumerate(expressao.split("'"))
    )


def _validar_checks(cursor, nome, tabela):
    encontradas = _consultar(cursor, """
        SELECT c.CHECK_CLAUSE, t.ENFORCED
        FROM information_schema.TABLE_CONSTRAINTS t
        JOIN information_schema.CHECK_CONSTRAINTS c
          ON c.CONSTRAINT_SCHEMA = t.CONSTRAINT_SCHEMA AND c.CONSTRAINT_NAME = t.CONSTRAINT_NAME
        WHERE t.TABLE_SCHEMA = DATABASE() AND t.TABLE_NAME = %s AND t.CONSTRAINT_TYPE = 'CHECK'
    """, nome)
    verificacoes = Counter((_check_normalizado(clausula), enforced) for clausula, enforced in encontradas)
    esperadas = Counter((_check_normalizado(clausula), "YES") for clausula in tabela.checks)
    _exigir(verificacoes == esperadas, f"Estrutura divergente em {nome}: restrições CHECK.")


def _validar_tabelas(cursor, inventario, collation, tabelas):
    for nome, tabela in tabelas.items():
        _exigir(
            inventario.get(nome) == ("BASE TABLE", "InnoDB", collation),
            f"Estrutura divergente em {nome}: tipo de tabela, engine ou collation.",
        )
        _validar_colunas(cursor, nome, tabela, collation)
        _validar_indices(cursor, nome, tabela)
        _validar_referencias(cursor, nome, tabela)
        _validar_checks(cursor, nome, tabela)


def _validar_referencias_existentes(cursor, tabelas):
    # Uma FK criada ou preenchida com FOREIGN_KEY_CHECKS=0 pode conter órfãos.
    for nome, tabela in tabelas.items():
        for coluna, destino in tabela.referencias.items():
            chave = _coluna_referenciada(destino)
            cursor.execute(f"""
                SELECT EXISTS (
                    SELECT 1 FROM {nome} origem LEFT JOIN {destino} alvo ON alvo.{chave} = origem.{coluna}
                    WHERE alvo.{chave} IS NULL
                )
            """)
            _exigir(not cursor.fetchone()[0], f"Referência sem destino em {nome}.{coluna}.")


def _examinar(cursor, collation, migracoes):
    inventario = _inventario(cursor)
    conhecidas = {HISTORICO}
    presentes = set()
    colunas_precisas, = _consultar(cursor, """
        SELECT COUNT(*) FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'assinatura'
          AND COLUMN_NAME IN ('data_inicio', 'data_termino') AND COLUMN_TYPE = 'datetime(6)'
    """)
    quantidade_precisa, = colunas_precisas
    _exigir(quantidade_precisa != 1, "Versão 002 parcial. Apenas uma coluna da vigência tem precisão de microssegundos.")
    tem_recencia, = _consultar(cursor, """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'progresso_reproducao'
              AND COLUMN_NAME = 'atualizado_em'
        )
    """)[0]
    for migracao in migracoes:
        conhecidas.update(migracao.tabelas)
        if migracao.tabelas is ASSINATURAS:
            if quantidade_precisa == 2:
                _exigir(len(presentes) == migracao.versao, "Falta a versão anterior à 002.")
                presentes.add(migracao.versao)
            continue
        if migracao.tabelas is RECENCIA_PROGRESSO:
            if tem_recencia:
                _exigir(len(presentes) == migracao.versao, "Falta a versão anterior à 004.")
                presentes.add(migracao.versao)
            continue
        encontradas = inventario.keys() & migracao.tabelas.keys()
        if encontradas:
            faltam = migracao.tabelas.keys() - encontradas
            _exigir(
                not faltam,
                f"Versão {migracao.versao:03d} parcial. Tabelas ausentes: {', '.join(sorted(faltam))}.",
            )
            _exigir(
                len(presentes) == migracao.versao,
                f"Falta a versão anterior à {migracao.versao:03d}.",
            )
            tabelas = migracao.tabelas
            if tabelas is BASE and quantidade_precisa == 2:
                tabelas = {**BASE, **ASSINATURAS}
            if tabelas is REPRODUCAO and tem_recencia:
                tabelas = {**REPRODUCAO, **RECENCIA_PROGRESSO}
            _validar_tabelas(cursor, inventario, collation, tabelas)
            presentes.add(migracao.versao)
    extras = inventario.keys() - conhecidas
    _exigir(not extras, f"Tabelas ou visões inesperadas: {', '.join(sorted(extras))}.")
    gatilhos = _consultar(cursor, """
        SELECT TRIGGER_NAME FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE()
    """)
    _exigir(not gatilhos, "O esquema contém gatilhos fora das migrações conhecidas.")

    registradas = set()
    if HISTORICO in inventario:
        _validar_tabelas(cursor, inventario, collation, {HISTORICO: COLUNAS_HISTORICO})
        for versao, checksum, estado in _consultar(
            cursor, f"SELECT versao, checksum, estado FROM {HISTORICO} ORDER BY versao"
        ):
            _exigir(
                versao == len(registradas) and 0 <= versao < len(migracoes),
                f"Versão inesperada no histórico: {versao}.",
            )
            _exigir(checksum == migracoes[versao].checksum, f"Checksum divergente na versão {versao:03d}.")
            _exigir(
                estado == "aplicada",
                f"Migração {versao:03d} interrompida. Revise o estado do DDL antes de intervir no histórico.",
            )
            _exigir(versao in presentes, f"Falta a estrutura da versão registrada {versao:03d}.")
            registradas.add(versao)
    for migracao in migracoes:
        if migracao.versao in presentes - registradas:
            _validar_referencias_existentes(cursor, migracao.tabelas)
    return presentes, registradas, HISTORICO in inventario


def _registrar(cursor, migracao, estado):
    cursor.execute(
        f"INSERT INTO {HISTORICO} (versao, checksum, estado) VALUES (%s, %s, %s)",
        (migracao.versao, migracao.checksum, estado),
    )


def migrar(conexao):
    """Executa migrações numa conexão exclusiva, ociosa e com banco já selecionado."""
    _exigir(not conexao.in_transaction, "Use uma conexão sem transação ativa.")
    migracoes = tuple(_migracoes())
    with conexao.cursor() as cursor:
        cursor.execute("""
            SELECT DATABASE(), @@collation_database, @@default_storage_engine,
                   @@foreign_key_checks, CONCAT('sstr:', SHA2(LOWER(DATABASE()), 224))
        """)
        banco, collation, engine, verificar_fk, trava = cursor.fetchone()
        _exigir(banco, "Selecione o banco antes de migrar.")
        _exigir(
            collation.startswith("utf8mb4_") and collation.endswith("_ci"),
            "O banco precisa usar utf8mb4 com collation que ignore maiúsculas/minúsculas.",
        )
        _exigir(engine == "InnoDB" and verificar_fk, "Use InnoDB e FOREIGN_KEY_CHECKS=1 na sessão.")
        cursor.execute("SELECT GET_LOCK(%s, 10)", (trava,))
        _exigir(cursor.fetchone()[0] == 1, "Não foi possível obter a trava de migrações do banco.")
        try:
            presentes, registradas, tem_historico = _examinar(cursor, collation, migracoes)
            if not tem_historico:
                cursor.execute(CRIAR_HISTORICO)
            relatorio = {}
            for migracao in migracoes:
                versao = migracao.versao
                if versao in registradas:
                    relatorio[versao] = "verificada"
                elif versao in presentes:
                    if migracao.tabelas is RECENCIA_PROGRESSO:
                        cursor.execute(migracao.comandos[1])
                    _registrar(cursor, migracao, "aplicada")
                    conexao.commit()
                    relatorio[versao] = "reconhecida"
                else:
                    # DDL MySQL faz commits implícitos. O registro sobrevive a qualquer falha.
                    _registrar(cursor, migracao, "aplicando")
                    conexao.commit()
                    try:
                        for comando in migracao.comandos:
                            cursor.execute(comando)
                        _validar_tabelas(cursor, _inventario(cursor), collation, migracao.tabelas)
                    except mysql.connector.Error as erro:
                        raise ErroMigracao(
                            f"Migração {versao:03d} interrompida (MySQL {erro.errno}). Revise o DDL existente."
                        ) from erro
                    cursor.execute(f"UPDATE {HISTORICO} SET estado = 'aplicada' WHERE versao = %s", (versao,))
                    conexao.commit()
                    relatorio[versao] = "aplicada"
            return relatorio
        finally:
            if conexao.is_connected():
                conexao.rollback()
                cursor.execute("DO RELEASE_LOCK(%s)", (trava,))


def main():
    parser = argparse.ArgumentParser(
        description="Aplica as migrações ao banco selecionado por MYSQL_DATABASE e outras variáveis MYSQL_*."
    )
    parser.parse_args()
    senha = os.getenv("MYSQL_PASSWORD")
    if senha is None:
        senha = getpass("Senha MySQL: ")
    try:
        with mysql.connector.connect(
            host=os.getenv("MYSQL_HOST", "127.0.0.1"),
            port=int(os.getenv("MYSQL_PORT", "3306")),
            user=os.getenv("MYSQL_USER", "root"),
            password=senha,
            database=os.getenv("MYSQL_DATABASE", "sistema_streaming"),
            connection_timeout=5,
        ) as conexao:
            relatorio = migrar(conexao)
    except ErroMigracao as erro:
        parser.exit(1, f"{erro}\n")
    except mysql.connector.Error as erro:
        parser.exit(1, f"Falha MySQL ({erro.errno}). Confira a conexão, o banco e as permissões.\n")
    except ValueError:
        parser.exit(1, "MYSQL_PORT precisa ser um número inteiro.\n")
    for versao, estado in relatorio.items():
        print(f"{versao:03d} {estado}")


if __name__ == "__main__":
    main()
