"""Planos demonstrativos e vigências da conta autenticada."""

from datetime import UTC

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .accounts import usuario_atual
from .database import cursor

router = APIRouter(prefix="/api/assinaturas", tags=["assinaturas"])
NOMES_LEGADOS = {"Basico": "Básico", "Padrao": "Padrão"}


class EscolhaPlano(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id_plano: int = Field(strict=True, gt=0, le=2_147_483_647)


def _agora_utc(cur):
    cur.execute("SELECT UTC_TIMESTAMP(6) AS agora")
    return cur.fetchone()["agora"]


def _periodos(cur, cliente_id, instante):
    cur.execute("""
        SELECT id, id_plano, data_inicio AS inicio, data_termino AS termino,
               CASE WHEN data_inicio > %s THEN 'programada'
                    WHEN data_termino <= %s THEN 'encerrada'
                    ELSE 'vigente' END AS situacao
        FROM assinatura
        WHERE id_cliente = %s
        ORDER BY data_inicio DESC, id DESC
    """, (instante, instante, cliente_id))
    return cur.fetchall()


def _vigente(periodos):
    vigentes = [periodo for periodo in periodos if periodo["situacao"] == "vigente"]
    if len(vigentes) > 1:
        raise HTTPException(409, "Há mais de uma assinatura vigente nesta conta.")
    return next(iter(vigentes), None)


def _resposta(cur, periodos):
    vigente = _vigente(periodos)
    cur.execute("""
        SELECT id, nome, valor_mensal, quantidade_dispositivos, qualidade_maxima
        FROM plano
        ORDER BY valor_mensal, id
    """)
    planos = cur.fetchall()
    for plano in planos:
        plano["nome"] = NOMES_LEGADOS.get(plano["nome"], plano["nome"])
    for periodo in periodos:
        periodo["inicio"] = periodo["inicio"].replace(tzinfo=UTC)
        if periodo["termino"] is not None:
            periodo["termino"] = periodo["termino"].replace(tzinfo=UTC)
    return {"planos": planos, "vigente": vigente, "historico": periodos}


def _atualizar(cliente_id, plano_id):
    with cursor() as cur:
        # A linha já existe mesmo quando a conta ainda não tem histórico.
        # A leitura de vigências começa depois da trava, usando o estado após a última escrita.
        cur.execute("SELECT id FROM cliente WHERE id = %s FOR UPDATE", (cliente_id,))
        if not cur.fetchone():
            raise HTTPException(401, "Conta indisponível.", headers={"WWW-Authenticate": "Bearer"})

        instante = _agora_utc(cur)
        periodos = _periodos(cur, cliente_id, instante)
        vigente = _vigente(periodos)
        plano_vigente = vigente["id_plano"] if vigente else None
        if plano_id == plano_vigente:
            return _resposta(cur, periodos)

        if plano_id is not None:
            cur.execute("SELECT id FROM plano WHERE id = %s FOR SHARE", (plano_id,))
            if not cur.fetchone():
                raise HTTPException(404, "Plano não encontrado.")
            if any(periodo["situacao"] == "programada" for periodo in periodos):
                raise HTTPException(409, "Já existe uma assinatura futura para esta conta.")

        if vigente is not None:
            if instante <= vigente["inicio"]:
                raise HTTPException(409, "Aguarde um instante antes de alterar o plano novamente.")
            cur.execute("UPDATE assinatura SET data_termino = %s WHERE id = %s", (instante, vigente["id"]))
        if plano_id is not None:
            cur.execute("""
                INSERT INTO assinatura (id_plano, id_cliente, data_inicio)
                VALUES (%s, %s, %s)
            """, (plano_id, cliente_id, instante))

        return _resposta(cur, _periodos(cur, cliente_id, instante))


@router.get("")
def listar_assinaturas(usuario=Depends(usuario_atual)):
    with cursor() as cur:
        periodos = _periodos(cur, usuario["id"], _agora_utc(cur))
        return _resposta(cur, periodos)


@router.put("")
def escolher_plano(escolha: EscolhaPlano, usuario=Depends(usuario_atual)):
    return _atualizar(usuario["id"], escolha.id_plano)


@router.delete("")
def cancelar_plano(usuario=Depends(usuario_atual)):
    return _atualizar(usuario["id"], None)
