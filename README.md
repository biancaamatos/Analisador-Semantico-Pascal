# Analisador Semântico de Pascal

![Python 3](https://img.shields.io/badge/Python-3-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Linguagem analisada: Pascal](https://img.shields.io/badge/Linguagem-Pascal-6D42BA?style=for-the-badge)
![Relatório HTML](https://img.shields.io/badge/Relat%C3%B3rio-HTML-E34F26?style=for-the-badge&logo=html5&logoColor=white)


Projeto de compiladores que verifica programas escritos em um subconjunto de Pascal. A entrada é um arquivo `.pas`. O resultado é exibido no terminal e pode ser salvo em um relatório HTML colorido.

## Como funciona

| Etapa | Arquivo | Responsabilidade |
| --- | --- | --- |
| Léxica | `analisador_lexico.py` | Lê o código-fonte, identifica os tokens e sinaliza erros como números colados com letras. |
| Sintática | `analisador_sintatico.py` | Verifica a gramática e produz uma árvore de sintaxe abstrata (AST). |
| Semântica | `analisador_semantico.py` | Percorre a AST e consulta a tabela de símbolos para verificar declarações, escopos, tipos e chamadas de rotinas. |

O sintático foi estendido para registrar na AST as declarações, expressões e comandos que já reconhecia. As regras da gramática foram preservadas. A etapa semântica é executada quando o arquivo passa pelas etapas léxica e sintática.

Entre as verificações estão identificadores não declarados, declarações duplicadas, atribuições com tipos incompatíveis, condições de controle, parâmetros por referência (`VAR`) e índices de arrays.

## Como executar

Tenha o Python 3 instalado. O projeto usa apenas a biblioteca padrão. Abra o terminal na pasta que contém os três analisadores.

Para rodar o exemplo correto:

```powershell
python analisador_semantico.py "Teste 1 - Codigo Correto.pas"
```

Para testar os diagnósticos semânticos:

```powershell
python analisador_semantico.py "Teste-Semantico.pas"
```

O primeiro programa passa pelas três etapas. O segundo tem sintaxe válida e produz **12 diagnósticos semânticos esperados**.

## Gerar o relatório HTML

```powershell
python analisador_semantico.py "*.pas" --html relatorio.html
```

Abra o arquivo `relatorio.html` no navegador. Ele apresenta totais por etapa, diagnósticos por arquivo e as tabelas de símbolos dos programas que chegaram à análise semântica. Os exemplos com erros propositais ainda são incluídos no relatório.

## Exemplo de erro semântico

```pascal
PROGRAM Exemplo;
VAR
  M: INTEGER;
BEGIN
  M := 'texto';
END.
```

O léxico reconhece os tokens e o sintático aceita a estrutura da atribuição. O semântico consulta a declaração de `M` e aponta a incompatibilidade entre `INTEGER` e `STRING`.
