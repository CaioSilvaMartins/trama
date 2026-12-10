"""Reprodução privada do clipe local e progresso por conta e filme."""

import base64
import hmac
import os
import re
from datetime import timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path as ApiPath, Query, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, UUID4

from .accounts import bearer, usuario_atual
from .config import inteiro_positivo
from .database import cursor
from .security import token_hash

router = APIRouter(prefix="/api", tags=["reprodução"])

PASTA_PADRAO = Path(__file__).resolve().parents[1] / "media"
DURACAO_DEMO_MS = 30_000
SEGUNDOS_CREDENCIAL = 600
SEGUNDOS_INATIVIDADE = 60
QualidadeDemo = Literal["SD", "HD", "4K"]
ARQUIVOS = {"SD": "trama-demo.mp4", "HD": "trama-demo-hd.mp4", "4K": "trama-demo-4k.mp4"}
QUALIDADES_POR_LIMITE = {
    "SD": ("SD",),
    "HD": ("SD", "HD"),
    "FULL_HD": ("SD", "HD"),
    "4K": ("SD", "HD", "4K"),
}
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
    qualidade: QualidadeDemo = "SD"


def _filme_demo_id():
    try:
        return inteiro_positivo("TRAMA_DEMO_FILM_ID", 0) or None
    except ValueError:
        return None


def tem_midia_demo(filme_id):
    return filme_id == _filme_demo_id()


def _arquivo_demo(qualidade):
    try:
        raiz = Path(os.getenv("TRAMA_MEDIA_ROOT", str(PASTA_PADRAO))).resolve(strict=True)
        caminho = (raiz / ARQUIVOS[qualidade]).resolve(strict=True)
        if caminho.is_relative_to(raiz) and caminho.is_file():
            return caminho
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def _midia_indisponivel():
    return HTTPException(503, "O vídeo demonstrativo está indisponível.", headers=PRIVADO)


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


def _plano_vigente(cur, cliente_id, agora):
    cur.execute("""
        SELECT p.quantidade_dispositivos, p.qualidade_maxima
        FROM assinatura a JOIN plano p ON p.id = a.id_plano
        WHERE a.id_cliente = %s AND a.data_inicio <= %s
          AND (a.data_termino IS NULL OR %s < a.data_termino)
        ORDER BY a.data_inicio DESC, a.id DESC
        LIMIT 1
    """, (cliente_id, agora, agora))
    return cur.fetchone()


def _autorizar_filme(cur, cliente_id, filme_id, pais_id, agora):
    if tem_midia_demo(filme_id):
        cur.execute("SELECT 1 FROM filme_pais WHERE id_filme = %s AND id_pais = %s", (filme_id, pais_id))
        if cur.fetchone():
            plano = _plano_vigente(cur, cliente_id, agora)
            if plano:
                return plano
            raise HTTPException(403, "Uma assinatura vigente é necessária para assistir.", headers=PRIVADO)
    raise HTTPException(404, "Vídeo indisponível para esta seleção.", headers=PRIVADO)


def _url_midia(reproducao_id):
    return f"/api/reproducoes/{reproducao_id}/midia"


def _cookie_seguro(request):
    return request.url.scheme == "https" or os.getenv("TRAMA_MEDIA_SECURE") == "1"


def _credencial_midia(bearer_token, chave):
    digest = hmac.digest(bearer_token.encode(), f"trama-midia:{chave}".encode(), "sha256")
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def _qualidade_permitida(plano, qualidade):
    return qualidade in QUALIDADES_POR_LIMITE.get(plano["qualidade_maxima"], ("SD",))


def _exigir_qualidade(plano, qualidade):
    if not _qualidade_permitida(plano, qualidade):
        raise HTTPException(403, {"codigo": "qualidade_do_plano"}, headers=PRIVADO)


def _limite():
    return HTTPException(409, {"codigo": "limite_reproducoes"}, headers=PRIVADO)


def _slots_ativos(cur, cliente_id, pais_id, agora, limite):
    cur.execute("""
        SELECT r.id, r.id_filme FROM reproducao r
        JOIN sessao_acesso s ON s.token_hash = r.acesso_hash AND s.id_cliente = r.id_cliente
        JOIN filme_pais fp ON fp.id_filme = r.id_filme AND fp.id_pais = %s
        WHERE r.id_cliente = %s AND r.encerrada_em IS NULL
          AND r.ultima_interacao_em > %s AND s.expira_em > %s
        ORDER BY r.id
        LIMIT %s
    """, (pais_id, cliente_id, agora - timedelta(seconds=SEGUNDOS_INATIVIDADE), agora, limite))
    return {linha["id"]: linha["id_filme"] for linha in cur.fetchall()}


