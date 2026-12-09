import os
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

import mysql.connector

from mysql_isolado import banco_isolado, consultar, executar, integracao_habilitada
from scripts.migrar_mysql import migrar
from test_contas_mysql import CADASTRO, CREDENCIAIS, bearer


INICIO = "/api/filmes/1/reproducoes"
ASSET = Path(__file__).resolve().parents[2] / "media" / "trama-demo.mp4"


@unittest.skipUnless(integracao_habilitada(), "Requer MYSQL_INTEGRACAO=1 e um MySQL 8.0 de teste.")
class ReproducaoMySQL(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from backend.attempts import limitar_tentativas
        from backend.main import app

        self.app = app
        self.test_client = TestClient
        self.http = self.enterContext(TestClient(app))
        self.enterContext(patch.dict(app.dependency_overrides, {limitar_tentativas: lambda: None}))
        config = self.enterContext(banco_isolado())
        self.enterContext(patch.dict(os.environ, {
            **{f"MYSQL_{chave.upper()}": str(config[chave]) for chave in config if chave != "connection_timeout"},
            "TRAMA_DEMO_FILM_ID": "1",
            "TRAMA_MEDIA_ROOT": str(ASSET.parent),
            "TRAMA_MEDIA_SECURE": "0",
        }))
        self.conexao = self.enterContext(mysql.connector.connect(**config, autocommit=True))
        migrar(self.conexao)
        executar(
            self.conexao,
            "INSERT INTO pais VALUES (1, 'BR', 'Brasil'), (2, 'PT', 'Portugal')",
            "INSERT INTO plano VALUES (1, 'Básico', 19.90, 1, 'SD')",
            """
            INSERT INTO filme VALUES
            (1, 'Filme A', 0, 'Português', 'Estúdio', 100, 'Sinopse', 2025),
            (2, 'Filme B', 0, 'Português', 'Estúdio', 100, 'Sinopse', 2025)
            """,
            "INSERT INTO filme_pais VALUES (1, 1), (2, 1), (2, 2)",
        )

    def _conta(self, pais=1, *, assinar=True, email="demo-reproducao@exemplo.invalid"):
        cadastro = self.http.post("/api/cadastro", json={**CADASTRO, "id_pais": pais, "email": email})
        self.assertEqual(cadastro.status_code, 201, cadastro.text)
        login = self.http.post("/api/login", json={**CREDENCIAIS, "email": email})
        self.assertEqual(login.status_code, 200, login.text)
        conta = bearer(login.json()["token"])
        if assinar:
            escolha = self.http.put("/api/assinaturas", headers=conta, json={"id_plano": 1})
            self.assertEqual(escolha.status_code, 200, escolha.text)
        return conta

    def _inicio(self, conta, tentativa=None):
        result = self.http.post(INICIO, headers=conta, json={"tentativa": tentativa or str(uuid4())})
        self.assertEqual(result.status_code, 200, result.text)
        return result

    def _atualizar(self, conta, sessao, sequencia, posicao, evento="progresso", status=204):
        resposta = self.http.put(f"/api/reproducoes/{sessao}/progresso", headers=conta, json={
            "sequencia": sequencia, "posicao_ms": posicao, "evento": evento,
        })
        self.assertEqual(resposta.status_code, status, resposta.text)

    def test_requer_conta_assinatura_e_disponibilidade_no_pais(self):
        tentativa = {"tentativa": str(uuid4())}
        self.assertEqual(self.http.post(INICIO, json=tentativa).status_code, 401)
        self.assertEqual(self.http.get("/api/reproducoes/1/midia").status_code, 401)
        self.assertEqual(self.http.get("/media/trama-demo.mp4").status_code, 404)
        brasil = self._conta(assinar=False)
        portugal = self._conta(2, email="portugal@exemplo.invalid")
        self.assertEqual(self.http.post(INICIO, json=tentativa, headers=brasil).status_code, 403)
        self.assertEqual(self.http.post(f"{INICIO}?pais=1", json=tentativa, headers=portugal).status_code, 404)
        self.assertEqual(self.http.post("/api/filmes/2/reproducoes", json=tentativa, headers=brasil).status_code, 404)
        self.assertEqual(consultar(self.conexao, "SELECT COUNT(*) FROM reproducao"), [(0,)])
        self.assertIs(self.http.get("/api/filmes/1").json()["midia_demo"], True)
        self.assertIs(self.http.get("/api/filmes/2").json()["midia_demo"], False)

    def test_midia_privada_com_range_e_cookie_limitado(self):
        conta = self._conta()
        sessao = self._inicio(conta)
        dados = sessao.json()
        url = dados["midia_url"]
        cookie = sessao.headers["set-cookie"]
        self.assertEqual(dados["duracao_ms"], 30_000)
        self.assertIn(f"Path={url}", cookie)
        for atributo in ("HttpOnly", "SameSite=strict", "Max-Age=600"):
            self.assertIn(atributo, cookie)
        self.assertEqual(sessao.headers["cache-control"], "private, no-store")
        arquivo = ASSET.read_bytes()

        with self.test_client(self.app) as sem_cookie:
            self.assertEqual(sem_cookie.get(url, headers=conta).status_code, 401)
        cabecalho = self.http.head(url)
        self.assertEqual(cabecalho.status_code, 200, cabecalho.text)
        self.assertEqual(cabecalho.headers["content-length"], str(len(arquivo)))
        self.assertEqual(cabecalho.headers["accept-ranges"], "bytes")
        self.assertEqual(cabecalho.content, b"")
        completo = self.http.get(url)
        self.assertEqual(completo.status_code, 200)
        self.assertEqual(completo.content, arquivo)
        self.assertEqual(completo.headers["content-type"], "video/mp4")
        parte = self.http.get(url, headers={"Range": "bytes=10-19"})
        self.assertEqual(parte.status_code, 206, parte.text)
        self.assertEqual(parte.headers["content-range"], f"bytes 10-19/{len(arquivo)}")
        self.assertEqual(parte.headers["cache-control"], "private, no-store")
        self.assertEqual(parte.content, arquivo[10:20])
        sufixo = self.http.get(url, headers={"Range": "bytes=-8"})
        self.assertEqual(sufixo.status_code, 206)
        self.assertEqual(sufixo.content, arquivo[-8:])
        invalido = self.http.get(url, headers={"Range": f"bytes={len(arquivo)}-"})
        self.assertEqual(invalido.status_code, 416)
        self.assertEqual(invalido.headers["content-range"], f"bytes */{len(arquivo)}")
        self.assertEqual(invalido.headers["cache-control"], "private, no-store")
        self.assertEqual(self.http.get(url, headers={"Range": "bytes=texto"}).status_code, 400)

        outra = self._inicio(conta).json()
        valor_cookie = cookie.split(";", 1)[0]
        with self.test_client(self.app) as outro_http:
            self.assertEqual(outro_http.get(outra["midia_url"], headers={"Cookie": valor_cookie}).status_code, 401)
        self.assertEqual(self.http.post("/api/logout", headers=conta).status_code, 204)
        self.assertEqual(self.http.get(outra["midia_url"], headers={"Range": "bytes=0-3"}).status_code, 401)

    def test_revalida_assinatura_pais_e_expiracao_na_midia(self):
        conta = self._conta()
        tentativa = str(uuid4())
        sessao = self._inicio(conta, tentativa).json()
        url = sessao["midia_url"]
        self.assertEqual(self.http.delete("/api/assinaturas", headers=conta).status_code, 200)
        self.assertEqual(self.http.get(url).status_code, 403)
        self._atualizar(conta, sessao["id"], 1, 1_000, status=403)
        self.assertEqual(self.http.put("/api/assinaturas", headers=conta, json={"id_plano": 1}).status_code, 200)
        executar(self.conexao, "UPDATE cliente SET id_pais = 2")
        self.assertEqual(self.http.get(url).status_code, 404)
        executar(self.conexao, "UPDATE cliente SET id_pais = 1",
                 "UPDATE reproducao SET midia_expira_em = UTC_TIMESTAMP(6) - INTERVAL 1 SECOND")
        self.assertEqual(self.http.get(url).status_code, 401)
        renovada = self._inicio(conta, tentativa).json()
        self.assertEqual(renovada["id"], sessao["id"])
        self.assertEqual(self.http.get(url, headers={"Range": "bytes=0-3"}).status_code, 206)
        self.assertEqual(consultar(self.conexao, "SELECT id_pais, ultima_sequencia FROM reproducao"), [(1, 0)])

    def test_progresso_ordem_retrocesso_retomada_e_encerramento(self):
        conta = self._conta()
        outra_conta = self._conta(email="outra@exemplo.invalid")
        tentativa = str(uuid4())
        primeira = self._inicio(conta, tentativa).json()
        self.assertEqual(primeira["posicao_ms"], 0)
        self._atualizar(conta, primeira["id"], 2, 12_500)
        self._atualizar(conta, primeira["id"], 1, 2_000)
        self._atualizar(conta, primeira["id"], 2, 2_000)
        self._atualizar(outra_conta, primeira["id"], 3, 18_000, status=404)
        self._atualizar(conta, primeira["id"], 3, 32_000, status=422)
        repetida = self._inicio(conta, tentativa).json()
        self.assertEqual(repetida["id"], primeira["id"])
        self.assertEqual(repetida["posicao_ms"], 12_500)
        self._atualizar(conta, primeira["id"], 3, 6_200)
        segunda = self._inicio(conta).json()
        self.assertEqual(segunda["posicao_ms"], 6_200)
        self._atualizar(conta, primeira["id"], 4, 20_000, "encerrar")
        self.assertEqual(self.http.get(primeira["midia_url"]).status_code, 401)
        self._atualizar(conta, segunda["id"], 1, 11_000)
        self._atualizar(conta, segunda["id"], 2, 12_800, "encerrar")
        self._atualizar(conta, segunda["id"], 3, 25_000)
        terceira = self._inicio(conta).json()
        self.assertEqual(terceira["posicao_ms"], 12_800)
        self._atualizar(conta, terceira["id"], 1, 30_000, "concluir")
        self.assertEqual(self._inicio(conta).json()["posicao_ms"], 0)
        self.assertEqual(self._inicio(outra_conta).json()["posicao_ms"], 0)
        self.assertEqual(consultar(self.conexao, "SELECT COUNT(*) FROM sessao"), [(0,)])
        self.assertEqual(consultar(self.conexao, """
            SELECT ultima_sequencia, ultima_posicao_ms, encerrada_em IS NOT NULL
            FROM reproducao ORDER BY id LIMIT 3
        """), [(4, 20_000, 1), (2, 12_800, 1), (1, 30_000, 1)])
