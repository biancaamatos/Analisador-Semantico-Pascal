
"""Terceira etapa do compilador para o subconjunto de Pascal do projeto."""

import argparse
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from pathlib import Path

from analisador_lexico import tokenize
from analisador_sintatico import OP_RELACIONAL, Parser, expandir_arquivos


NUMERICOS = {"INTEGER", "REAL"}
ORDINAIS = {"INTEGER", "BOOLEAN", "CHAR"}
TEXTO = {"CHAR", "STRING"}
ESCALARES = NUMERICOS | ORDINAIS | TEXTO
SEM_VALOR = object()


@dataclass(frozen=True)
class Array:
    elemento: object
    limites: tuple

    def __str__(self):
        faixa = "[" + "..".join(map(str, self.limites)) + "]" if self.limites else ""
        return f"ARRAY{faixa} OF {self.elemento}"


@dataclass(frozen=True)
class Parametro:
    tipo: object
    referencia: bool = False


@dataclass(eq=False)
class Simbolo:
    nome: str
    classe: str
    tipo: object
    linha: int
    escopo: str
    parametros: tuple = ()
    valor: object = SEM_VALOR


@dataclass
class Escopo:
    nome: str
    pai: object = None
    rotina: object = None
    simbolos: dict = field(default_factory=dict)

    def buscar(self, nome):
        chave = nome.upper()
        escopo = self
        while escopo is not None:
            if chave in escopo.simbolos:
                return escopo.simbolos[chave]
            escopo = escopo.pai
        return None


@dataclass(frozen=True)
class Valor:
    tipo: object = None
    gravavel: bool = False
    constante: object = SEM_VALOR


@dataclass
class Resultado:
    ast: object
    erros_lexicos: list
    erros_sintaticos: list
    erros_semanticos: list = field(default_factory=list)
    simbolos: list = field(default_factory=list)

    @property
    def semantica_executada(self):
        return not (self.erros_lexicos or self.erros_sintaticos)


# Retorno, argumentos fixos. As rotinas com sobrecargas são tratadas em nativa().
NATIVAS = {
    "CLRSCR": (None, ()), "CLREOL": (None, ()),
    "GOTOXY": (None, ("INTEGER", "INTEGER")), "DELAY": (None, ("INTEGER",)),
    "RANDOMIZE": (None, ()), "KEYPRESSED": ("BOOLEAN", ()),
    "WHEREX": ("INTEGER", ()), "WHEREY": ("INTEGER", ()),
    "PARAMCOUNT": ("INTEGER", ()), "PARAMSTR": ("STRING", ("INTEGER",)),
    "MEMAVAIL": ("INTEGER", ()), "MAXAVAIL": ("INTEGER", ()),
    "HI": ("INTEGER", ("INTEGER",)), "LO": ("INTEGER", ("INTEGER",)),
}


def compativel(destino, origem):
    return (destino is None or origem is None or destino == origem
            or (destino, origem) in {("REAL", "INTEGER"), ("STRING", "CHAR")})