def _exigir_slot(sessao, reproducao_id, agora, slots):
    if sessao["ultima_interacao_em"] <= agora - timedelta(seconds=SEGUNDOS_INATIVIDADE):
        raise HTTPException(409, {"codigo": "reproducao_inativa"}, headers=PRIVADO)
    if reproducao_id not in slots:
        raise _limite()


def _transferir_marcador_sem_slot(cur, cliente_id, filme_id, reproducao_id, slots):
    sucessor = max((sessao_id for sessao_id, filme in slots.items() if filme == filme_id), default=None)
    if sucessor is not None:
        cur.execute("""
            UPDATE progresso_reproducao SET id_reproducao = %s
            WHERE id_cliente = %s AND id_filme = %s AND id_reproducao = %s
        """, (sucessor, cliente_id, filme_id, reproducao_id))


def _atualizar_marcador(cur, cliente_id, filme_id, reproducao_id, dados, slots, agora):
    cur.execute("""
        SELECT p.id_reproducao, r.encerrada_em
        FROM progresso_reproducao p JOIN reproducao r ON r.id = p.id_reproducao
        WHERE p.id_cliente = %s AND p.id_filme = %s
    """, (cliente_id, filme_id))
    marcador = cur.fetchone()
    if not marcador:
        return
    dono = marcador["id_reproducao"]
    if dono != reproducao_id:
        if dono in slots:
            return
        # Um slot liberado pode tornar a outra sessão elegível novamente.
        # Nesse caso, o próximo progresso confirma a retomada antes de substituir o ponto final.
        if dados.evento != "progresso" and marcador["encerrada_em"] is not None:
            return
    posicao = 0 if dados.evento == "concluir" else dados.posicao_ms
    cur.execute("""
        UPDATE progresso_reproducao
        SET id_reproducao = %s, atualizado_em = IF(posicao_ms <> %s, %s, atualizado_em), posicao_ms = %s
        WHERE id_cliente = %s AND id_filme = %s
    """, (reproducao_id, posicao, agora, posicao, cliente_id, filme_id))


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


@router.get("/continuar-assistindo")
def continuar_assistindo(response: Response, usuario=Depends(usuario_atual)):
    response.headers.update(PRIVADO)
    filme_id = _filme_demo_id()
    if not filme_id or _arquivo_demo("SD") is None:
        return []
    cliente_id = usuario["id"]
    with cursor() as cur:
        if not _plano_vigente(cur, cliente_id, _agora_utc(cur)):
            return []
        cur.execute("""
            SELECT f.id, f.titulo, f.ano_lancamento, f.duracao, p.posicao_ms
            FROM progresso_reproducao p
            JOIN filme f ON f.id = p.id_filme
            JOIN filme_pais fp ON fp.id_filme = f.id AND fp.id_pais = %s
            WHERE p.id_cliente = %s AND p.id_filme = %s AND p.posicao_ms > 0 AND p.posicao_ms < %s
            ORDER BY p.atualizado_em DESC, f.id DESC
        """, (usuario["id_pais"], cliente_id, filme_id, DURACAO_DEMO_MS))
        return cur.fetchall()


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
    credencial = _credencial_midia(auth.credentials, chave)

    with cursor() as cur:
        pais_id = _conta(cur, cliente_id, travar=True)
        agora = _agora_utc(cur)
        _exigir_acesso(cur, cliente_id, acesso_hash, agora)
        plano = _autorizar_filme(cur, cliente_id, filme_id, pais_id, agora)
        qualidades = [
            qualidade for qualidade in ARQUIVOS
            if _qualidade_permitida(plano, qualidade) and _arquivo_demo(qualidade) is not None
        ]
        if "SD" not in qualidades:
            raise _midia_indisponivel()

        cur.execute("""
            SELECT id_reproducao, posicao_ms FROM progresso_reproducao
            WHERE id_cliente = %s AND id_filme = %s
        """, (cliente_id, filme_id))
        progresso = cur.fetchone()
        posicao = progresso["posicao_ms"] if progresso else 0
        expira_em = agora + timedelta(seconds=SEGUNDOS_CREDENCIAL)
        cur.execute("""
            SELECT id, encerrada_em, ultima_posicao_ms FROM reproducao WHERE chave_inicio = %s
        """, (chave,))
        anterior = cur.fetchone()
        limite = plano["quantidade_dispositivos"]
        slots = _slots_ativos(cur, cliente_id, pais_id, agora, limite)
        if anterior and anterior["encerrada_em"] is not None:
            raise HTTPException(409, "Inicie uma nova reprodução.", headers=PRIVADO)
        if (not anterior or anterior["id"] not in slots) and len(slots) >= limite:
            raise _limite()
        if anterior:
            reproducao_id = anterior["id"]
            posicao = anterior["ultima_posicao_ms"]
            if reproducao_id not in slots and progresso and progresso["id_reproducao"] not in slots:
                cur.execute("""
                    UPDATE progresso_reproducao SET id_reproducao = %s
                    WHERE id_cliente = %s AND id_filme = %s
                """, (reproducao_id, cliente_id, filme_id))
            cur.execute("""
                UPDATE reproducao SET midia_hash = %s, midia_expira_em = %s, ultima_interacao_em = %s
                WHERE id = %s
            """, (token_hash(credencial), expira_em, agora, reproducao_id))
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
    return {
        "id": reproducao_id, "midia_url": midia_url, "posicao_ms": posicao,
        "duracao_ms": DURACAO_DEMO_MS, "qualidades": qualidades,
    }


