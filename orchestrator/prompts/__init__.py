from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

_ENV = Environment(loader=FileSystemLoader(str(Path(__file__).parent)), undefined=StrictUndefined,
                   trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=False)
_ENV.policies["json.dumps_kwargs"] = {"ensure_ascii": False, "sort_keys": False}  # tojson 한글을 \uXXXX 로 바꾸지 않는다(LLM 가독성)


def render(name: str, /, **ctx) -> str:
    return _ENV.get_template(f"{name}.md.j2").render(**ctx).strip()
