import re
from datetime import date, datetime, timedelta, timezone

import mysql.connector
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from mysql.connector import errorcode
from pydantic import BaseModel, Field, field_validator

from .attempts import limitar_tentativas
from .database import cursor
from .recovery_mail import RecuperacaoIndisponivel, TransporteRecuperacao, transporte_recuperacao
from .security import novo_token, senha_confere, senha_hash, token_hash

router = APIRouter(prefix='/api', tags=['contas'])
bearer = HTTPBearer(auto_error=False)
LIMITE_TENTATIVAS = [Depends(limitar_tentativas)]


def agora():
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


class EmailPedido(BaseModel):
    email: str = Field(min_length=3, max_length=254)

    @field_validator('email')
    @classmethod
    def email_valido(cls, valor):
        valor = valor.strip().lower()
        if len(valor) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', valor):
            raise ValueError('Informe um email válido.')
        return valor


class Credenciais(EmailPedido):
    senha: str = Field(min_length=10, max_length=128)


class Cadastro(Credenciais):
    nome_completo: str = Field(min_length=2, max_length=150)
    data_nascimento: date
    id_pais: int = Field(gt=0)

    @field_validator('nome_completo')
    @classmethod
    def nome_valido(cls, valor):
        valor = valor.strip()
        if len(valor) < 2:
            raise ValueError('Informe o nome completo.')
        return valor

    @field_validator('data_nascimento')
    @classmethod
    def data_valida(cls, valor):
        if valor >= date.today():
            raise ValueError('Informe uma data de nascimento válida.')
        return valor


class NovaSenha(BaseModel):
    token: str = Field(max_length=128)
    senha: str = Field(min_length=10, max_length=128)