@router.api_route("/reproducoes/{reproducao_id}/midia", methods=["GET", "HEAD"])
def midia_reproducao(
    request: Request,
    reproducao_id: int = ApiPath(gt=0, le=2_147_483_647),
    qualidade: QualidadeDemo = Query(default="SD"),
):
    credencial = request.cookies.get(COOKIE_MIDIA, "")
    if len(credencial) != 43:
        raise _acesso_invalido()
    with cursor() as cur:
        agora = _agora_utc(cur)
        cur.execute("""
            SELECT id_cliente, id_filme, acesso_hash, ultima_interacao_em FROM reproducao
            WHERE id = %s AND midia_hash = %s AND midia_expira_em > %s AND encerrada_em IS NULL
        """, (reproducao_id, token_hash(credencial), agora))
        sessao = cur.fetchone()
        if not sessao:
            raise _acesso_invalido()
        cliente_id = sessao["id_cliente"]
        _exigir_acesso(cur, cliente_id, sessao["acesso_hash"], agora)
        pais_id = _conta(cur, cliente_id)
        plano = _autorizar_filme(cur, cliente_id, sessao["id_filme"], pais_id, agora)
        slots = _slots_ativos(cur, cliente_id, pais_id, agora, plano["quantidade_dispositivos"])
        _exigir_slot(sessao, reproducao_id, agora, slots)
        _exigir_qualidade(plano, qualidade)
    caminho = _arquivo_demo(qualidade)
    if caminho is None:
        raise _midia_indisponivel()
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
            SELECT id_filme, ultima_sequencia, ultima_posicao_ms, ultima_interacao_em, encerrada_em
            FROM reproducao
            WHERE id = %s AND id_cliente = %s AND acesso_hash = %s
        """, (reproducao_id, cliente_id, acesso_hash))
        sessao = cur.fetchone()
        if not sessao:
            raise HTTPException(404, "Reprodução não encontrada.", headers=PRIVADO)
        if sessao["encerrada_em"] is not None or dados.sequencia <= sessao["ultima_sequencia"]:
            return
        filme_id = sessao["id_filme"]
        encerra = dados.evento != "progresso"
        slots = {}
        autorizada = False
        try:
            plano = _autorizar_filme(cur, cliente_id, filme_id, pais_id, agora)
            slots = _slots_ativos(cur, cliente_id, pais_id, agora, plano["quantidade_dispositivos"])
            _exigir_slot(sessao, reproducao_id, agora, slots)
            _exigir_qualidade(plano, dados.qualidade)
            autorizada = True
        except HTTPException as erro:
            if not encerra or erro.status_code not in (403, 404, 409):
                raise
        posicao = dados.posicao_ms if autorizada else sessao["ultima_posicao_ms"]
        cur.execute("""
            UPDATE reproducao SET ultima_sequencia = %s, ultima_posicao_ms = %s,
                ultima_interacao_em = %s, encerrada_em = %s
            WHERE id = %s
        """, (dados.sequencia, posicao, agora, agora if encerra else None, reproducao_id))
        if autorizada:
            _atualizar_marcador(cur, cliente_id, filme_id, reproducao_id, dados, slots, agora)
        elif reproducao_id not in slots:
            _transferir_marcador_sem_slot(cur, cliente_id, filme_id, reproducao_id, slots)
    if encerra:
        response.delete_cookie(
            COOKIE_MIDIA, path=_url_midia(reproducao_id),
            httponly=True, secure=_cookie_seguro(request), samesite="strict",
        )
