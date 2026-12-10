from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
import unittest
from unittest.mock import patch

import mysql.connector

from mysql_isolado import banco_isolado, consultar, executar, integracao_habilitada
from scripts.esquema_mysql import BASE, CONTAS, HISTORICO, REPRODUCAO
from scripts.migrar_mysql import ErroMigracao, SQL, VERSOES, ler_comandos, migrar


DDL_BASE = ler_comandos(SQL / "criacao.sql")[2:]
DDL_CONTAS = ler_comandos(SQL / "migracoes" / "001_contas.sql")
DDL_ASSINATURAS = ler_comandos(SQL / "migracoes" / "002_vigencia_assinaturas.sql")


def tabelas(conexao):
    return {nome for nome, in consultar(conexao, "SHOW TABLES")}


def preencher_base(conexao):
    executar(
        conexao,
        "INSERT INTO pais VALUES (13, 'BR', 'Brasil')",
        "INSERT INTO cliente VALUES (27, 13, 'Cliente sintético', '1990-08-09', '2026-01-01', 'demo@exemplo.invalid')",
        "INSERT INTO filme VALUES (53, 'Filme teste', 0, 'Português', 'Estúdio', 120, 'Sinopse', 2025)",
        "INSERT INTO genero VALUES (64, 'Documentário')",
        "INSERT INTO plano VALUES (72, 'Plano teste', 20.00, 2, 'HD')",
        "INSERT INTO assinatura VALUES (84, 72, 27, '2026-01-01', NULL)",
        "INSERT INTO filme_genero VALUES (53, 64)",
        "INSERT INTO filme_pais VALUES (53, 13)",
        "INSERT INTO sessao VALUES (91, 27, 53, '2026-01-02', '12:13:14', 90, 'TV', 'HD')",
        "INSERT INTO avalia VALUES (27, 53, '2026-01-02', 5)",
        "INSERT INTO favorita VALUES (27, 53, '2026-01-03')",
    )


