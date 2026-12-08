from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import os
from threading import Barrier
import unittest
from unittest.mock import patch

import mysql.connector

from mysql_isolado import banco_isolado, consultar, executar, integracao_habilitada
from scripts.migrar_mysql import migrar
from test_contas_mysql import CADASTRO, CREDENCIAIS, bearer


ROTA = "/api/assinaturas"


@unittest.skipUnless(integracao_habilitada(), "Requer MYSQL_INTEGRACAO=1 e um MySQL 8.0 de teste.")
class AssinaturasMySQL(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from backend.attempts import limitar_tentativas
        from backend.main import app

        self.app = app
        self.test_client = TestClient
        config = self.enterContext(banco_isolado())
        self.enterContext(patch.dict(os.environ, {
            f"MYSQL_{chave.upper()}": str(config[chave])
            for chave in ("host", "port", "user", "password", "database")
        }))
        self.enterContext(patch.dict(app.dependency_overrides, {limitar_tentativas: lambda: None}))
        self.conexao = self.enterContext(mysql.connector.connect(**config, autocommit=True))
        migrar(self.conexao)
        executar(
            self.conexao,
            "INSERT INTO pais VALUES (13, 'BR', 'Brasil')",
            "INSERT INTO plano VALUES (1, 'Básico', 19.90, 1, 'SD'), (2, 'Premium', 49.90, 4, '4K')",
        )

    def _conta(self, http, email=CADASTRO["email"]):
        cadastro = http.post("/api/cadastro", json={**CADASTRO, "email": email})
        self.assertEqual(cadastro.status_code, 201, cadastro.text)
        login = http.post("/api/login", json={**CREDENCIAIS, "email": email})
        self.assertEqual(login.status_code, 200, login.text)
        return bearer(login.json()["token"])

    def _estado(self, resposta):
        self.assertEqual(resposta.status_code, 200, resposta.text)
        return resposta.json()

    def _escolher(self, http, conta, plano):
        return self._estado(http.put(ROTA, headers=conta, json={"id_plano": plano}))

    def test_acentua_nomes_legados_na_resposta_sem_alterar_registros(self):
        executar(self.conexao,
                 "UPDATE plano SET nome = 'Basico' WHERE id = 1",
                 "INSERT INTO plano VALUES (3, 'Padrao', 29.90, 2, 'HD'), (4, 'basico empresa', 30.00, 2, 'HD')")
        with self.test_client(self.app) as http:
            conta = self._conta(http)
            estado = self._escolher(http, conta, 1)
            self.assertEqual(estado["vigente"]["id_plano"], 1)
            self.assertEqual({plano["id"]: plano["nome"] for plano in estado["planos"]}, {
                1: "Básico", 2: "Premium", 3: "Padrão", 4: "basico empresa",
            })
        self.assertEqual(consultar(self.conexao, "SELECT id, nome FROM plano ORDER BY id"),
                         [(1, "Basico"), (2, "Premium"), (3, "Padrao"), (4, "basico empresa")])

    def test_ciclo_com_isolamento_validacao_e_repeticao(self):
        with self.test_client(self.app) as http:
            self.assertEqual(http.get(ROTA).status_code, 401)
            self.assertEqual(http.put(ROTA, json={"id_plano": 1}).status_code, 401)
            self.assertEqual(http.delete(ROTA).status_code, 401)
            primeira = self._conta(http)
            segunda = self._conta(http, email="segunda@exemplo.invalid")
            vazio = self._estado(http.get(ROTA, headers=primeira))
            self.assertEqual([p["id"] for p in vazio["planos"]], [1, 2])
            self.assertIsNone(vazio["vigente"])
            self.assertEqual(vazio["historico"], [])

            contratado = self._escolher(http, primeira, 1)
            inicio = datetime.fromisoformat(contratado["vigente"]["inicio"])
            self.assertEqual(inicio.tzinfo, UTC)
            self.assertEqual(self._escolher(http, primeira, 1), contratado)
            self.assertEqual(http.put(ROTA, headers=primeira, json={"id_plano": 555}).status_code, 404)
            for dados_invalidos in ({"id_plano": 0}, {"id_plano": "1"}, {"id_plano": 1, "id_cliente": 2}):
                self.assertEqual(http.put(ROTA, headers=primeira, json=dados_invalidos).status_code, 422)
            self.assertEqual(self._estado(http.get(ROTA, headers=primeira)), contratado)
            self.assertEqual(self._estado(http.get(ROTA, headers=segunda)), vazio)

            trocado = self._escolher(http, primeira, 2)
            novo, anterior = trocado["historico"]
            self.assertEqual(anterior["id"], contratado["vigente"]["id"])
            self.assertEqual(anterior["inicio"], inicio.isoformat())
            self.assertLess(datetime.fromisoformat(anterior["inicio"]), datetime.fromisoformat(anterior["termino"]))
            self.assertEqual(novo["inicio"], anterior["termino"])
            self.assertEqual(novo, trocado["vigente"])

            cancelado = self._estado(http.delete(ROTA, headers=primeira))
            self.assertIsNone(cancelado["vigente"])
            self.assertEqual([p["situacao"] for p in cancelado["historico"]], ["encerrada", "encerrada"])
            self.assertEqual(self._estado(http.delete(ROTA, headers=primeira)), cancelado)
            recontratado = self._escolher(http, primeira, 1)
            self.assertEqual(recontratado["historico"][1:], cancelado["historico"])
            self.assertEqual(self._estado(http.get(ROTA, headers=primeira)), recontratado)
            self.assertEqual(self._estado(http.get(ROTA, headers=segunda)), vazio)

    def test_limites_do_intervalo_e_relogio_sem_avanco(self):
        momento = datetime.combine(datetime.now(UTC).date(), datetime.min.time()).replace(microsecond=123456)
        with self.test_client(self.app) as http:
            conta = self._conta(http)
            with patch("backend.subscriptions._agora_utc", return_value=momento):
                contratado = self._escolher(http, conta, 1)
                self.assertEqual(http.delete(ROTA, headers=conta).status_code, 409)
                self.assertEqual(http.put(ROTA, headers=conta, json={"id_plano": 2}).status_code, 409)
                self.assertEqual(self._estado(http.get(ROTA, headers=conta)), contratado)

            troca = momento + timedelta(microseconds=1)
            with patch("backend.subscriptions._agora_utc", return_value=troca):
                trocado = self._escolher(http, conta, 2)
                self.assertEqual(trocado["vigente"]["id_plano"], 2)
                self.assertEqual(trocado["historico"][1]["situacao"], "encerrada")
                self.assertEqual(trocado["historico"][1]["termino"], trocado["vigente"]["inicio"])
            with patch("backend.subscriptions._agora_utc", return_value=momento):
                estado_anterior = self._estado(http.get(ROTA, headers=conta))
                self.assertEqual(estado_anterior["vigente"]["id_plano"], 1)
                self.assertEqual(estado_anterior["historico"][0]["situacao"], "programada")

    def test_recusa_sobrepor_periodo_futuro_existente(self):
        with self.test_client(self.app) as http:
            conta = self._conta(http)
            executar(self.conexao, """
                INSERT INTO assinatura (id_plano, id_cliente, data_inicio)
                SELECT 2, id, UTC_TIMESTAMP(6) + INTERVAL 1 DAY FROM cliente
            """)
            antes = self._estado(http.get(ROTA, headers=conta))
            self.assertEqual(antes["historico"][0]["situacao"], "programada")
            self.assertEqual(http.put(ROTA, headers=conta, json={"id_plano": 1}).status_code, 409)
            self.assertEqual(self._estado(http.delete(ROTA, headers=conta)), antes)

    def test_falha_ao_inserir_troca_desfaz_encerramento(self):
        with self.test_client(self.app) as http:
            conta = self._conta(http)
            antes = self._escolher(http, conta, 1)
            executar(self.conexao, """
                CREATE TRIGGER falhar_nova_assinatura BEFORE INSERT ON assinatura
                FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Falha controlada'
            """)
            self.assertEqual(http.put(ROTA, headers=conta, json={"id_plano": 2}).status_code, 503)
            self.assertEqual(self._estado(http.get(ROTA, headers=conta)), antes)

    def test_contratacoes_concorrentes_preservam_periodos(self):
        with self.test_client(self.app) as http:
            conta = self._conta(http)

            def concorrentes(planos):
                inicio = Barrier(len(planos), timeout=10)

                def escolher(plano):
                    with self.test_client(self.app) as outro_http:
                        inicio.wait()
                        return self._escolher(outro_http, conta, plano)

                with ThreadPoolExecutor(max_workers=len(planos)) as pool:
                    return list(pool.map(escolher, planos))

            repetidas = concorrentes([1, 1])
            self.assertEqual(repetidas[0], repetidas[1])
            self.assertEqual(len(repetidas[0]["historico"]), 1)

            self._estado(http.delete(ROTA, headers=conta))
            concorrentes([1, 2])
            estado = self._estado(http.get(ROTA, headers=conta))
            self.assertCountEqual([p["id_plano"] for p in estado["historico"][:2]], [1, 2])
            dados = consultar(self.conexao, "SELECT data_inicio, data_termino FROM assinatura ORDER BY data_inicio")
            self.assertEqual(len(dados), 3)
            self.assertIsNone(dados[-1][1])
            for (inicio, termino), (proximo, _) in zip(dados, dados[1:]):
                self.assertLess(inicio, termino)
                self.assertLessEqual(termino, proximo)
            self.assertEqual(dados[1][1], dados[2][0])
