from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
from uuid import uuid4

import mysql.connector

from mysql_isolado import banco_isolado, consultar, executar, integracao_habilitada
from scripts.migrar_mysql import migrar
from test_contas_mysql import CADASTRO, CREDENCIAIS, bearer


INICIO = "/api/filmes/1/reproducoes"
CONTINUAR_ASSISTINDO = "/api/continuar-assistindo"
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
            """
            INSERT INTO plano VALUES
            (1, 'Básico', 19.90, 1, 'SD'), (2, 'Padrão', 29.90, 2, 'HD'), (3, 'Premium', 49.90, 4, '4K')
            """,
            """
            INSERT INTO filme VALUES
            (1, 'Filme A', 0, 'Português', 'Estúdio', 100, 'Sinopse', 2025),
            (2, 'Filme B', 0, 'Português', 'Estúdio', 100, 'Sinopse', 2025)
            """,
            "INSERT INTO filme_pais VALUES (1, 1), (2, 1), (2, 2)",
        )

    def _conta(self, pais=1, *, assinar=True, plano=1, email="demo-reproducao@exemplo.invalid"):
        cadastro = self.http.post("/api/cadastro", json={**CADASTRO, "id_pais": pais, "email": email})
        self.assertEqual(cadastro.status_code, 201, cadastro.text)
        conta = self._login(email)
        if assinar:
            escolha = self.http.put("/api/assinaturas", headers=conta, json={"id_plano": plano})
            self.assertEqual(escolha.status_code, 200, escolha.text)
        return conta

    def _login(self, email="demo-reproducao@exemplo.invalid"):
        login = self.http.post("/api/login", json={**CREDENCIAIS, "email": email})
        self.assertEqual(login.status_code, 200, login.text)
        return bearer(login.json()["token"])

    def _inicio(self, conta, tentativa=None):
        result = self.http.post(INICIO, headers=conta, json={"tentativa": tentativa or str(uuid4())})
        self.assertEqual(result.status_code, 200, result.text)
        return result

    def _atualizar(self, conta, sessao, sequencia, posicao, evento="progresso", status=204, qualidade="SD"):
        resposta = self.http.put(f"/api/reproducoes/{sessao}/progresso", headers=conta, json={
            "sequencia": sequencia, "posicao_ms": posicao, "evento": evento, "qualidade": qualidade,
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
        conta = self._conta(plano=2)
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
        conta = self._conta(plano=2)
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

    def test_continuar_assistindo_filtra_conta_pais_assinatura_midia_e_conclusao(self):
        self.assertEqual(self.http.get(CONTINUAR_ASSISTINDO).status_code, 401)
        conta = self._conta()
        outra = self._conta(email="sem-progresso@exemplo.invalid")
        sessao = self._inicio(conta).json()["id"]
        self.assertEqual(self.http.get(CONTINUAR_ASSISTINDO, headers=conta).json(), [])
        self._atualizar(conta, sessao, 1, 9_750, "encerrar")
        resposta = self.http.get(CONTINUAR_ASSISTINDO, headers=conta)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.headers["cache-control"], "private, no-store")
        self.assertEqual(resposta.json(), [
            {"id": 1, "titulo": "Filme A", "ano_lancamento": 2025, "duracao": 100, "posicao_ms": 9_750},
        ])
        self.assertEqual(self.http.get(CONTINUAR_ASSISTINDO, headers=outra).json(), [])
        with TemporaryDirectory() as raiz, patch.dict(os.environ, {"TRAMA_MEDIA_ROOT": raiz}):
            self.assertEqual(self.http.get(CONTINUAR_ASSISTINDO, headers=conta).json(), [])
        executar(self.conexao, "UPDATE filme_pais SET id_pais = 2 WHERE id_filme = 1")
        self.assertEqual(self.http.get(f"{CONTINUAR_ASSISTINDO}?pais=2", headers=conta).json(), [])
        executar(self.conexao, "UPDATE filme_pais SET id_pais = 1 WHERE id_filme = 1")
        self.assertEqual(self.http.delete("/api/assinaturas", headers=conta).status_code, 200)
        self.assertEqual(self.http.get(CONTINUAR_ASSISTINDO, headers=conta).json(), [])
        self.assertEqual(self.http.put("/api/assinaturas", headers=conta, json={"id_plano": 1}).status_code, 200)
        retomada = self._inicio(conta).json()
        self.assertEqual(retomada["posicao_ms"], 9_750)
        self._atualizar(conta, retomada["id"], 1, 30_000, "concluir")
        self.assertEqual(self.http.get(CONTINUAR_ASSISTINDO, headers=conta).json(), [])

    def test_continuar_assistindo_mantem_recencia_em_reabertura_e_transferencia(self):
        conta = self._conta(plano=2)
        antiga = self._inicio(conta).json()["id"]
        tentativa = str(uuid4())
        recente = self._inicio(conta, tentativa).json()["id"]

        def marcador():
            return consultar(self.conexao, """
                SELECT id_reproducao, posicao_ms, atualizado_em FROM progresso_reproducao
            """)[0]

        self._atualizar(conta, recente, 1, 9_000)
        _, _, atualizado = marcador()
        self.assertIsNotNone(atualizado)
        self.assertEqual(self._inicio(conta, tentativa).json()["id"], recente)
        self._atualizar(conta, recente, 2, 9_000)
        self._atualizar(conta, recente, 1, 17_000)
        self.assertEqual(marcador(), (recente, 9_000, atualizado))
        self.assertEqual(self.http.put("/api/assinaturas", headers=conta, json={"id_plano": 1}).status_code, 200)
        self._atualizar(conta, recente, 3, 25_000, "encerrar")
        self.assertEqual(marcador(), (antiga, 9_000, atualizado))
        self._atualizar(conta, antiga, 1, 8_000)
        self.assertGreater(marcador()[2], atualizado)
        self.assertEqual(self.http.get(CONTINUAR_ASSISTINDO, headers=conta).json()[0]["posicao_ms"], 8_000)

    def test_aberturas_concorrentes_e_uuid_repetido_respeitam_slot_unico(self):
        conta = self._conta()
        inicio = Barrier(2, timeout=10)
        chaves = [str(uuid4()), str(uuid4())]

        def abrir(chave):
            with self.test_client(self.app) as outro:
                inicio.wait()
                return chave, outro.post(INICIO, headers=conta, json={"tentativa": chave})

        with ThreadPoolExecutor(max_workers=2) as pool:
            respostas = list(pool.map(abrir, chaves))
        self.assertCountEqual([r.status_code for _, r in respostas], [200, 409])
        chave, sucesso = next((c, r) for c, r in respostas if r.status_code == 200)
        bloqueada = next(r for _, r in respostas if r.status_code == 409)
        self.assertEqual(bloqueada.json()["detail"]["codigo"], "limite_reproducoes")
        repetida = self._inicio(conta, chave)
        self.assertEqual(repetida.json()["id"], sucesso.json()["id"])
        self.assertEqual(repetida.headers["set-cookie"], sucesso.headers["set-cookie"])
        self.assertEqual(consultar(self.conexao, "SELECT COUNT(*) FROM reproducao"), [(1,)])
        self._atualizar(conta, sucesso.json()["id"], 1, 10_000, "encerrar")
        self.assertEqual(self._inicio(conta).json()["posicao_ms"], 10_000)

    def test_inatividade_e_revogacao_liberam_slot_sem_apagar_progresso(self):
        primeira_conta = self._conta()
        segunda_conta = self._login()
        chave = str(uuid4())
        primeira_sessao = self._inicio(primeira_conta, chave).json()
        self._atualizar(primeira_conta, primeira_sessao["id"], 1, 4_000)
        executar(self.conexao, "UPDATE reproducao SET ultima_interacao_em = UTC_TIMESTAMP(6) - INTERVAL 60 SECOND")
        expirada = self.http.get(primeira_sessao["midia_url"])
        self.assertEqual(expirada.status_code, 409)
        self.assertEqual(expirada.json()["detail"]["codigo"], "reproducao_inativa")
        ocupada = self._inicio(segunda_conta).json()
        tentativa = self.http.post(INICIO, headers=primeira_conta, json={"tentativa": chave})
        self.assertEqual(tentativa.json()["detail"]["codigo"], "limite_reproducoes")
        self._atualizar(segunda_conta, ocupada["id"], 1, 4_000, "encerrar")
        reaberta = self._inicio(primeira_conta, chave).json()
        self.assertEqual(reaberta["id"], primeira_sessao["id"])
        self.assertEqual(reaberta["posicao_ms"], 4_000)
        self.assertEqual(self.http.post("/api/logout", headers=primeira_conta).status_code, 204)
        outra = self._inicio(segunda_conta).json()
        self.assertEqual(outra["posicao_ms"], 4_000)
        self.assertEqual(self.http.get(primeira_sessao["midia_url"]).status_code, 401)

    def test_downgrade_mantem_slot_mais_antigo_e_revalida_qualidade(self):
        conta = self._conta(plano=2)
        primeira = self._inicio(conta).json()
        segunda = self._inicio(conta).json()
        self.assertEqual(primeira["qualidades"], ["SD", "HD"])
        hd = f'{primeira["midia_url"]}?qualidade=HD'
        variante = ASSET.with_name("trama-demo-hd.mp4")
        inicio = self.http.get(hd, headers={"Range": "bytes=0-255"})
        self.assertEqual(inicio.status_code, 206)
        self.assertEqual(inicio.content, variante.read_bytes()[:256])
        self.assertEqual(self.http.get(f'{primeira["midia_url"]}?qualidade=4K').status_code, 403)

        self.assertEqual(self.http.put("/api/assinaturas", headers=conta, json={"id_plano": 1}).status_code, 200)
        self.assertEqual(self.http.head(hd).status_code, 403)
        self.assertEqual(self.http.head(primeira["midia_url"]).status_code, 200)
        self.assertEqual(self.http.head(segunda["midia_url"]).status_code, 409)
        self._atualizar(conta, primeira["id"], 1, 2_000, status=403, qualidade="HD")
        self._atualizar(conta, segunda["id"], 1, 3_000, status=409)
        self._atualizar(conta, primeira["id"], 1, 0, "encerrar")
        self.assertEqual(self.http.head(segunda["midia_url"]).status_code, 200)
        self._atualizar(conta, segunda["id"], 1, 2_000)
        self._atualizar(conta, segunda["id"], 2, 3_000, "encerrar")
        outra = self._inicio(conta).json()
        self.assertEqual(outra["qualidades"], ["SD"])
        self.assertEqual(outra["posicao_ms"], 3_000)

    def test_premium_entrega_4k_por_range_e_revalida_plano_sessao_pais_e_slot(self):
        conta = self._conta(plano=3)
        primeira = self._inicio(conta).json()
        self._inicio(conta)
        excedente = self._inicio(conta).json()
        self.assertEqual(primeira["qualidades"], ["SD", "HD", "4K"])
        url = primeira["midia_url"]
        ultra_hd = f"{url}?qualidade=4K"
        intervalo = {"Range": "bytes=10-19"}
        variante = ASSET.with_name("trama-demo-4k.mp4")
        with variante.open("rb") as arquivo:
            arquivo.seek(10)
            trecho = arquivo.read(10)

        with self.test_client(self.app) as sem_cookie:
            self.assertEqual(sem_cookie.get(ultra_hd, headers=intervalo).status_code, 401)
        resposta = self.http.get(ultra_hd, headers=intervalo)
        tamanho = variante.stat().st_size
        self.assertEqual(resposta.status_code, 206)
        self.assertEqual(resposta.headers["content-range"], f"bytes 10-19/{tamanho}")
        self.assertEqual(resposta.headers["cache-control"], "private, no-store")
        self.assertEqual(resposta.content, trecho)
        cabecalho = self.http.head(ultra_hd)
        self.assertEqual(cabecalho.status_code, 200)
        self.assertEqual(cabecalho.headers["content-length"], str(tamanho))
        self.assertEqual(cabecalho.content, b"")
        self._atualizar(conta, primeira["id"], 1, 12_500, qualidade="4K")

        executar(self.conexao, "UPDATE cliente SET id_pais = 2")
        self.assertEqual(self.http.get(ultra_hd, headers=intervalo).status_code, 404)
        executar(self.conexao, "UPDATE cliente SET id_pais = 1")
        self.assertEqual(self.http.delete("/api/assinaturas", headers=conta).status_code, 200)
        self.assertEqual(self.http.get(ultra_hd, headers=intervalo).status_code, 403)
        self.assertEqual(self.http.put("/api/assinaturas", headers=conta, json={"id_plano": 2}).status_code, 200)
        negada = self.http.get(ultra_hd, headers=intervalo)
        self.assertEqual(negada.status_code, 403)
        self.assertEqual(negada.json()["detail"]["codigo"], "qualidade_do_plano")
        self.assertNotIn("content-range", negada.headers)
        self.assertEqual(self.http.head(ultra_hd).status_code, 403)
        self.assertEqual(self.http.get(f'{excedente["midia_url"]}?qualidade=4K', headers=intervalo).status_code, 409)
        self.assertEqual(self.http.get(f"{url}?qualidade=HD", headers=intervalo).status_code, 206)
        self._atualizar(conta, primeira["id"], 2, 16_000, status=403, qualidade="4K")
        self._atualizar(conta, primeira["id"], 2, 13_500, qualidade="HD")
        self._atualizar(conta, excedente["id"], 1, 29_000, "encerrar", qualidade="4K")
        self._atualizar(conta, primeira["id"], 3, 14_250, "encerrar", qualidade="HD")
        retomada = self._inicio(conta).json()
        self.assertEqual(retomada["qualidades"], ["SD", "HD"])
        self.assertEqual(retomada["posicao_ms"], 14_250)

    def test_premium_sem_arquivo_4k_continua_com_sd_e_hd(self):
        conta = self._conta(plano=3)
        tentativa = str(uuid4())
        sessao = self._inicio(conta, tentativa).json()
        with TemporaryDirectory() as pasta, patch.dict(os.environ, {"TRAMA_MEDIA_ROOT": pasta}):
            for arquivo in (ASSET, ASSET.with_name("trama-demo-hd.mp4")):
                (Path(pasta) / arquivo.name).write_bytes(arquivo.read_bytes())
            repetida = self._inicio(conta, tentativa).json()
            self.assertEqual(repetida["id"], sessao["id"])
            self.assertEqual(repetida["qualidades"], ["SD", "HD"])
            url = repetida["midia_url"]
            intervalo = {"Range": "bytes=0-15"}
            self.assertEqual(self.http.get(f"{url}?qualidade=4K", headers=intervalo).status_code, 503)
            self.assertEqual(self.http.get(f"{url}?qualidade=HD", headers=intervalo).status_code, 206)
            self.assertEqual(self.http.get(url, headers=intervalo).status_code, 206)

    def test_downgrade_preserva_marcador_do_player_que_manteve_o_slot(self):
        for com_progresso in (True, False):
            with self.subTest(com_progresso=com_progresso):
                conta = self._conta(plano=2, email=f"reduziu-{com_progresso}@exemplo.invalid")
                antiga = self._inicio(conta).json()["id"]
                recente = self._inicio(conta).json()["id"]
                self._atualizar(conta, antiga, 1, 6_000)
                self._atualizar(conta, recente, 1, 9_000)
                self.assertEqual(consultar(self.conexao, """
                    SELECT posicao_ms FROM progresso_reproducao WHERE id_reproducao = %s
                """, (recente,)), [(9_000,)])

                self.assertEqual(self.http.put("/api/assinaturas", headers=conta, json={"id_plano": 1}).status_code, 200)
                self._atualizar(conta, recente, 2, 10_000, status=409)
                if com_progresso:
                    self._atualizar(conta, antiga, 2, 18_000)
                    self._atualizar(conta, antiga, 1, 5_000)
                    self.assertEqual(consultar(self.conexao, """
                        SELECT posicao_ms FROM progresso_reproducao WHERE id_reproducao = %s
                    """, (antiga,)), [(18_000,)])
                self._atualizar(conta, antiga, 3, 18_750, "encerrar")
                self._atualizar(conta, recente, 2, 9_000, "encerrar")
                self.assertEqual(self._inicio(conta).json()["posicao_ms"], 18_750)

    def test_downgrade_transfere_marcador_quando_player_excedente_fecha_primeiro(self):
        conta = self._conta(plano=2)
        antiga = self._inicio(conta).json()["id"]
        recente = self._inicio(conta).json()["id"]
        self._atualizar(conta, antiga, 1, 6_000)
        self._atualizar(conta, recente, 1, 9_000)
        self.assertEqual(self.http.put("/api/assinaturas", headers=conta, json={"id_plano": 1}).status_code, 200)
        self._atualizar(conta, recente, 2, 10_000, status=409)
        self._atualizar(conta, recente, 2, 29_000, "encerrar")
        self.assertEqual(consultar(self.conexao, """
            SELECT posicao_ms FROM progresso_reproducao WHERE id_reproducao = %s
        """, (antiga,)), [(9_000,)])
        chave = str(uuid4())
        abertura = self.http.post(INICIO, headers=conta, json={"tentativa": chave})
        self.assertEqual(abertura.status_code, 409, abertura.text)
        self._atualizar(conta, antiga, 2, 18_750, "encerrar")
        nova = self._inicio(conta, chave).json()
        self.assertEqual(nova["posicao_ms"], 18_750)
        self._atualizar(conta, recente, 3, 29_000, "encerrar")
        self.assertEqual(consultar(self.conexao, """
            SELECT posicao_ms FROM progresso_reproducao WHERE id_reproducao = %s
        """, (nova["id"],)), [(18_750,)])

    def test_marcador_passa_para_player_ativo_quando_dono_expira_ou_perde_login(self):
        for motivo in ("inatividade", "logout"):
            with self.subTest(motivo=motivo):
                email = f"{motivo}@exemplo.invalid"
                conta = self._conta(plano=2, email=email)
                outro_login = self._login(email)
                ativa = self._inicio(conta).json()["id"]
                dona = self._inicio(outro_login).json()["id"]
                self._atualizar(outro_login, dona, 1, 9_000)
                if motivo == "logout":
                    self.assertEqual(self.http.post("/api/logout", headers=outro_login).status_code, 204)
                    self._atualizar(outro_login, dona, 2, 29_000, "encerrar", status=401)
                else:
                    executar(self.conexao, f"""
                        UPDATE reproducao SET ultima_interacao_em = UTC_TIMESTAMP(6) - INTERVAL 60 SECOND
                        WHERE id = {dona}
                    """)
                    self._atualizar(outro_login, dona, 2, 29_000, "encerrar")
                    self.assertEqual(consultar(self.conexao, """
                        SELECT ultima_posicao_ms, encerrada_em IS NOT NULL FROM reproducao WHERE id = %s
                    """, (dona,)), [(9_000, 1)])
                    self.assertEqual(consultar(self.conexao, """
                        SELECT posicao_ms FROM progresso_reproducao WHERE id_reproducao = %s
                    """, (ativa,)), [(9_000,)])
                self._atualizar(conta, ativa, 1, 18_000)
                self._atualizar(conta, ativa, 2, 18_750, "encerrar")
                self.assertEqual(self._inicio(conta).json()["posicao_ms"], 18_750)