@unittest.skipUnless(integracao_habilitada(), "Requer MYSQL_INTEGRACAO=1 e um MySQL 8.0 de teste.")
class MigracoesMySQL(unittest.TestCase):
    def setUp(self):
        configuracao = self.enterContext(banco_isolado())
        self.configuracao = configuracao
        self.conexao = self.enterContext(mysql.connector.connect(**configuracao))

    def test_banco_vazio_e_reexecucoes_concorrentes(self):
        inicio = Barrier(2, timeout=10)

        def executar_migracoes():
            with mysql.connector.connect(**self.configuracao) as conexao:
                inicio.wait()
                return migrar(conexao)

        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(executor.map(lambda _: executar_migracoes(), range(2)))
        self.assertCountEqual(resultados, [
            {0: "aplicada", 1: "aplicada", 2: "aplicada", 3: "aplicada", 4: "aplicada"},
            {0: "verificada", 1: "verificada", 2: "verificada", 3: "verificada", 4: "verificada"},
        ])
        self.assertEqual(tabelas(self.conexao), BASE.keys() | CONTAS.keys() | REPRODUCAO.keys() | {HISTORICO})
        self.conexao.commit()
        self.assertEqual(migrar(self.conexao), {0: "verificada", 1: "verificada", 2: "verificada", 3: "verificada", 4: "verificada"})

    def test_base_existente_preserva_dados_ids_e_clientes_sinteticos(self):
        executar(self.conexao, *DDL_BASE)
        preencher_base(self.conexao)
        executar(self.conexao, """
            UPDATE assinatura SET data_termino = '2026-02-01' WHERE id = 84
        """, """
            INSERT INTO assinatura VALUES (85, 72, 27, '2026-02-01', NULL)
        """)
        outras_tabelas = BASE.keys() - {"assinatura"}
        antes = {nome: consultar(self.conexao, f"SELECT * FROM {nome}") for nome in outras_tabelas}
        self.conexao.commit()
        self.assertEqual(migrar(self.conexao), {0: "reconhecida", 1: "aplicada", 2: "aplicada", 3: "aplicada", 4: "aplicada"})
        self.assertEqual(
            {nome: consultar(self.conexao, f"SELECT * FROM {nome}") for nome in outras_tabelas},
            antes,
        )
        self.assertEqual(consultar(self.conexao, "SELECT * FROM assinatura ORDER BY id"), [
            (84, 72, 27, datetime(2026, 1, 1), datetime(2026, 2, 1)),
            (85, 72, 27, datetime(2026, 2, 1), None),
        ])
        for nome in CONTAS:
            self.assertEqual(consultar(self.conexao, f"SELECT COUNT(*) FROM {nome}"), [(0,)])

    def test_reconhece_contas_sem_historico_e_preserva_registros(self):
        executar(self.conexao, *DDL_BASE, *DDL_CONTAS)
        preencher_base(self.conexao)
        executar(
            self.conexao,
            "INSERT INTO conta_acesso (id_cliente, senha_hash) VALUES (27, 'hash de fixture')",
            "INSERT INTO sessao_acesso (id_cliente, token_hash, expira_em)"
            " VALUES (27, REPEAT('a', 64), '2026-01-02 08:00:00')",
        )
        antes = {nome: consultar(self.conexao, f"SELECT * FROM {nome}") for nome in CONTAS}
        self.conexao.commit()
        self.assertEqual(migrar(self.conexao), {0: "reconhecida", 1: "reconhecida", 2: "aplicada", 3: "aplicada", 4: "aplicada"})
        self.assertEqual(
            {nome: consultar(self.conexao, f"SELECT * FROM {nome}") for nome in CONTAS},
            antes,
        )
        self.conexao.commit()
        self.assertEqual(migrar(self.conexao), {0: "verificada", 1: "verificada", 2: "verificada", 3: "verificada", 4: "verificada"})

    def test_reconhece_vigencia_precisa_sem_historico(self):
        executar(self.conexao, *DDL_BASE, *DDL_CONTAS, *DDL_ASSINATURAS)
        self.assertEqual(migrar(self.conexao), {0: "reconhecida", 1: "reconhecida", 2: "reconhecida", 3: "aplicada", 4: "aplicada"})

    def test_recencia_preserva_marcador_legado_e_preenche_horario_uma_vez(self):
        with patch("scripts.migrar_mysql.VERSOES", VERSOES[:4]):
            migrar(self.conexao)
        preencher_base(self.conexao)
        executar(self.conexao, """
            INSERT INTO reproducao (
                id, id_cliente, id_filme, id_pais, chave_inicio, acesso_hash, midia_hash,
                midia_expira_em, iniciada_em, ultima_interacao_em, ultima_sequencia, ultima_posicao_ms
            ) VALUES (
                98, 27, 53, 13, REPEAT('a', 64), REPEAT('b', 64), REPEAT('c', 64),
                '2026-02-01 12:10:00', '2026-02-01 12:00:00', '2026-02-01 12:00:10.125000', 3, 9250
            )
        """, "INSERT INTO progresso_reproducao VALUES (27, 53, 98, 9250)")

        self.assertEqual(migrar(self.conexao)[4], "aplicada")
        executar(self.conexao, """
            UPDATE reproducao SET ultima_interacao_em = '2026-02-01 12:01:00' WHERE id = 98
        """)
        self.assertEqual(migrar(self.conexao)[4], "verificada")
        self.assertEqual(consultar(self.conexao, "SELECT * FROM progresso_reproducao"), [
            (27, 53, 98, 9250, datetime(2026, 2, 1, 12, 0, 10, 125000)),
        ])

    def test_recusa_alteracao_parcial_da_vigencia(self):
        executar(self.conexao, *DDL_BASE, *DDL_CONTAS, """
            ALTER TABLE assinatura MODIFY COLUMN data_inicio DATETIME(6) NOT NULL
        """)
        with self.assertRaisesRegex(ErroMigracao, "002 parcial"):
            migrar(self.conexao)
        self.assertNotIn(HISTORICO, tabelas(self.conexao))

    def test_interrompe_com_baseline_parcial(self):
        executar(self.conexao, DDL_BASE[0])
        with self.assertRaisesRegex(ErroMigracao, "000 parcial"):
            migrar(self.conexao)
        self.assertEqual(tabelas(self.conexao), {"pais"})

    def test_interrompe_com_ddl_parcial_de_contas(self):
        executar(self.conexao, *DDL_BASE, DDL_CONTAS[0])
        with self.assertRaisesRegex(ErroMigracao, "001 parcial"):
            migrar(self.conexao)
        self.assertEqual(tabelas(self.conexao), BASE.keys() | {"conta_acesso"})

    def test_recusa_contas_com_indice_divergente_antes_de_criar_historico(self):
        executar(
            self.conexao, *DDL_BASE, *DDL_CONTAS,
            "ALTER TABLE sessao_acesso ADD UNIQUE INDEX id_cliente_unico (id_cliente)",
        )
        with self.assertRaisesRegex(ErroMigracao, "sessao_acesso: chaves ou índices"):
            migrar(self.conexao)
        self.assertEqual(tabelas(self.conexao), BASE.keys() | CONTAS.keys())

    def test_interrompe_com_registro_pendente(self):
        migrar(self.conexao)
        executar(self.conexao, f"UPDATE {HISTORICO} SET estado = 'aplicando' WHERE versao = 1")
        with self.assertRaisesRegex(ErroMigracao, "001 interrompida"):
            migrar(self.conexao)

    def test_interrompe_com_registro_pendente_apos_ddl_002(self):
        migrar(self.conexao)
        executar(self.conexao, f"UPDATE {HISTORICO} SET estado = 'aplicando' WHERE versao = 2")
        with self.assertRaisesRegex(ErroMigracao, "002 interrompida"):
            migrar(self.conexao)

    def test_recusa_checksum_divergente_no_historico(self):
        migrar(self.conexao)
        executar(self.conexao, f"UPDATE {HISTORICO} SET checksum = REPEAT('0', 64) WHERE versao = 1")
        with self.assertRaisesRegex(ErroMigracao, "Checksum divergente na versão 001"):
            migrar(self.conexao)

    def test_verificacao_aceita_cliente_sem_plano_apenas_no_modo_aplicacao(self):
        migrar(self.conexao)
        preencher_base(self.conexao)
        executar(
            self.conexao,
            "INSERT INTO cliente VALUES (28, 13, 'Conta nova', '1990-08-09', '2026-01-01', 'novo@exemplo.invalid')",
            "INSERT INTO conta_acesso (id_cliente, senha_hash) VALUES (28, 'hash de fixture')",
        )
        comandos = ler_comandos(SQL / "verificacao_carga.sql")

        def verificar(modo):
            with self.conexao.cursor() as cursor:
                cursor.execute("SET @modo_verificacao = %s", (modo,))
                for comando in comandos:
                    cursor.execute(comando)
                return dict(cursor.fetchall())

        demonstracao = verificar(None)
        self.assertEqual(demonstracao.pop("cliente sem assinatura"), 1)
        self.assertEqual(len(demonstracao), 11)
        self.assertEqual(set(demonstracao.values()), {0})
        self.assertEqual(verificar("aplicacao"), demonstracao)

        executar(
            self.conexao,
            "INSERT INTO sessao VALUES (92, 28, 53, '2026-01-02', '12:13:14', 90, 'TV', 'HD')",
        )
        problemas = verificar("aplicacao")
        self.assertEqual(problemas.pop("sessao sem assinatura vigente"), 1)
        self.assertEqual(set(problemas.values()), {0})

        executar(
            self.conexao,
            "INSERT INTO plano VALUES (73, 'SD teste', 10.00, 1, 'SD')",
            "INSERT INTO assinatura VALUES (85, 73, 28, '2026-01-02 12:13:14', NULL)",
        )
        problemas = verificar("aplicacao")
        self.assertEqual(problemas.pop("qualidade acima do plano"), 1)
        self.assertEqual(set(problemas.values()), {0})

    def test_consulta_de_clientes_ativos_usa_meia_noite_da_referencia(self):
        migrar(self.conexao)
        preencher_base(self.conexao)
        executar(
            self.conexao,
            "INSERT INTO plano VALUES (73, 'Outro plano', 31.00, 3, '4K')",
            "UPDATE assinatura SET data_termino = '2026-11-19 12:30:00.123456' WHERE id = 84",
            "INSERT INTO assinatura VALUES (85, 73, 27, '2026-11-19 12:30:00.123456', NULL)",
        )
        consulta = next(comando for comando in ler_comandos(SQL / "consultas.sql") if "clientes_ativos" in comando)
        self.assertEqual([(id_plano, total) for id_plano, _, total, _ in consultar(self.conexao, consulta)],
                         [(72, 1), (73, 0)])
