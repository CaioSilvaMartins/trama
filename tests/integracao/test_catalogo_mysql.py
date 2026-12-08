import os
import unittest
from unittest.mock import patch

import mysql.connector

from mysql_isolado import banco_isolado, consultar, executar, integracao_habilitada
from scripts.migrar_mysql import migrar
from test_contas_mysql import CADASTRO, CREDENCIAIS, bearer


@unittest.skipUnless(integracao_habilitada(), "Requer MYSQL_INTEGRACAO=1 e um MySQL 8.0 de teste.")
class CatalogoMySQL(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        from backend.attempts import limitar_tentativas
        from backend.main import app

        self.http = self.enterContext(TestClient(app))
        self.enterContext(patch.dict(app.dependency_overrides, {limitar_tentativas: lambda: None}))
        config = self.enterContext(banco_isolado())
        self.enterContext(patch.dict(os.environ, {
            f"MYSQL_{chave.upper()}": str(config[chave])
            for chave in ("host", "port", "user", "password", "database")
        }))
        conexao = self.enterContext(mysql.connector.connect(**config))
        self.conexao = conexao
        migrar(conexao)
        executar(conexao,
                 "INSERT INTO pais VALUES (1, 'BR', 'Brasil'), (2, 'PT', 'Portugal')",
                 "INSERT INTO genero VALUES (1, 'Aventura'), (2, 'Drama'), (3, 'Suspense'), (4, 'Comédia')")
        with conexao.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO filme VALUES (%s, %s, 0, 'Português', 'Estúdio', 100, 'Sinopse', 2025)""",
                [(i, f"Filme {i:02d}") for i in range(1, 12)],
            )
            cursor.executemany("INSERT INTO filme_genero VALUES (%s, %s)",
                               [(i, 1) for i in range(1, 12)] + [(3, 2), (1, 3)])
            cursor.executemany("INSERT INTO filme_pais VALUES (%s, %s)",
                               [(i, 1) for i in range(3, 12)] + [(1, 2), (2, 2), (3, 2)])
        conexao.commit()

    def _faixas(self, pais=None, headers=None):
        resposta = self.http.get("/api/carrosseis", params={} if pais is None else {"pais": pais}, headers=headers)
        self.assertEqual(resposta.status_code, 200, resposta.text)
        return {faixa["tipo"]: [f["id"] for f in faixa["itens"]] for faixa in resposta.json()}

    def _conta(self, pais, email):
        criado = self.http.post("/api/cadastro", json={**CADASTRO, "id_pais": pais, "email": email})
        self.assertEqual(criado.status_code, 201, criado.text)
        login = self.http.post("/api/login", json={**CREDENCIAIS, "email": email})
        self.assertEqual(login.status_code, 200, login.text)
        return bearer(login.json()["token"])

    def test_carrosseis_limitam_por_genero_depois_de_filtrar_o_pais(self):
        self.assertEqual(self._faixas(), {"Aventura": list(range(1, 9)), "Drama": [3], "Suspense": [1]})
        self.assertEqual(self._faixas(1), {"Aventura": list(range(3, 11)), "Drama": [3]})
        self.assertEqual(self._faixas(2), {"Aventura": [1, 2, 3], "Drama": [3], "Suspense": [1]})
        self.assertEqual(self._faixas(99), {})
        self.assertEqual(self.http.get("/api/carrosseis?pais=0").status_code, 422)

        lista = self.http.get("/api/filmes?genero=1&pais=1").json()
        self.assertEqual(lista["total"], 9)
        self.assertEqual([filme["id"] for filme in lista["itens"]], list(range(3, 12)))
        self.assertEqual(self.http.get("/api/filmes/1?pais=1").status_code, 404)
        self.assertEqual(self.http.get("/api/filmes/1?pais=2").status_code, 200)

    def test_catalogo_forca_pais_da_conta_e_preserva_catalogo_publico(self):
        brasil = self._conta(1, "brasil@exemplo.invalid")
        portugal = self._conta(2, "portugal@exemplo.invalid")
        self.assertEqual(self._faixas(headers=brasil), self._faixas(2, brasil))
        self.assertEqual(self._faixas(2, brasil), self._faixas(1))
        self.assertEqual(self._faixas(1, portugal), self._faixas(2))

        rota = "/api/filmes?busca=Filme&genero=1&por_pagina=2&pagina=2"

        def vary(resposta):
            return {campo.strip().lower() for campo in resposta.headers.get("vary", "").split(",")}

        for conta, pais_pedido, total, esperados in (
            (brasil, 2, 9, [5, 6]),
            (portugal, 1, 3, [3]),
        ):
            lista = self.http.get(f"{rota}&pais={pais_pedido}", headers=conta)
            self.assertEqual(lista.status_code, 200, lista.text)
            self.assertIn("authorization", vary(lista))
            self.assertEqual(lista.headers.get("cache-control"), "private, no-store")
            self.assertEqual(lista.json()["total"], total)
            self.assertEqual([filme["id"] for filme in lista.json()["itens"]], esperados)
        visitante = self.http.get(rota)
        self.assertIn("authorization", vary(visitante))
        self.assertEqual(visitante.json()["total"], 11)
        self.assertEqual(self.http.get("/api/filmes/1?pais=1", headers=portugal).status_code, 200)
        self.assertEqual(self.http.get("/api/filmes/11?pais=2", headers=brasil).status_code, 200)
        self.assertEqual(self.http.get("/api/filmes/11?pais=1", headers=portugal).status_code, 404)
        indisponivel = self.http.get("/api/filmes/1?pais=2", headers=brasil)
        self.assertEqual(indisponivel.status_code, 404)
        self.assertIn("authorization", vary(indisponivel))
        self.assertEqual(indisponivel.headers.get("cache-control"), "private, no-store")

        executar(self.conexao, """
            INSERT INTO favorita (id_cliente, id_filme, data)
            SELECT id, 1, UTC_DATE() FROM cliente WHERE email = 'brasil@exemplo.invalid'
        """)
        favoritos = self.http.get("/api/favoritos", headers=brasil)
        self.assertEqual(favoritos.status_code, 200, favoritos.text)
        self.assertEqual([filme["id"] for filme in favoritos.json()["itens"]], [1])
        self.assertEqual(self.http.get("/api/filmes/1", headers=brasil).status_code, 404)
        self.assertEqual(consultar(self.conexao, "SELECT COUNT(*) FROM favorita"), [(1,)])

    def test_rejeita_autorizacao_invalida_e_preserva_validacao_dos_filtros(self):
        brasil = self._conta(1, "brasil@exemplo.invalid")
        for rota in ("/api/carrosseis", "/api/filmes", "/api/filmes/3"):
            with self.subTest(rota=rota):
                for headers in ({"Authorization": ""}, {"Authorization": "Bearer"}, bearer("inventado"),
                                {"Authorization": "Basic inventado"},
                                [("Authorization", brasil["Authorization"]), ("Authorization", "Bearer inventado")]):
                    resposta = self.http.get(rota, headers=headers)
                    self.assertEqual(resposta.status_code, 401, resposta.text)
                    self.assertEqual(resposta.headers.get("www-authenticate"), "Bearer")
                self.assertEqual(self.http.get(rota, params={"pais": "texto"}).status_code, 422)
                self.assertEqual(self.http.get(rota, params={"pais": 0}, headers=brasil).status_code, 422)

        executar(self.conexao, "UPDATE sessao_acesso SET expira_em = UTC_TIMESTAMP() - INTERVAL 1 SECOND")
        self.assertEqual(self.http.get("/api/filmes", headers=brasil).status_code, 401)
