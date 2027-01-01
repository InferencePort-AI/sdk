"""Python resource classes."""


def method(op, h):
    name = op["name"]
    args = ["self"] + op["path_params"]
    kind = op["kind"]
    keyword = []
    if kind == "multipart":
        args.append("files" if op.get("many_files") else "file")
    keyword += [f"{q}: Any = None" for q in op["query"]]
    keyword += ["headers: Optional[Mapping[str, str]] = None", "timeout: Optional[float] = None"]
    takes_fields = kind == "multipart" or op["body"]
    signature = ", ".join(args + ["*"] + keyword + (["**body: Any"] if takes_fields else []))

    path = op["path"]
    if op["path_params"]:
        for param in op["path_params"]:
            slashes = ", slashes=True" if param in op.get("slash_params", []) else ""
            path = path.replace("{%s}" % param, "{encode_segment(%s%s)}" % (param, slashes))
        path = f'f"{path}"'
    else:
        path = f'"{path}"'

    common = ["headers=headers", "timeout=timeout"]
    if not op["org"]:
        common.append("org=False")
    query = "{%s}" % ", ".join(f'"{q}": {q}' for q in op["query"]) if op["query"] else None
    lines = [f"    def {name}({signature}) -> {{ret}}:", f'        """{op["doc"]}"""']

    if kind == "multipart":
        field = op["file_field"]
        if op.get("many_files"):
            lines.append("        parts = files if isinstance(files, list) else [files]")
            files = f'[("{field}", part) for part in parts]'
        else:
            files = f'[("{field}", file)]'
        binary = op.get("binary_result", False)
        extra = common + (["binary=True"] if binary else [])
        lines.append(f"        return self._client.upload({path}, {files}, body, {', '.join(extra)})")
        ret = "BinaryResponse" if binary else "Any"
    else:
        call = [f'"{op["method"]}"', path]
        if query:
            call.append(f"query={query}")
        if op["body"]:
            call.append("body=body")
        call += common
        if not op["auth"]:
            call.append("auth=False")
        target = "request_binary" if kind == "binary" else "request"
        lines.append(f"        return self._client.{target}({', '.join(call)})")
        ret = "BinaryResponse" if kind == "binary" else "Any"
    lines[0] = lines[0].format(ret=ret)
    out = "\n".join(lines) + "\n"

    if op.get("sse"):
        org = "" if op["org"] else ", org=False"
        out += (f"\n    def stream(self, *, headers: Optional[Mapping[str, str]] = None, "
                f"timeout: Optional[float] = None, **body: Any) -> Stream:\n"
                f'        """{op["doc"][:-1]}, streaming the events."""\n'
                f"        return self._client.stream({path}, body, headers=headers, timeout=timeout{org})\n")
    return out


def emit(spec, resources, h):
    out = [f'"""{h.HEADER}"""', "", "from __future__ import annotations", "",
           "from typing import TYPE_CHECKING, Any, Mapping, Optional", "", "if TYPE_CHECKING:",
           "    from ._client import BinaryResponse, InferencePort, Stream", ""]
    for resource, ops in resources.items():
        out += ["", f"class {h.pascal(resource)}:", "    def __init__(self, client: InferencePort) -> None:",
                "        self._client = client", ""]
        for op in ops:
            out.append(method(op, h))
        for wait in spec["waits"]:
            if wait["resource"] != resource:
                continue
            name, param = wait.get("name", "wait"), wait["param"]
            out.append(
                f"    def {name}(self, {param}: str, *, interval: float = 5.0, timeout: float = 1800.0) -> Any:\n"
                f'        """Poll until the job finishes."""\n'
                f"        return self._client._wait(lambda: self.{wait['get']}({param}), interval, timeout, "
                f"{wait['raise_on_failed']})\n")
    out += ["", "class Resources:", "    def __init__(self, client: InferencePort) -> None:"]
    out += [f"        self.{resource} = {h.pascal(resource)}(client)" for resource in resources]
    text = "\n".join(out) + "\n"
    # encode_segment lives next to the transport; import it lazily to avoid a cycle.
    text = text.replace('if TYPE_CHECKING:\n    from ._client import BinaryResponse, InferencePort, Stream\n',
                        'from ._paths import encode_segment\n\nif TYPE_CHECKING:\n'
                        '    from ._client import BinaryResponse, InferencePort, Stream\n')
    return {"python/src/inferenceport/_resources.py": text}
