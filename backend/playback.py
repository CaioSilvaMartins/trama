"""Reprodução privada do clipe local e progresso por conta e filme."""

import os
import re
from datetime import timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path as ApiPath, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, UUID4

from .accounts import bearer, usuario_atual
from .config import inteiro_positivo
from .database import cursor
from .security import novo_token, token_hash

router = APIRouter(prefix="/api", tags=["reprodução"])

PASTA_PADRAO = Path(__file__).resolve().parents[1] / "media"
DURACAO_DEMO_MS = 30_000
SEGUNDOS_CREDENCIAL = 600
COOKIE_MIDIA = "trama_midia"
PRIVADO = {"Cache-Control": "private, no-store"}
INTERVALO_BYTES = re.compile(r"bytes=([0-9]*)-([0-9]*)", re.IGNORECASE)


class InicioReproducao(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tentativa: UUID4


class EventoReproducao(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sequencia: int = Field(strict=True, gt=0, le=2_147_483_647)
    posicao_ms: int = Field(strict=True, ge=0, le=DURACAO_DEMO_MS)
    evento: Literal["progresso", "encerrar", "concluir"]


def tem_midia_demo(filme_id):
    try:
        return filme_id == inteiro_positivo("TRAMA_DEMO_FILM_ID", 0)
    except ValueError:
        return False


def _arquivo_demo():
    try:
        raiz = Path(os.getenv("TRAMA_MEDIA_ROOT", str(PASTA_PADRAO))).resolve(strict=True)
        caminho = (raiz / "trama-demo.mp4").resolve(strict=True)
        if caminho.is_relative_to(raiz) and caminho.is_file():
            return caminho
    except (OSError, RuntimeError, ValueError):
        pass
    raise HTTPException(503, "O vídeo demonstrativo está indisponível.", headers=PRIVADO)


def _agora_utc(cur):
    cur.execute("SELECT UTC_TIMESTAMP(6) AS agora")
    return cur.fetchone()["agora"]


def _conta(cur, cliente_id, *, travar=False):
    trava = " FOR UPDATE" if travar else ""
    cur.execute("SELECT id_pais FROM cliente WHERE id = %s" + trava, (cliente_id,))
    conta = cur.fetchone()
    if conta is None:
        raise _acesso_invalido()
    return conta["id_pais"]


def _acesso_invalido():
    return HTTPException(401, "Sessão inválida ou expirada.", headers={**PRIVADO, "WWW-Authenticate": "Bearer"})


def _exigir_acesso(cur, cliente_id, acesso_hash, agora):
    cur.execute("""
        SELECT 1 FROM sessao_acesso
        WHERE token_hash = %s AND id_cliente = %s AND expira_em > %s
    """, (acesso_hash, cliente_id, agora))
    if not cur.fetchone():
        raise _acesso_invalido()


def _autorizar_filme(cur, cliente_id, filme_id, pais_id, agora):
    if tem_midia_demo(filme_id):
        cur.execute("SELECT 1 FROM filme_pais WHERE id_filme = %s AND id_pais = %s", (filme_id, pais_id))
        if cur.fetchone():
            cur.execute("""
                SELECT 1 FROM assinatura
                WHERE id_cliente = %s AND data_inicio <= %s
                  AND (data_termino IS NULL OR %s < data_termino)
                LIMIT 1
            """, (cliente_id, agora, agora))
            if cur.fetchone():
                return
            raise HTTPException(403, "Uma assinatura vigente é necessária para assistir.", headers=PRIVADO)
    raise HTTPException(404, "Vídeo indisponível para esta seleção.", headers=PRIVADO)


def _url_midia(reproducao_id):
    return f"/api/reproducoes/{reproducao_id}/midia"


def _cookie_seguro(request):
    return request.url.scheme == "https" or os.getenv("TRAMA_MEDIA_SECURE") == "1"


def _intervalo_bytes(cabecalho, tamanho):
    partes = INTERVALO_BYTES.fullmatch(cabecalho) if len(cabecalho) <= 128 else None
    if not partes or not any(partes.groups()):
        raise HTTPException(400, "Intervalo de bytes inválido.", headers=PRIVADO)
    primeiro, ultimo = partes.groups()
    if primeiro:
        inicio = int(primeiro)
        fim = min(int(ultimo), tamanho - 1) if ultimo else tamanho - 1
    else:
        inicio = max(tamanho - int(ultimo), 0)
        fim = tamanho - 1
    if inicio > fim:
        raise HTTPException(416, "Intervalo fora do arquivo.", headers={
            **PRIVADO, "Accept-Ranges": "bytes", "Content-Range": f"bytes */{tamanho}",
        })
    return inicio, fim


def _ler_midia(caminho, inicio, restante):
    with caminho.open("rb") as arquivo:
        arquivo.seek(inicio)
        while restante > 0:
            bloco = arquivo.read(min(restante, 64 * 1024))
            if not bloco:
                break
            restante -= len(bloco)
            yield bloco


@router.post("/filmes/{filme_id}/reproducoes")
def iniciar_reproducao(
    inicio: InicioReproducao,
    request: Request,
    response: Response,
    filme_id: int = ApiPath(gt=0, le=2_147_483_647),
    usuario=Depends(usuario_atual),
    auth: HTTPAuthorizationCredentials = Depends(bearer),
):
    cliente_id = usuario["id"]
    acesso_hash = token_hash(auth.credentials)
    chave = token_hash(f"{acesso_hash}:{filme_id}:{inicio.tentativa}")
    credencial = novo_token()

    with cursor() as cur:
        pais_id = _conta(cur, cliente_id, travar=True)
        agora = _agora_utc(cur)
        _exigir_acesso(cur, cliente_id, acesso_hash, agora)
        _autorizar_filme(cur, cliente_id, filme_id, pais_id, agora)
        _arquivo_demo()

        cur.execute("""
            SELECT id_reproducao, posicao_ms FROM progresso_reproducao
            WHERE id_cliente = %s AND id_filme = %s
        """, (cliente_id, filme_id))
        progresso = cur.fetchone()
        posicao = progresso["posicao_ms"] if progresso else 0
        expira_em = agora + timedelta(seconds=SEGUNDOS_CREDENCIAL)
        cur.execute("SELECT id, encerrada_em FROM reproducao WHERE chave_inicio = %s", (chave,))
        anterior = cur.fetchone()
        if anterior:
            reproducao_id = anterior["id"]
            if anterior["encerrada_em"] is not None or not progresso or progresso["id_reproducao"] != reproducao_id:
                raise HTTPException(409, "Inicie uma nova reprodução.", headers=PRIVADO)
            cur.execute("""
                UPDATE reproducao SET midia_hash = %s, midia_expira_em = %s WHERE id = %s
            """, (token_hash(credencial), expira_em, reproducao_id))
        else:
            cur.execute("""
                INSERT INTO reproducao (
                    id_cliente, id_filme, id_pais, chave_inicio, acesso_hash, midia_hash, midia_expira_em,
                    iniciada_em, ultima_interacao_em, ultima_posicao_ms
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (cliente_id, filme_id, pais_id, chave, acesso_hash, token_hash(credencial),
                  expira_em, agora, agora, posicao))
            reproducao_id = cur.lastrowid
            cur.execute("""
                INSERT INTO progresso_reproducao (id_cliente, id_filme, id_reproducao, posicao_ms)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE id_reproducao = %s
            """, (cliente_id, filme_id, reproducao_id, posicao, reproducao_id))

    midia_url = _url_midia(reproducao_id)
    response.headers.update(PRIVADO)
    response.set_cookie(
        COOKIE_MIDIA, credencial, max_age=SEGUNDOS_CREDENCIAL, path=midia_url,
        httponly=True, secure=_cookie_seguro(request), samesite="strict",
    )
    return {"id": reproducao_id, "midia_url": midia_url, "posicao_ms": posicao, "duracao_ms": DURACAO_DEMO_MS}


@router.api_route("/reproducoes/{reproducao_id}/midia", methods=["GET", "HEAD"])
def midia_reproducao(request: Request, reproducao_id: int = ApiPath(gt=0, le=2_147_483_647)):
    credencial = request.cookies.get(COOKIE_MIDIA, "")
    if len(credencial) != 43:
        raise _acesso_invalido()
    with cursor() as cur:
        agora = _agora_utc(cur)
        cur.execute("""
            SELECT id_cliente, id_filme, acesso_hash FROM reproducao
            WHERE id = %s AND midia_hash = %s AND midia_expira_em > %s AND encerrada_em IS NULL
        """, (reproducao_id, token_hash(credencial), agora))
        sessao = cur.fetchone()
        if not sessao:
            raise _acesso_invalido()
        cliente_id = sessao["id_cliente"]
        _exigir_acesso(cur, cliente_id, sessao["acesso_hash"], agora)
        _autorizar_filme(cur, cliente_id, sessao["id_filme"], _conta(cur, cliente_id), agora)
    caminho = _arquivo_demo()
    tamanho = caminho.stat().st_size
    intervalo = request.headers.get("range")
    headers = {**PRIVADO, "Accept-Ranges": "bytes"}
    status = 200
    inicio, fim = 0, tamanho - 1
    if intervalo and "if-range" not in request.headers:
        inicio, fim = _intervalo_bytes(intervalo, tamanho)
        headers["Content-Range"] = f"bytes {inicio}-{fim}/{tamanho}"
        status = 206
    comprimento = fim - inicio + 1
    headers["Content-Length"] = str(comprimento)
    if request.method == "HEAD":
        return Response(status_code=status, media_type="video/mp4", headers=headers)
    return StreamingResponse(
        _ler_midia(caminho, inicio, comprimento),
        status_code=status, media_type="video/mp4", headers=headers,
    )


@router.put("/reproducoes/{reproducao_id}/progresso", status_code=204)
def atualizar_progresso(
    dados: EventoReproducao,
    request: Request,
    response: Response,
    reproducao_id: int = ApiPath(gt=0, le=2_147_483_647),
    usuario=Depends(usuario_atual),
    auth: HTTPAuthorizationCredentials = Depends(bearer),
):
    cliente_id = usuario["id"]
    acesso_hash = token_hash(auth.credentials)
    response.headers.update(PRIVADO)
    with cursor() as cur:
        pais_id = _conta(cur, cliente_id, travar=True)
        agora = _agora_utc(cur)
        _exigir_acesso(cur, cliente_id, acesso_hash, agora)
        cur.execute("""
            SELECT id_filme, ultima_sequencia, encerrada_em FROM reproducao
            WHERE id = %s AND id_cliente = %s AND acesso_hash = %s
        """, (reproducao_id, cliente_id, acesso_hash))
        sessao = cur.fetchone()
        if not sessao:
            raise HTTPException(404, "Reprodução não encontrada.", headers=PRIVADO)
        if sessao["encerrada_em"] is not None or dados.sequencia <= sessao["ultima_sequencia"]:
            return
        filme_id = sessao["id_filme"]
        _autorizar_filme(cur, cliente_id, filme_id, pais_id, agora)
        encerra = dados.evento != "progresso"
        cur.execute("""
            UPDATE reproducao SET ultima_sequencia = %s, ultima_posicao_ms = %s,
                ultima_interacao_em = %s, encerrada_em = %s
            WHERE id = %s
        """, (dados.sequencia, dados.posicao_ms, agora, agora if encerra else None, reproducao_id))
        posicao = 0 if dados.evento == "concluir" else dados.posicao_ms
        cur.execute("""
            UPDATE progresso_reproducao SET posicao_ms = %s
            WHERE id_cliente = %s AND id_filme = %s AND id_reproducao = %s
        """, (posicao, cliente_id, filme_id, reproducao_id))
    if encerra:
        response.delete_cookie(
            COOKIE_MIDIA, path=_url_midia(reproducao_id),
            httponly=True, secure=_cookie_seguro(request), samesite="strict",
        )