class AnalisadorSemantico:
    def __init__(self, ast):
        self.ast = ast
        self.escopo = Escopo(ast.token[1])
        self.erros = []
        self.simbolos = []
        self.controles = []

    def erro(self, no, mensagem):
        self.erros.append(f"Linha {no.token[0]}: {mensagem}")

    def declarar(self, no, tipo, parametros=(), valor=SEM_VALOR):
        linha, nome, _ = no.token
        simbolo = Simbolo(nome, no.classe, tipo, linha, self.escopo.nome, parametros, valor)
        no.tipo, no.simbolo, no.escopo = tipo, simbolo, self.escopo.nome
        if nome.upper() in self.escopo.simbolos:
            primeira = self.escopo.simbolos[nome.upper()]
            self.erro(no, f"'{nome}' já foi declarado neste escopo na linha {primeira.linha}.")
        else:
            self.escopo.simbolos[nome.upper()] = simbolo
            self.simbolos.append(simbolo)
        return simbolo

    def analisar(self):
        self.declarar(self.ast, None)
        self.bloco(self.ast.filhos[-1])

    def bloco(self, bloco):
        bloco.escopo = self.escopo.nome
        for no in bloco.filhos:
            if no.classe == "alias":
                self.declarar(no, self.tipo(no.filhos[0]))
            elif no.classe == "variavel":
                self.declarar(no, self.tipo(no.filhos[0]))
            elif no.classe == "constante":
                tipo, expr = no.filhos
                valor = self.expr(expr)
                destino = self.tipo(tipo) if tipo else valor.tipo
                self.exigir(expr, destino, valor.tipo)
                if valor.tipo is not None and valor.constante is SEM_VALOR:
                    self.erro(expr, "A declaração CONST exige uma expressão constante.")
                constante = (valor.constante if compativel(destino, valor.tipo)
                             else SEM_VALOR)
                if destino == "REAL" and valor.tipo == "INTEGER" and constante is not SEM_VALOR:
                    try:
                        constante = float(constante)
                    except OverflowError:
                        self.erro(expr, "Constante grande demais para REAL.")
                        constante = SEM_VALOR
                self.declarar(no, destino, valor=constante)
            elif no.classe in {"funcao", "procedimento"}:
                self.subrotina(no)
            else:
                self.comando(no)

    def tipo(self, no):
        if no.escopo:
            return no.tipo
        no.escopo = self.escopo.nome
        if no.classe == "array":
            elemento, *limites = no.filhos
            valores = []
            for limite in limites:
                valor = self.expr(limite)
                self.exigir(limite, "INTEGER", valor.tipo)
                if valor.tipo == "INTEGER" and valor.constante is SEM_VALOR:
                    self.erro(limite, "O limite de ARRAY deve ser constante.")
                valores.append(valor.constante if valor.tipo == "INTEGER" else SEM_VALOR)
            if len(valores) == 2 and SEM_VALOR not in valores and valores[0] > valores[1]:
                self.erro(no, "O limite inferior do ARRAY excede o superior.")
            if len(valores) == 1 and valores[0] is not SEM_VALOR and valores[0] <= 0:
                self.erro(no, "O tamanho do ARRAY deve ser positivo.")
            elemento = self.tipo(elemento)
            if elemento is not None and SEM_VALOR not in valores:
                no.tipo = Array(elemento, tuple(valores))
        elif no.token[2] != "C_IDENT":
            no.tipo = no.token[1].upper()
        else:
            simbolo = self.escopo.buscar(no.token[1])
            if simbolo is None or simbolo.classe != "alias":
                self.erro(no, f"Tipo '{no.token[1]}' não declarado.")
            else:
                no.tipo, no.simbolo = simbolo.tipo, simbolo
        return no.tipo

    def subrotina(self, no):
        retorno, corpo, *params = no.filhos
        assinatura = tuple(Parametro(self.tipo(p.filhos[0]), p.classe == "referencia")
                           for p in params)
        rotina = self.declarar(no, self.tipo(retorno) if retorno else None, assinatura)
        anterior = self.escopo
        self.escopo = Escopo(f"{anterior.nome}.{rotina.nome}", anterior, rotina)
        for param, especificacao in zip(params, assinatura):
            if param.token[1].upper() == rotina.nome.upper():
                self.erro(param, "O parâmetro tem o mesmo nome da subrotina.")
            self.declarar(param, especificacao.tipo)
        self.bloco(corpo)
        self.escopo = anterior

    def exigir(self, no, esperado, recebido, contexto=""):
        if not compativel(esperado, recebido):
            prefixo = f"{contexto}: " if contexto else ""
            self.erro(no, f"{prefixo}esperado {esperado}, encontrado {recebido}.")

    def resolver(self, no):
        no.escopo = self.escopo.nome
        simbolo = self.escopo.buscar(no.token[1])
        if simbolo is None:
            self.erro(no, f"Identificador '{no.token[1]}' não declarado.")
        else:
            no.tipo, no.simbolo = simbolo.tipo, simbolo
        return simbolo

    def designador(self, no, destino=False):
        no.escopo = self.escopo.nome
        if no.classe == "campo":
            base = self.designador(no.filhos[0], destino)
            if base.tipo is not None:
                self.erro(no, f"O tipo {base.tipo} não possui o campo '{no.token[1]}'.")
            return Valor()
        if no.classe == "indice":
            base = self.designador(no.filhos[0], destino)
            indice = self.expr(no.filhos[1])
            self.exigir(no.filhos[1], "INTEGER", indice.tipo, "Índice")
            if isinstance(base.tipo, Array):
                limites = base.tipo.limites
                if len(limites) == 1:
                    limites = (0, limites[0] - 1)
                if limites and indice.tipo == "INTEGER" and indice.constante is not SEM_VALOR:
                    if not limites[0] <= indice.constante <= limites[1]:
                        self.erro(no, f"Índice constante fora do intervalo {limites[0]}..{limites[1]}.")
                no.tipo = base.tipo.elemento
                return Valor(no.tipo, base.gravavel)
            if base.tipo is not None:
                self.erro(no, f"O tipo {base.tipo} não pode ser indexado como ARRAY.")
            return Valor()

        simbolo = self.resolver(no)
        if simbolo is None:
            return Valor()
        if simbolo.classe in {"variavel", "parametro", "referencia", "constante"}:
            gravavel = simbolo.classe != "constante" and simbolo not in self.controles
            return Valor(simbolo.tipo, gravavel, simbolo.valor)
        if simbolo.classe == "funcao":
            if simbolo is self.escopo.rotina:
                return Valor(simbolo.tipo, True)
            if not destino:
                return self.chamada(no, [], False)
        self.erro(no, f"'{simbolo.nome}' não pode ser usado como variável ou valor.")
        return Valor()

    def expr(self, no):
        no.escopo = self.escopo.nome
        if no.classe == "literal":
            _, texto, cat = no.token
            if cat == "C_STRING":
                texto = texto[1:-1].replace("''", "'")
                valor = Valor("CHAR" if len(texto) == 1 else "STRING", constante=texto)
            elif cat in {"C_TRUE", "C_FALSE"}:
                valor = Valor("BOOLEAN", constante=(cat == "C_TRUE"))
            elif cat in {"C_INTEGER", "C_REAL"}:
                try:
                    valor = (Valor("INTEGER", constante=int(texto)) if cat == "C_INTEGER"
                             else Valor("REAL", constante=float(texto)))
                except ValueError:
                    self.erro(no, "Literal numérico inválido ou grande demais.")
                    valor = Valor()
            else:
                valor = Valor("NIL", constante=None)
        elif no.classe == "unario":
            valor = self.unario(no, self.expr(no.filhos[0]))
        elif no.classe == "binario":
            esquerda, direita = map(self.expr, no.filhos)
            valor = self.binario(no, esquerda, direita)
        elif no.classe == "chamada":
            alvo, *args = no.filhos
            valor = self.chamada(alvo, args, False)
            no.simbolo = alvo.simbolo
        else:
            valor = self.designador(no)
        no.tipo = valor.tipo
        return valor

    def unario(self, no, operando):
        op = no.token[1].upper()
        tipos = {"BOOLEAN", "INTEGER"} if op == "NOT" else NUMERICOS
        if operando.tipo is None:
            return Valor()
        if operando.tipo not in tipos:
            self.erro(no, f"Operador {op} incompatível com {operando.tipo}.")
            return Valor()
        valor = operando.constante
        if valor is not SEM_VALOR:
            if op == "NOT":
                valor = not valor if operando.tipo == "BOOLEAN" else ~valor
            elif op == "-":
                valor = -valor
        return Valor(operando.tipo, constante=valor)

    def binario(self, no, a, b):
        from operator import add, and_, eq, ge, gt, le, lt, mul, ne, or_, sub, truediv

        if a.tipo is None or b.tipo is None:
            return Valor()
        _, texto, categoria = no.token
        op = texto.upper()
        tipos = {a.tipo, b.tipo}
        tipo = None
        if categoria in OP_RELACIONAL:
            if tipos <= NUMERICOS or tipos <= TEXTO or tipos == {"BOOLEAN"}:
                tipo = "BOOLEAN"
        elif op in {"AND", "OR"}:
            if tipos in ({"BOOLEAN"}, {"INTEGER"}):
                tipo = a.tipo
        elif op in {"DIV", "MOD"}:
            if tipos == {"INTEGER"}:
                tipo = "INTEGER"
        elif op == "+" and tipos <= TEXTO:
            tipo = "STRING"
        elif tipos <= NUMERICOS:
            tipo = "REAL" if op == "/" or "REAL" in tipos else "INTEGER"
        if tipo is None:
            self.erro(no, f"Operador {op} incompatível com {a.tipo} e {b.tipo}.")
            return Valor()

        valor = SEM_VALOR
        if a.constante is not SEM_VALOR and b.constante is not SEM_VALOR:
            x, y = a.constante, b.constante
            if op in {"/", "DIV", "MOD"} and y == 0:
                self.erro(no, "Divisão por zero em expressão constante.")
                return Valor()
            if op in {"DIV", "MOD"}:
                quociente = abs(x) // abs(y)
                if (x < 0) != (y < 0):
                    quociente = -quociente
                valor = quociente if op == "DIV" else x - quociente * y
            else:
                operar = {"+": add, "-": sub, "*": mul, "/": truediv, "AND": and_,
                          "OR": or_, "=": eq, "<>": ne, "<": lt, ">": gt, "<=": le, ">=": ge}
                try:
                    valor = operar[op](x, y)
                except OverflowError:
                    self.erro(no, "Resultado numérico grande demais.")
                    return Valor()
        return Valor(tipo, constante=valor)

    def chamada(self, alvo, args, comando):
        alvo.escopo = self.escopo.nome
        nome = alvo.token[1].upper()
        valores = [self.argumento(arg, nome) for arg in args]
        if alvo.classe != "nome":
            self.designador(alvo)
            self.erro(alvo, "O alvo da chamada deve ser o nome de uma subrotina.")
            return Valor()
        if alvo.token[2] == "C_IDENT":
            simbolo = self.resolver(alvo)
            if simbolo is None:
                return Valor()
            if simbolo.classe not in {"funcao", "procedimento"}:
                self.erro(alvo, f"'{nome}' não é uma função ou procedimento.")
                return Valor()
            tipo = simbolo.tipo
            tem_retorno = simbolo.classe == "funcao"
            self.argumentos(alvo, args, valores, simbolo.parametros)
        else:
            tipo = self.nativa(alvo, args, valores)
            tem_retorno = tipo is not None
        alvo.tipo = tipo
        if not comando and not tem_retorno:
            self.erro(alvo, f"'{nome}' é um procedimento e não produz valor.")
        return Valor(tipo)

    def argumento(self, no, rotina):
        if rotina == "SIZEOF" and no.classe == "nome":
            simbolo = self.escopo.buscar(no.token[1])
            if simbolo is not None and simbolo.classe == "alias":
                no.escopo = self.escopo.nome
                no.tipo, no.simbolo = simbolo.tipo, simbolo
                return Valor(no.tipo)
        return self.expr(no)

    def argumentos(self, alvo, args, valores, parametros):
        if len(args) != len(parametros):
            self.erro(alvo, f"'{alvo.token[1]}' espera {len(parametros)} argumento(s), recebeu {len(args)}.")
        for i, (no, valor, param) in enumerate(zip(args, valores, parametros), 1):
            contexto = f"Argumento {i} de '{alvo.token[1]}'"
            if param.referencia:
                if valor.tipo is not None and not valor.gravavel:
                    self.erro(no, f"{contexto}: parâmetro VAR exige uma variável gravável.")
                if valor.tipo is not None and param.tipo is not None and valor.tipo != param.tipo:
                    self.erro(no, f"{contexto}: parâmetro VAR exige exatamente {param.tipo}, encontrou {valor.tipo}.")
            else:
                self.exigir(no, param.tipo, valor.tipo, contexto)

    def nativa(self, alvo, args, valores):
        nome = alvo.token[1].upper()
        quantidade = len(args)
        if nome in NATIVAS:
            tipo, esperados = NATIVAS[nome]
        elif nome in {"WRITE", "WRITELN", "READ", "READLN"}:
            if nome in {"WRITE", "READ"} and not args:
                self.erro(alvo, f"'{nome}' exige ao menos um argumento.")
            for no, valor in zip(args, valores):
                if valor.tipo is None:
                    continue
                if valor.tipo not in ESCALARES:
                    self.erro(no, f"'{nome}' não aceita argumento do tipo {valor.tipo}.")
                elif nome in {"READ", "READLN"} and not valor.gravavel:
                    self.erro(no, f"'{nome}' exige uma variável gravável.")
            return None
        elif nome == "LENGTH":
            if quantidade == 1 and valores[0].tipo is not None:
                tipo_arg = valores[0].tipo
                if tipo_arg not in TEXTO and not isinstance(tipo_arg, Array):
                    self.erro(args[0], "LENGTH exige texto ou ARRAY.")
            tipo, esperados = "INTEGER", (None,)
        elif nome == "SIZEOF":
            tipo, esperados = "INTEGER", (None,)
        elif nome in {"RANDOM", "HALT", "EXIT"}:
            if nome == "RANDOM":
                tipo = "INTEGER" if args else "REAL"
                esperado = "INTEGER"
            elif nome == "HALT":
                tipo, esperado = None, "INTEGER"
            else:
                tipo = None
                rotina = self.escopo.rotina
                esperado = rotina.tipo if rotina and rotina.classe == "funcao" else None
                if args and esperado is None:
                    self.erro(alvo, "EXIT com valor exige uma função.")
            esperados = (esperado,) if args else ()
        else:
            self.erro(alvo, f"'{nome}' exige construções de baixo nível fora do subconjunto implementado.")
            return None
        self.argumentos(alvo, args, valores, tuple(map(Parametro, esperados)))
        return tipo

    def gravavel(self, no, valor):
        if valor.tipo is not None and not valor.gravavel:
            self.erro(no, "O destino deve ser uma variável gravável.")

    def comando(self, no):
        if no is None:
            return
        no.escopo = self.escopo.nome
        if no.classe == "composto":
            for filho in no.filhos:
                self.comando(filho)
        elif no.classe == "atribuicao":
            alvo, expr = no.filhos
            destino = self.designador(alvo, destino=True)
            origem = self.expr(expr)
            self.gravavel(alvo, destino)
            self.exigir(expr, destino.tipo, origem.tipo, "Atribuição")
        elif no.classe == "chamada_comando":
            alvo, *args = no.filhos
            self.chamada(alvo, args, True)
            no.simbolo = alvo.simbolo
        elif no.classe in {"if", "while", "repeat"}:
            condicao, *corpo = no.filhos
            if no.classe == "repeat":
                for filho in corpo:
                    self.comando(filho)
            self.exigir(condicao, "BOOLEAN", self.expr(condicao).tipo, no.classe.upper())
            if no.classe != "repeat":
                for filho in corpo:
                    self.comando(filho)
        elif no.classe == "for":
            self.comando_for(no)
        elif no.classe == "case":
            self.comando_case(no)

    def comando_for(self, no):
        controle, primeiro, ultimo, corpo = no.filhos
        valor = self.designador(controle, destino=True)
        self.gravavel(controle, valor)
        if valor.tipo is not None and valor.tipo not in ORDINAIS:
            self.erro(controle, "A variável de controle do FOR deve ter tipo ordinal.")
        if controle.simbolo and controle.simbolo.classe not in {"variavel", "parametro", "referencia"}:
            self.erro(controle, "O controle do FOR deve ser uma variável ou parâmetro.")
        for limite in (primeiro, ultimo):
            self.exigir(limite, valor.tipo, self.expr(limite).tipo, "Limite do FOR")
        self.controles.append(controle.simbolo)
        self.comando(corpo)
        self.controles.pop()

    def comando_case(self, no):
        expr, *ramos = no.filhos
        seletor = self.expr(expr)
        if seletor.tipo is not None and seletor.tipo not in ORDINAIS:
            self.erro(expr, "O seletor do CASE deve ter tipo ordinal.")
        usados = set()
        for ramo in ramos:
            ramo.escopo = self.escopo.nome
            comando, *rotulos = ramo.filhos
            for rotulo in rotulos:
                valor = self.expr(rotulo)
                self.exigir(rotulo, seletor.tipo, valor.tipo, "Rótulo do CASE")
                if valor.tipo is None:
                    continue
                if valor.constante is SEM_VALOR:
                    self.erro(rotulo, "O rótulo do CASE deve ser constante.")
                elif (valor.tipo, valor.constante) in usados:
                    self.erro(rotulo, "Rótulo repetido no CASE.")
                else:
                    usados.add((valor.tipo, valor.constante))
            self.comando(comando)


