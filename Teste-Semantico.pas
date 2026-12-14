PROGRAM TesteSemantico;
CONST
  Limite = 3;
TYPE
  TVetor = ARRAY[1..Limite] OF INTEGER;
VAR
  Contador: INTEGER;
  contador: REAL;
  Texto: STRING;
  Dados: TVetor;

PROCEDURE Atualizar(VAR Numero: INTEGER);
VAR
  Local: INTEGER;
BEGIN
  Local := Numero + 1;
  Numero := Local;
END;

FUNCTION Dobro(N: INTEGER): INTEGER;
BEGIN
  Dobro := N * 2;
END;

BEGIN
  Contador := 'texto';
  Local := 1;
  Limite := 2;
  IF Contador THEN
    WRITELN(Contador);
  Atualizar(1);
  WRITELN(Atualizar(Contador));
  WRITELN(Dobro());
  Dados[4] := Contador;
  Dados[Texto] := Contador;
  FOR Contador := 1 TO Limite DO
    Contador := 2;
  CASE Contador OF
    1: WRITELN('um');
    1: WRITELN('repetido');
  END;
END.

