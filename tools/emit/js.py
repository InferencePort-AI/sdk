"""TypeScript resource classes."""


def method(op, h):
    name = h.camel(op["name"])
    kind = op["kind"]
    args = [f"{h.camel(p)}: string" for p in op["path_params"]]
    path = op["path"]
    for param in op["path_params"]:
        slashes = ", true" if param in op.get("slash_params", []) else ""
        path = path.replace("{%s}" % param, "${segment(%s%s)}" % (h.camel(param), slashes))
    path = f"`{path}`" if op["path_params"] else f'"{path}"'
    org = "" if op["org"] else ", org: false"
    opts = "...options" + org + ("" if op["auth"] else ", auth: false")
    doc = f"  /** {op['doc']} */\n"

    if kind == "multipart":
        many = op.get("many_files")
        args += ["files: FileInput | FileInput[]" if many else "file: FileInput", "fields: Params = {}",
                 "options: RequestOptions = {}"]
        field = op["file_field"]
        parts = (f'(Array.isArray(files) ? files : [files]).map((f): [string, FileInput] => ["{field}", f])'
                 if many else f'[["{field}", file]]')
        binary = ", binary: true" if op.get("binary_result") else ""
        ret = "Promise<BinaryResponse>" if op.get("binary_result") else "Promise<any>"
        return (f"{doc}  {name}({', '.join(args)}): {ret} {{\n"
                f"    return this.client.upload({path}, {parts}, fields, {{ ...options{org}{binary} }});\n  }}\n")

    extra = []
    if op["body"]:
        args.append("body: Params" if not op["query"] else "body: Params")
        extra.append("body")
    if op["query"]:
        required = op["resource"] == "model_aliases"
        shape = "; ".join(f"{q}{'' if required else '?'}: string | number" for q in op["query"])
        default = "" if required else " = {}"
        args.append(f"query: {{ {shape} }}{default}")
        extra.append("query")
    args.append("options: RequestOptions = {}")
    call = "requestBinary" if kind == "binary" else "request"
    ret = "Promise<BinaryResponse>" if kind == "binary" else "Promise<any>"
    fields = ", ".join([opts] + extra)
    out = (f"{doc}  {name}({', '.join(args)}): {ret} {{\n"
           f'    return this.client.{call}("{op["method"]}", {path}, {{ {fields} }});\n  }}\n')
    if op.get("sse"):
        out += (f"\n  /** {op['doc'][:-1]}, streaming the events. */\n"
                f"  stream(body: Params, options: RequestOptions = {{}}): Promise<Stream> {{\n"
                f"    return this.client.stream({path}, body, {{ ...options{org} }});\n  }}\n")
    return out


def emit(spec, resources, h):
    out = [f"// {h.HEADER}",
           'import { BinaryResponse, Stream, Transport, segment } from "./core.js";',
           'import type { FileInput, Params, RequestOptions, WaitOptions } from "./core.js";', ""]
    for resource, ops in resources.items():
        out += [f"export class {h.pascal(resource)} {{", "  constructor(private readonly client: Transport) {}", ""]
        out += [method(op, h) for op in ops]
        for wait in spec["waits"]:
            if wait["resource"] != resource:
                continue
            name, param = h.camel(wait.get("name", "wait")), h.camel(wait["param"])
            get = h.camel(wait["get"])
            query = ", {}" if next(o for o in ops if o["name"] == wait["get"])["query"] else ""
            out.append(
                f"  /** Poll until the job finishes. */\n"
                f"  {name}({param}: string, options: WaitOptions = {{}}): Promise<any> {{\n"
                f"    return this.client.wait(() => this.{get}({param}{query}, options), options, "
                f"{str(wait['raise_on_failed']).lower()});\n  }}\n")
        out += ["}", ""]
    out.append("export class Resources extends Transport {")
    out += [f"  readonly {h.camel(r)} = new {h.pascal(r)}(this);" for r in resources]
    out.append("}")
    return {"js/src/resources.ts": "\n".join(out) + "\n"}