def analisar_fonte(fonte):
    parser = Parser(tokenize(fonte))
    erros_sintaticos = parser.analisar()
    resultado = Resultado(parser.ast, parser.erros_lexicos, erros_sintaticos)
    if resultado.semantica_executada:
        semantico = AnalisadorSemantico(parser.ast)
        try:
            semantico.analisar()
        except RecursionError:
            semantico.erro(parser.ast, "A árvore excedeu o limite de profundidade da análise.")
        resultado.erros_semanticos = semantico.erros
        resultado.simbolos = semantico.simbolos
    return resultado


def diagnosticos(resultado):
    for linha, atomo, categoria in resultado.erros_lexicos:
        yield f"Léxico — linha {linha}: {atomo!r} ({categoria})"
    for erro in resultado.erros_sintaticos:
        yield f"Sintático — {erro}"
    if not resultado.semantica_executada:
        yield "Semântica dispensada até a correção dos erros das etapas anteriores."
    elif resultado.erros_semanticos:
        for erro in resultado.erros_semanticos:
            yield f"Semântico — {erro}"
    else:
        yield "Análise concluída sem erros."


CSS = """*{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{font-family:'Segoe UI',Arial,sans-serif;background:#0f1117;color:#e6e6e6;padding:32px}
h2{margin-top:48px;font-size:22px;border-bottom:1px solid #2a2d3a;padding-bottom:8px}
h3{margin-top:24px;font-size:16px;color:#c9cdd4}.sub{color:#9aa0a6;margin-bottom:24px}
.resumo{display:flex;gap:16px;margin-bottom:24px;flex-wrap:wrap}
.card{background:#1a1d27;border-radius:10px;padding:14px 20px;min-width:150px}
.num{font-size:28px;font-weight:700}.label{color:#9aa0a6;font-size:13px}
table{border-collapse:collapse;width:100%;background:#1a1d27;border-radius:10px;overflow:hidden;margin-top:12px}
th,td{padding:9px 14px;text-align:left;border-bottom:1px solid #2a2d3a;font-size:14px}
th{background:#22263a}tr{break-inside:avoid}
.ok{background:#14331c;border-left:4px solid #2fb344;padding:16px 20px;border-radius:8px;margin-top:12px}
.skip{background:#22263a;border-left:4px solid #9aa0a6;padding:12px 20px;border-radius:8px;margin-top:12px;color:#c9cdd4}
.lex{color:#d4a72c;font-weight:600}.sin{color:#e5484d;font-weight:600}.sem{color:#c33cd0;font-weight:600}
@page{size:A4;margin:12mm}"""