def usuario_atual(auth: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if not auth or len(auth.credentials) > 128:
        raise HTTPException(401, 'Acesso necessário.', headers={'WWW-Authenticate': 'Bearer'})
    with cursor() as cur:
        cur.execute('''
            SELECT c.id, c.nome_completo, c.email, c.id_pais, a.perfil
            FROM sessao_acesso s
            JOIN conta_acesso a ON a.id_cliente = s.id_cliente
            JOIN cliente c ON c.id = a.id_cliente
            WHERE s.token_hash = %s AND s.expira_em > %s
        ''', (token_hash(auth.credentials), agora()))
        usuario = cur.fetchone()
    if not usuario:
        raise HTTPException(401, 'Sessão inválida ou expirada.', headers={'WWW-Authenticate': 'Bearer'})
    return usuario


def usuario_opcional(
    request: Request,
    auth: HTTPAuthorizationCredentials | None = Depends(bearer),
):
    autorizacoes = request.headers.getlist("authorization")
    if not autorizacoes:
        return None
    return usuario_atual(auth if len(autorizacoes) == 1 else None)


def administrador_atual(usuario=Depends(usuario_atual)):
    if usuario['perfil'] != 'administrador':
        raise HTTPException(403, 'Acesso restrito à administração.')
    return usuario


@router.post('/cadastro', status_code=201)
def cadastro(data: Cadastro):
    hash_senha = senha_hash(data.senha)
    with cursor() as cur:
        cur.execute('SELECT id FROM pais WHERE id = %s FOR SHARE', (data.id_pais,))
        if not cur.fetchone():
            raise HTTPException(422, 'País inválido.')
        try:
            cur.execute('''
                INSERT INTO cliente (id_pais, nome_completo, data_nascimento, data_cadastro, email)
                VALUES (%s, %s, %s, %s, %s)
            ''', (data.id_pais, data.nome_completo, data.data_nascimento, date.today(), data.email))
        except mysql.connector.IntegrityError as exc:
            if exc.errno != errorcode.ER_DUP_ENTRY:
                raise
            raise HTTPException(409, 'Não foi possível criar a conta com este email.') from None
        cur.execute('INSERT INTO conta_acesso (id_cliente, senha_hash) VALUES (%s, %s)',
                    (cur.lastrowid, hash_senha))
    return {'mensagem': 'Conta criada. Entre com seu email e senha.'}


@router.post('/login', dependencies=LIMITE_TENTATIVAS)
def login(data: Credenciais):
    with cursor() as cur:
        cur.execute('''
            SELECT c.id, a.senha_hash FROM cliente c
            JOIN conta_acesso a ON a.id_cliente = c.id WHERE c.email = %s
        ''', (data.email,))
        conta = cur.fetchone()
        if not conta or not senha_confere(data.senha, conta['senha_hash']):
            raise HTTPException(401, 'Email ou senha inválidos.')
        cur.execute('SELECT senha_hash FROM conta_acesso WHERE id_cliente = %s FOR UPDATE',
                    (conta['id'],))
        atual = cur.fetchone()
        if not atual or atual['senha_hash'] != conta['senha_hash']:
            raise HTTPException(401, 'Email ou senha inválidos.')
        token = novo_token()
        cur.execute('''
            INSERT INTO sessao_acesso (token_hash, id_cliente, expira_em) VALUES (%s, %s, %s)
        ''', (token_hash(token), conta['id'], agora() + timedelta(hours=8)))
    return {'token': token, 'tipo': 'bearer', 'expira_em_segundos': 28800}


@router.get('/conta')
def conta(usuario=Depends(usuario_atual)):
    return usuario


@router.post('/logout', status_code=204)
def logout(usuario=Depends(usuario_atual), auth: HTTPAuthorizationCredentials = Depends(bearer)):
    with cursor() as cur:
        cur.execute('DELETE FROM sessao_acesso WHERE token_hash = %s AND id_cliente = %s',
                    (token_hash(auth.credentials), usuario['id']))


@router.post('/recuperacao', dependencies=LIMITE_TENTATIVAS)
def recuperacao(
    data: EmailPedido,
    tarefas: BackgroundTasks,
    transporte: TransporteRecuperacao = Depends(transporte_recuperacao),
):
    try:
        transporte.verificar_disponibilidade()
    except RecuperacaoIndisponivel:
        raise HTTPException(503, 'Recuperação de acesso temporariamente indisponível.') from None
    with cursor() as cur:
        cur.execute('''
            SELECT a.id_cliente FROM cliente c
            JOIN conta_acesso a ON a.id_cliente = c.id WHERE c.email = %s
            FOR UPDATE OF a
        ''', (data.email,))
        conta = cur.fetchone()
        if conta:
            token = novo_token()
            cur.execute('DELETE FROM recuperacao_acesso WHERE id_cliente = %s', (conta['id_cliente'],))
            cur.execute('''
                INSERT INTO recuperacao_acesso (token_hash, id_cliente, expira_em) VALUES (%s, %s, %s)
            ''', (token_hash(token), conta['id_cliente'], agora() + timedelta(minutes=30)))
    if conta:
        tarefas.add_task(transporte.enviar, data.email, token)
    return {'mensagem': 'Se a conta existir, as instruções serão enviadas.'}


@router.post('/redefinir-senha', dependencies=LIMITE_TENTATIVAS)
def redefinir(data: NovaSenha):
    hash_token = token_hash(data.token)
    link_invalido = 'Link inválido ou expirado.'
    with cursor() as cur:
        cur.execute('SELECT id_cliente FROM recuperacao_acesso WHERE token_hash = %s AND expira_em > %s',
                    (hash_token, agora()))
        link = cur.fetchone()
        if not link:
            raise HTTPException(400, link_invalido)
        cliente = link['id_cliente']
        hash_senha = senha_hash(data.senha)
        # Login, recuperação e redefinição serializam pela mesma linha de conta.
        cur.execute('SELECT id_cliente FROM conta_acesso WHERE id_cliente = %s FOR UPDATE', (cliente,))
        if not cur.fetchone():
            raise HTTPException(400, link_invalido)
        cur.execute('DELETE FROM recuperacao_acesso WHERE token_hash = %s AND expira_em > %s',
                    (hash_token, agora()))
        if cur.rowcount != 1:
            raise HTTPException(400, link_invalido)
        cur.execute('UPDATE conta_acesso SET senha_hash = %s WHERE id_cliente = %s', (hash_senha, cliente))
        cur.execute('DELETE FROM sessao_acesso WHERE id_cliente = %s', (cliente,))
    return {'mensagem': 'Senha alterada. Entre novamente.'}
