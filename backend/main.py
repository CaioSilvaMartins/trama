"""API de leitura do catálogo existente. Configure MYSQL_* no ambiente."""
import mysql.connector
from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .accounts import router as accounts_router
from .accounts import usuario_opcional
from .config import origens_frontend
from .database import cursor
from .playback import router as playback_router, tem_midia_demo
from .preferences import resumo_avaliacoes, router as preferences_router
from .subscriptions import router as subscriptions_router

app = FastAPI(title="Trama — API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origens_frontend(),
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Retry-After"],
)
app.include_router(accounts_router)
app.include_router(preferences_router)
app.include_router(subscriptions_router)
app.include_router(playback_router)

DISPONIVEL_NO_PAIS = """EXISTS (
    SELECT 1 FROM filme_pais fp WHERE fp.id_filme = f.id AND fp.id_pais = %s
)"""
FILMES_POR_CARROSSEL = 8

@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # O valor original pode conter senha ou token.
    detalhes = [
        {campo: erro[campo] for campo in ("type", "loc", "msg")}
        for erro in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": detalhes})

@app.exception_handler(mysql.connector.Error)
async def database_error(request, exc):
    return JSONResponse(status_code=503, content={"detail": "Serviço temporariamente indisponível. Tente novamente mais tarde."})

@app.get("/api/generos")
def generos():
    with cursor() as cur:
        cur.execute("SELECT id, tipo FROM genero ORDER BY tipo, id")
        return cur.fetchall()

@app.get("/api/paises")
def paises():
    with cursor() as cur:
        cur.execute("SELECT id, codigo, nome FROM pais ORDER BY nome, id")
        return cur.fetchall()


def pais_catalogo(
    response: Response,
    pais: int | None = Query(default=None, gt=0),
    usuario=Depends(usuario_opcional),
) -> int | None:
    response.headers["Vary"] = "Authorization"
    if usuario is None:
        return pais
    response.headers["Cache-Control"] = "private, no-store"
    return usuario["id_pais"]


@app.get("/api/carrosseis")
def carrosseis(pais: int | None = Depends(pais_catalogo)):
    filtro_pais = f"WHERE {DISPONIVEL_NO_PAIS}" if pais is not None else ""
    parametros = (pais, FILMES_POR_CARROSSEL) if pais is not None else (FILMES_POR_CARROSSEL,)
    with cursor() as cur:
        cur.execute(f"""
            WITH filmes_por_genero AS (
                SELECT fg.id_genero, f.id, f.titulo, f.ano_lancamento, f.duracao,
                       ROW_NUMBER() OVER (
                           PARTITION BY fg.id_genero ORDER BY f.titulo, f.id
                       ) AS posicao
                FROM filme_genero fg
                JOIN filme f ON f.id = fg.id_filme
                {filtro_pais}
            )
            SELECT g.id AS id_genero, g.tipo, f.id, f.titulo, f.ano_lancamento, f.duracao
            FROM filmes_por_genero f
            JOIN genero g ON g.id = f.id_genero
            WHERE f.posicao <= %s
            ORDER BY g.tipo, g.id, f.posicao
        """, parametros)
        linhas = cur.fetchall()

    faixas = {}
    for linha in linhas:
        id_genero = linha.pop("id_genero")
        tipo = linha.pop("tipo")
        faixa = faixas.setdefault(id_genero, {"id": id_genero, "tipo": tipo, "itens": []})
        faixa["itens"].append(linha)
    return list(faixas.values())

@app.get("/api/filmes")
def filmes(busca: str = Query(default="", max_length=100), genero: int | None = Query(default=None, gt=0), pais: int | None = Depends(pais_catalogo), pagina: int = Query(default=1, ge=1, le=100000), por_pagina: int = Query(default=12, ge=1, le=50)):
    conditions = []
    params = []
    if busca.strip():
        conditions.append("f.titulo LIKE %s ESCAPE '!'")
        term = busca.strip().replace('!', '!!').replace('%', '!%').replace('_', '!_')
        params.append(f"%{term}%")
    if genero is not None:
        conditions.append("EXISTS (SELECT 1 FROM filme_genero fg WHERE fg.id_filme=f.id AND fg.id_genero=%s)")
        params.append(genero)
    if pais is not None:
        conditions.append(DISPONIVEL_NO_PAIS)
        params.append(pais)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    with cursor() as cur:
        cur.execute("SELECT COUNT(*) AS total FROM filme f" + where, tuple(params))
        total = cur.fetchone()["total"]
        cur.execute("SELECT f.id, f.titulo, f.ano_lancamento, f.duracao, f.classificacao_indicativa, f.sinopse FROM filme f" + where + " ORDER BY f.titulo, f.id LIMIT %s OFFSET %s", tuple(params + [por_pagina, (pagina - 1) * por_pagina]))
        items = cur.fetchall()
    return {"itens": items, "total": total, "pagina": pagina, "por_pagina": por_pagina}

@app.get("/api/filmes/{filme_id}")
def filme(filme_id: int, response: Response, pais: int | None = Depends(pais_catalogo)):
    with cursor() as cur:
        sql = "SELECT f.* FROM filme f WHERE f.id=%s"
        params = [filme_id]
        if pais is not None:
            sql += f" AND {DISPONIVEL_NO_PAIS}"
            params.append(pais)
        cur.execute(sql, tuple(params))
        item = cur.fetchone()
        if not item:
            raise HTTPException(
                status_code=404, detail="Filme não encontrado nesta seleção.",
                headers=dict(response.headers),
            )
        cur.execute("SELECT g.id, g.tipo FROM genero g JOIN filme_genero fg ON fg.id_genero=g.id WHERE fg.id_filme=%s ORDER BY g.tipo", (filme_id,))
        item["generos"] = cur.fetchall()
        item["avaliacoes"] = resumo_avaliacoes(cur, filme_id)
        item["midia_demo"] = tem_midia_demo(filme_id)
        return item