def formatar_tipo_simbolo(s):
    t = str(s.tipo) if s.tipo is not None else "—"
    if s.classe in {"funcao", "procedimento"}:
        p = ", ".join(("VAR " if x.referencia else "") + str(x.tipo) for x in s.parametros)
        t = f"({p}) → {t}" if s.classe == "funcao" else f"({p})"
    return t


def salvar_html(res, caminho):
    tl = sum(len(r.erros_lexicos) for _, r in res)
    ts = sum(len(r.erros_sintaticos) for _, r in res)
    tm = sum(len(r.erros_semanticos) for _, r in res)
    h = [f"<!DOCTYPE html><html lang='pt-br'><head><meta charset='UTF-8'><meta name='viewport' content='width=device-width, initial-scale=1'>"
         f"<title>Analisador Semantico - Todos os Testes</title><style>{CSS}</style></head><body>"
         f"<h1>Analisador Semântico &mdash; Pascal</h1>"
         f"<div class='sub'>{len(res)} arquivos analisados | Gerado em {datetime.now():%d/%m/%Y %H:%M}</div>"
         f"<div class='resumo'>"
         f"<div class='card'><div class='num'>{len(res)}</div><div class='label'>Arquivos</div></div>"
         f"<div class='card'><div class='num' style='color:#d4a72c'>{tl}</div><div class='label'>Erros léxicos</div></div>"
         f"<div class='card'><div class='num' style='color:#e5484d'>{ts}</div><div class='label'>Erros sintáticos</div></div>"
         f"<div class='card'><div class='num' style='color:#c33cd0'>{tm}</div><div class='label'>Erros semânticos</div></div>"
         f"</div>"]

    for arq, r in res:
        h.append(f"<section><h2>{escape(Path(arq).name)}</h2>")
        linhas = []
        for l, a, c in r.erros_lexicos:
            linhas.append(f"<tr><td class='lex'>Léxico</td><td>{l}</td><td><code>{escape(a.strip())}</code> ({c})</td></tr>")
        for e in r.erros_sintaticos:
            linhas.append(f"<tr><td class='sin'>Sintático</td><td></td><td>{escape(str(e))}</td></tr>")
        for e in r.erros_semanticos:
            linhas.append(f"<tr><td class='sem'>Semântico</td><td></td><td>{escape(str(e))}</td></tr>")
        if linhas:
            h.append("<table><thead><tr><th>FASE</th><th>LINHA</th><th>DESCRIÇÃO</th></tr></thead><tbody>"
                     + "".join(linhas) + "</tbody></table>")
        if not r.semantica_executada:
            h.append("<div class='skip'>Semântica dispensada até a correção dos erros das etapas anteriores.</div>")
        elif not r.erros_semanticos:
            h.append("<div class='ok'>Análise concluída sem erros.</div>")
        if r.simbolos:
            h.append("<h3>Tabela de símbolos</h3><table><thead><tr><th>IDENTIFICADOR</th><th>CATEGORIA</th>"
                     "<th>TIPO</th><th>ESCOPO</th><th>LINHA</th></tr></thead><tbody>")
            for s in r.simbolos:
                h.append("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in
                         (s.nome, s.classe, formatar_tipo_simbolo(s), s.escopo, s.linha)) + "</tr>")
            h.append("</tbody></table>")
        h.append("</section>")
    h.append("</body></html>")
    Path(caminho).write_text("\n".join(h) + "\n", encoding="utf-8")


def main():
    cli = argparse.ArgumentParser(description="Análise léxica, sintática e semântica de Pascal")
    cli.add_argument("arquivos", nargs="+", help="Arquivos Pascal ou padrões como *.pas")
    cli.add_argument("--html", help="Caminho opcional do relatório HTML")
    args = cli.parse_args()
    arquivos = expandir_arquivos(args.arquivos)
    if not arquivos:
        cli.error("Nenhum arquivo encontrado.")
    resultados = []
    falhou = False
    for arquivo in arquivos:
        try:
            fonte = Path(arquivo).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as erro:
            print(f"{arquivo}: {erro}")
            falhou = True
            continue
        resultado = analisar_fonte(fonte)
        resultados.append((arquivo, resultado))
        print(f"\n{arquivo}")
        for mensagem in diagnosticos(resultado):
            print(f"  {mensagem}")
        falhou |= bool(not resultado.semantica_executada or resultado.erros_semanticos)
    if args.html and resultados:
        salvar_html(resultados, args.html)
        print(f"\nRelatório salvo em {args.html}")
    return int(falhou)


if __name__ == "__main__":
    raise SystemExit(main())

