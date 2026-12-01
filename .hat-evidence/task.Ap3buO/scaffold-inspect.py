import ast
from pathlib import Path

path=Path('pet_config.py')
text=path.read_text()
for anchors in ('task A: defaults and validation', 'task B: loading', 'task C: saving'):
    assert text.splitlines().count(f'# BEGIN {anchors}')==text.splitlines().count(f'# END {anchors}')==1
node=ast.parse(text, filename=str(path))
functions={}
for n in node.body:
    if isinstance(n, ast.Import):
        assert all(x.name in {'json','math','os','tempfile'} for x in n.names), ast.dump(n)
    elif isinstance(n, ast.ImportFrom):
        assert n.module in {'pathlib','typing','__future__'}, ast.dump(n)
    elif isinstance(n, ast.ClassDef):
        assert n.name=='PetConfig' and all(isinstance(x,ast.AnnAssign) for x in n.body if not isinstance(x,ast.Expr)), ast.dump(n)
    elif isinstance(n,ast.FunctionDef):
        body=n.body[1:] if ast.get_docstring(n) is not None else n.body
        assert len(body)==1 and isinstance(body[0],ast.Raise), ast.dump(n)
        exc=body[0].exc
        exc=exc.func if isinstance(exc,ast.Call) else exc
        assert isinstance(exc,ast.Name) and exc.id=='NotImplementedError', ast.dump(n)
        functions[n.name] = text.splitlines()[n.lineno-1]
    else:
        assert isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str), ast.dump(n)
assert functions == {'default_config':'def default_config() -> PetConfig:', 'validate_config':'def validate_config(values: object) -> PetConfig:', 'load_config':'def load_config(path: str | os.PathLike[str]) -> PetConfig:', 'save_config':'def save_config(path: str | os.PathLike[str], values: object) -> None:'}, functions
print('Scaffold contains only static declarations, standard library imports, and four unimplemented stubs.')
